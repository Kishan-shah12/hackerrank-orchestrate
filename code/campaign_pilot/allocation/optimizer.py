"""Constrained deterministic budget optimizer and test-feasibility evaluator."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from campaign_pilot.ai.schemas import CampaignAnalysis, ProposedTest
from campaign_pilot.models import EvidenceBundle

from .candidate_scorer import ScoredCandidate


@dataclass(frozen=True)
class AllocationItem:
    ad_variant_id: str
    scope_id: str
    allocation_usd: float
    estimated_outcomes: Optional[float]
    estimated_net_value_usd: Optional[float]
    rationale: str


@dataclass(frozen=True)
class TestRecommendation:
    test_goal: str
    arms: list[str]
    primary_variable_changed: str
    held_fixed: list[str]
    decision_rule: str
    evidence_refs: list[str]
    estimated_cost_usd: Optional[float]
    available_for_test_usd: float
    fits_budget: Optional[bool]
    feasibility_note: str


@dataclass(frozen=True)
class OptimizationResult:
    allocations: list[AllocationItem]
    unallocated_budget_usd: float
    test_recommendations: list[TestRecommendation] = field(default_factory=list)
    optimization_notes: list[str] = field(default_factory=list)


def optimize_allocations(
    bundle: EvidenceBundle,
    scored_candidates: list[ScoredCandidate],
    ai_analysis: Optional[CampaignAnalysis] = None,
) -> OptimizationResult:
    """
    Allocate budget greedily by verified objective efficiency subject to hard caps.

    - Respects request budget, per-scope max_spend_usd (shared across ads in that scope),
      and per-(scope_id, ad_id) active ad_limits.
    - Never forces 100% budget utilization; unsupported remainder stays unallocated.
    - Never double-counts proposed test spend into rollout allocations.
    """
    req = bundle.request
    remaining_budget = round(req.budget_usd, 2)

    scope_caps: dict[str, Optional[float]] = {
        s.scope_id: s.max_spend_usd for s in bundle.eligible_scopes
    }

    eligible = [c for c in scored_candidates if c.eligible_for_allocation and c.priority_score is not None]
    eligible.sort(
        key=lambda c: (-c.priority_score, c.metrics.ad_id, c.metrics.scope_id)  # type: ignore[operator]
    )

    allocations: list[AllocationItem] = []
    notes: list[str] = []

    if not eligible:
        notes.append(
            "No candidates satisfy all eligibility, secondary-metric, and objective-support requirements; leaving full budget unallocated."
        )

    for cand in eligible:
        if remaining_budget <= 0.0:
            break
        sid = cand.metrics.scope_id
        aid = cand.metrics.ad_id

        scope_rem = scope_caps.get(sid)
        cap_choices = [remaining_budget, cand.max_allocatable_usd]
        if scope_rem is not None:
            cap_choices.append(scope_rem)

        alloc = round(max(0.0, min(cap_choices)), 2)
        if alloc <= 0.0:
            continue

        remaining_budget = round(remaining_budget - alloc, 2)
        if scope_rem is not None:
            scope_caps[sid] = round(scope_rem - alloc, 2)

        est_outcomes: Optional[float] = None
        est_nv: Optional[float] = None
        if cand.metrics.outcomes_per_dollar is not None:
            est_outcomes = round(alloc * cand.metrics.outcomes_per_dollar, 2)
        if cand.metrics.net_value_per_dollar is not None:
            est_nv = round(alloc * cand.metrics.net_value_per_dollar, 2)

        allocations.append(
            AllocationItem(
                ad_variant_id=aid,
                scope_id=sid,
                allocation_usd=alloc,
                estimated_outcomes=est_outcomes,
                estimated_net_value_usd=est_nv,
                rationale=cand.objective.reason,
            )
        )

    unallocated = round(max(0.0, req.budget_usd - sum(a.allocation_usd for a in allocations)), 2)
    if unallocated > 0 and eligible:
        notes.append(
            f"${unallocated:.2f} left unallocated because eligible placements reached their spend caps or no further supported placements remain."
        )

    # Evaluate AI-proposed tests without double-counting into rollout allocations
    test_recs: list[TestRecommendation] = []
    if ai_analysis is not None:
        for pt in ai_analysis.proposed_tests:
            test_recs.append(
                TestRecommendation(
                    test_goal=pt.test_goal,
                    arms=pt.arms,
                    primary_variable_changed=pt.primary_variable_changed,
                    held_fixed=pt.held_fixed,
                    decision_rule=pt.decision_rule,
                    evidence_refs=pt.evidence_refs,
                    estimated_cost_usd=None,  # Only populated when request explicitly provides test prices
                    available_for_test_usd=unallocated,
                    fits_budget=None,
                    feasibility_note=(
                        f"Proposed follow-up test; ${unallocated:.2f} remains unallocated after rollout. "
                        "Test cost not specified in structured request fields."
                    ),
                )
            )

    return OptimizationResult(
        allocations=allocations,
        unallocated_budget_usd=unallocated,
        test_recommendations=test_recs,
        optimization_notes=notes,
    )
