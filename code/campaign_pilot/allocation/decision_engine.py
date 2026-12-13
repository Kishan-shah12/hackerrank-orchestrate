"""End-to-end Phase 4 decision engine and output_json.md-compliant serializer."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Optional

from campaign_pilot.ai.cache import PersistentCache
from campaign_pilot.ai.campaign_reasoner import CampaignReasoner
from campaign_pilot.ai.creative_analyzer import CreativeAnalyzer
from campaign_pilot.ai.experiment_analyzer import ExperimentAnalysisSummary, analyze_experiments
from campaign_pilot.ai.providers.provider_manager import ProviderManager
from campaign_pilot.ai.providers.routing import RoutingConfig
from campaign_pilot.ai.schemas import CampaignAnalysis
from campaign_pilot.ai.usage_tracker import UsageTracker
from campaign_pilot.config import DEFAULT_PATHS, DatasetPaths
from campaign_pilot.evidence_service import get_evidence_bundle
from campaign_pilot.models import EvidenceBundle

from .candidate_scorer import ScoredCandidate, score_candidates
from .metrics import CandidateMetrics, compute_candidate_metrics
from .optimizer import AllocationItem, OptimizationResult, TestRecommendation, optimize_allocations
from .validation import validate_decision


@dataclass(frozen=True)
class AllocationDecision:
    case_id: str
    objective: str
    ai_mode: str  # "gemini" | "diagnostic_no_ai"
    scored_candidates: list[ScoredCandidate]
    allocations: list[AllocationItem]
    unallocated_budget_usd: float
    test_recommendations: list[TestRecommendation]
    experiment_summaries: list[ExperimentAnalysisSummary]
    ai_analysis: Optional[CampaignAnalysis]
    evidence_refs: list[dict[str, str]]
    rationale: str
    optimization_notes: list[str] = field(default_factory=list)


def _format_num(val: float) -> int | float:
    if abs(val - round(val)) < 1e-6:
        return int(round(val))
    return round(val, 2)


def serialize_to_output_row(decision: AllocationDecision, bundle: EvidenceBundle) -> dict[str, Any]:
    """Serialize an AllocationDecision to the exact 8-column `dataset/output_json.md` schema."""
    req = bundle.request

    allocations_payload = [
        {
            "ad_variant_id": a.ad_variant_id,
            "scope": {"scope_id": a.scope_id},
            "allocation_usd": _format_num(a.allocation_usd),
        }
        for a in decision.allocations
    ]

    decision_metrics_payload = []
    for cand in decision.scored_candidates:
        m = cand.metrics
        obj = cand.objective
        entry: dict[str, Any] = {
            "ad_variant_id": m.ad_id,
            "scope": {"scope_id": m.scope_id},
            "primary": {
                "name": obj.primary_metric_name,
                "value": round(obj.primary_metric_value, 4) if obj.primary_metric_value is not None else None,
                "unit": obj.primary_metric_unit,
                "status": m.outcome_status if m.outcome_status != "confirmed" or obj.primary_metric_value is not None else "unavailable",
            },
            "secondary": {
                "name": m.secondary_metric,
                "value": round(m.secondary_rate_pct, 4) if m.secondary_rate_pct is not None else None,
                "unit": "percent",
                "status": m.secondary_status,
                "operator": req.secondary_operator,
                "limit": _format_num(req.secondary_limit_pct),
                "meets_limit": m.meets_secondary_limit,
            },
        }
        decision_metrics_payload.append(entry)

    creative_recs_payload = []
    if decision.ai_analysis is not None:
        for cr in decision.ai_analysis.creative_recommendations:
            creative_recs_payload.append(
                {
                    "ad_variant_id": cr.ad_id,
                    "element": ", ".join(cr.observed_creative_facts[:1]) or "creative",
                    "proposed_change": "; ".join(cr.recommended_changes),
                    "reference": ", ".join(cr.evidence_refs),
                }
            )

    comparisons_payload: list[dict[str, Any]] = []
    for exp in decision.experiment_summaries:
        arm_parts = []
        for a in exp.arms:
            cpo_str = f"${a.cost_per_outcome_usd:.2f} CPA" if a.cost_per_outcome_usd is not None else f"{a.primary_status} primary"
            sec_str = f"{a.secondary_rate_pct:.2f}% secondary (meets={a.meets_secondary_limit})" if a.secondary_rate_pct is not None else f"{a.secondary_status} secondary"
            arm_parts.append(f"{a.arm_id}: {cpo_str}, {sec_str}")
        comparisons_payload.append(
            {
                "status": "analyzed",
                "comparison_id": exp.comparison_id,
                "arms": [a.arm_id for a in exp.arms],
                "varied": [exp.arms[0].changed_element] if exp.arms else [],
                "held_fixed": [exp.arms[0].held_fixed] if exp.arms else [],
                "finding": "; ".join(arm_parts) + f". {exp.causal_note}",
            }
        )
    for tr in decision.test_recommendations:
        comparisons_payload.append(
            {
                "status": "proposed",
                "comparison_id": None,
                "arms": tr.arms,
                "varied": [tr.primary_variable_changed],
                "held_fixed": tr.held_fixed,
                "decision_rule": tr.decision_rule,
            }
        )

    return {
        "case_id": decision.case_id,
        "allocations_json": json.dumps(allocations_payload, ensure_ascii=False, separators=(",", ":")),
        "unallocated_budget_usd": _format_num(decision.unallocated_budget_usd),
        "decision_metrics_json": json.dumps(decision_metrics_payload, ensure_ascii=False, separators=(",", ":")),
        "creative_recommendations_json": json.dumps(creative_recs_payload, ensure_ascii=False, separators=(",", ":")),
        "comparisons_json": json.dumps(comparisons_payload, ensure_ascii=False, separators=(",", ":")),
        "evidence_refs_json": json.dumps(decision.evidence_refs, ensure_ascii=False, separators=(",", ":")),
        "rationale": decision.rationale,
    }


def decide_case(
    case_id: str,
    *,
    use_ai: bool = True,
    ai_mode: Optional[str] = None,
    analyze_media: bool = True,
    use_cache: bool = True,
    model: Optional[str] = None,
    paths: Optional[DatasetPaths] = None,
    tracker: Optional[UsageTracker] = None,
) -> tuple[AllocationDecision, EvidenceBundle, dict[str, Any]]:
    """Run the full Phase 4 decision pipeline for one `case_id` and fail-closed validate."""
    p = paths or DEFAULT_PATHS
    bundle = get_evidence_bundle(case_id, paths=p)
    metrics_list: list[CandidateMetrics] = compute_candidate_metrics(bundle)
    scored: list[ScoredCandidate] = score_candidates(bundle, metrics_list)
    exp_summaries = analyze_experiments(bundle)

    ai_analysis: Optional[CampaignAnalysis] = None
    active_ai_mode = "diagnostic_no_ai"
    active_tracker = tracker or UsageTracker()

    if use_ai:
        routing = RoutingConfig.from_env(mode_override=ai_mode)
        pm = ProviderManager(routing=routing)
        cache = PersistentCache(p.code_dir / ".cache")
        creative_analyzer = CreativeAnalyzer(provider_manager=pm, cache=cache, tracker=active_tracker)
        reasoner = CampaignReasoner(
            provider_manager=pm,
            cache=cache,
            tracker=active_tracker,
            creative_analyzer=creative_analyzer,
        )
        ai_analysis, _, _ = reasoner.analyze(bundle, analyze_media=analyze_media, use_cache=use_cache)
        active_ai_mode = routing.mode.value

    opt: OptimizationResult = optimize_allocations(bundle, scored, ai_analysis=ai_analysis)

    # Build grounded evidence_refs
    refs: list[dict[str, str]] = [
        {
            "source_id": bundle.request.case_id,
            "detail": f"Budget ${bundle.request.budget_usd:.2f}, objective={bundle.request.objective}, {bundle.request.secondary_metric} {bundle.request.secondary_operator} {bundle.request.secondary_limit_pct}%.",
        }
    ]
    for cand in scored:
        for rid in cand.metrics.evidence_refs:
            if rid in (cand.metrics.scope_id, cand.metrics.ad_id):
                continue
            refs.append(
                {
                    "source_id": rid,
                    "detail": f"Supports ({cand.metrics.ad_id}, {cand.metrics.scope_id}): {cand.objective.reason}",
                }
            )
            break  # keep concise per candidate; full refs remain in bundle.source_references
    for al in bundle.ad_limits:
        if al.active_limit is not None:
            refs.append(
                {
                    "source_id": al.active_limit.limit_id,
                    "detail": f"Active limit ${al.active_limit.max_spend_usd} on ({al.scope_id}, {al.ad_id}).",
                }
            )

    if ai_analysis is not None:
        rationale = ai_analysis.strategic_conclusion
    elif opt.allocations:
        parts = [
            f"Fund {a.ad_variant_id} in {a.scope_id} (${a.allocation_usd:.2f})"
            for a in opt.allocations
        ]
        rationale = "[DIAGNOSTIC --no-ai] " + "; ".join(parts) + (
            f"; ${opt.unallocated_budget_usd:.2f} unallocated." if opt.unallocated_budget_usd > 0 else "."
        )
    else:
        rationale = f"[DIAGNOSTIC --no-ai] No eligible, compliant placements supported; ${opt.unallocated_budget_usd:.2f} left unallocated."

    decision = AllocationDecision(
        case_id=bundle.request.case_id,
        objective=bundle.request.objective,
        ai_mode=active_ai_mode,
        scored_candidates=scored,
        allocations=opt.allocations,
        unallocated_budget_usd=opt.unallocated_budget_usd,
        test_recommendations=opt.test_recommendations,
        experiment_summaries=exp_summaries,
        ai_analysis=ai_analysis,
        evidence_refs=refs,
        rationale=rationale,
        optimization_notes=opt.optimization_notes,
    )

    validate_decision(decision, bundle)
    serialized = serialize_to_output_row(decision, bundle)
    return decision, bundle, serialized
