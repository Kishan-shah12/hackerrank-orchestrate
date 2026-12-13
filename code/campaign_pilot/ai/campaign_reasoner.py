"""Evidence-grounded campaign reasoning supporting Ollama (local), Gemini (cloud), and Hybrid routing."""

from __future__ import annotations

import json
from typing import Any, Optional

from campaign_pilot.config import DEFAULT_PATHS
from campaign_pilot.models import EvidenceBundle

from .cache import PersistentCache
from .creative_analyzer import CreativeAnalyzer
from .experiment_analyzer import ExperimentAnalysisSummary, analyze_experiments
from .gemini_client import GeminiClient
from .providers.base import ProviderMalformedResponseError
from .providers.gemini_provider import GeminiProvider
from .providers.provider_manager import ProviderManager
from .providers.routing import AIMode, RoutingConfig, TaskType
from .schemas import (
    CampaignAnalysis,
    CreativeAnalysisResult,
    collect_valid_evidence_ids,
    validate_campaign_analysis_against_bundle,
)
from .usage_tracker import UsageTracker

REASONING_PROMPT_VERSION = "reasoning_v1"
REASONING_SCHEMA_VERSION = "reasoning_schema_v1"


def _load_reasoning_prompt() -> str:
    p = DEFAULT_PATHS.code_dir / "prompts" / "campaign_reasoning_v1.md"
    return p.read_text(encoding="utf-8")


def build_evidence_context(
    bundle: EvidenceBundle,
    creative_analyses: dict[str, CreativeAnalysisResult],
    experiment_summaries: list[ExperimentAnalysisSummary],
) -> dict[str, Any]:
    """Assemble a deterministic, compact JSON context from EvidenceBundle."""
    return {
        "request": {
            "case_id": bundle.request.case_id,
            "campaign_id": bundle.request.campaign_id,
            "question": bundle.request.question,
            "as_of": bundle.request.as_of,
            "decision_deadline": bundle.request.decision_deadline,
            "budget_usd": bundle.request.budget_usd,
            "objective": bundle.request.objective,
            "success_event": bundle.request.success_event,
            "outcome_value_usd": bundle.request.outcome_value_usd,
            "incentive_cost_usd": bundle.request.incentive_cost_usd,
            "secondary_metric": bundle.request.secondary_metric,
            "secondary_operator": bundle.request.secondary_operator,
            "secondary_limit_pct": bundle.request.secondary_limit_pct,
        },
        "brief": {
            "source_table": bundle.brief.source_table,
            "title": bundle.brief.title,
            "about": bundle.brief.about,
            "primary_metric": bundle.brief.primary_metric,
            "qualifying_outcome": bundle.brief.qualifying_outcome,
            "total_budget": bundle.brief.total_budget,
            "testing_allowance": bundle.brief.testing_allowance,
            "decision_deadline": bundle.brief.decision_deadline,
        },
        "eligible_scopes": [
            {
                "scope_id": s.scope_id,
                "country": s.country,
                "region": s.region,
                "audience": s.audience,
                "platform": s.platform,
                "channel": s.channel,
                "language": s.language,
                "max_spend_usd": s.max_spend_usd,
            }
            for s in bundle.eligible_scopes
        ],
        "excluded_scopes": [
            {
                "scope_id": s.scope_id,
                "region": s.region,
                "audience": s.audience,
                "platform": s.platform,
                "exclusion_reason": s.exclusion_reason,
            }
            for s in bundle.excluded_scopes
        ],
        "candidate_deliveries": [
            {
                "delivery_id": d.delivery_id,
                "scope_id": d.scope_id,
                "ad_id": d.ad_id,
                "delivery_date": d.delivery_date,
                "spend_usd": d.spend_usd,
                "impressions": d.impressions,
                "clicks": d.clicks,
                "outcomes": [
                    {
                        "report_id": ev.authoritative_report.report_id,
                        "event": ev.event,
                        "stage": ev.stage,
                        "count": ev.authoritative_report.count,
                        "status": ev.authoritative_report.status,
                        "reported_on": ev.authoritative_report.reported_on,
                        "settles_on": ev.authoritative_report.settles_on,
                        "measurement_definition": ev.authoritative_report.measurement_definition,
                    }
                    for ev in bundle.outcomes_by_delivery.get(d.delivery_id, [])
                ],
                "secondaries": [
                    {
                        "report_id": sev.authoritative_report.report_id,
                        "metric": sev.metric,
                        "numerator": sev.authoritative_report.numerator,
                        "denominator": sev.authoritative_report.denominator,
                        "rate_pct": sev.authoritative_report.rate_pct,
                        "status": sev.authoritative_report.status,
                        "reported_on": sev.authoritative_report.reported_on,
                        "settles_on": sev.authoritative_report.settles_on,
                    }
                    for sev in bundle.secondaries_by_delivery.get(d.delivery_id, [])
                ],
                "video_segments": [
                    {
                        "segment_report_id": vs.segment_report_id,
                        "segment_start_ms": vs.segment_start_ms,
                        "segment_end_ms": vs.segment_end_ms,
                        "playbacks_at_start": vs.playbacks_at_start,
                        "playbacks_at_end": vs.playbacks_at_end,
                        "cta_clicks": vs.cta_clicks,
                    }
                    for vs in bundle.video_segments_by_delivery.get(d.delivery_id, [])
                ],
            }
            for d in bundle.candidate_deliveries
        ],
        "ad_limits": [
            {
                "scope_id": al.scope_id,
                "ad_id": al.ad_id,
                "active_limit": (
                    {
                        "limit_id": al.active_limit.limit_id,
                        "max_spend_usd": al.active_limit.max_spend_usd,
                        "remaining_capacity": al.active_limit.remaining_capacity,
                        "effective_on": al.active_limit.effective_on,
                        "reason": al.active_limit.reason,
                    }
                    if al.active_limit
                    else None
                ),
                "has_conflict": al.has_conflict,
                "conflict_note": al.conflict_note,
            }
            for al in bundle.ad_limits
        ],
        "experiment_summaries": [e.to_dict() for e in experiment_summaries],
        "creative_analyses": {k: v.model_dump(mode="json") for k, v in creative_analyses.items()},
        "peer_benchmarks": [
            {
                "ad_id": pb.ad.ad_id,
                "brand": pb.ad.brand,
                "ad_copy": pb.ad.ad_copy,
                "deliveries": [
                    {
                        "delivery_id": d.delivery_id,
                        "spend_usd": d.spend_usd,
                        "outcomes": [
                            {
                                "report_id": ev.authoritative_report.report_id,
                                "event": ev.event,
                                "stage": ev.stage,
                                "count": ev.authoritative_report.count,
                                "status": ev.authoritative_report.status,
                            }
                            for ev in pb.outcomes_by_delivery.get(d.delivery_id, [])
                        ],
                    }
                    for d in pb.deliveries
                ],
            }
            for pb in bundle.peer_benchmarks
        ],
        "warnings": [{"code": w.code, "message": w.message} for w in bundle.warnings],
        "valid_evidence_ids": sorted(collect_valid_evidence_ids(bundle)),
    }


class CampaignReasoner:
    """Produces a validated CampaignAnalysis from an EvidenceBundle via the routed AIProvider."""

    def __init__(
        self,
        *,
        cache: PersistentCache,
        tracker: UsageTracker,
        provider_manager: Optional[ProviderManager] = None,
        client: Optional[GeminiClient] = None,
        creative_analyzer: Optional[CreativeAnalyzer] = None,
        prompt_version: str = REASONING_PROMPT_VERSION,
    ) -> None:
        if provider_manager is not None:
            self.provider_manager = provider_manager
        elif client is not None:
            self.provider_manager = ProviderManager(
                routing=RoutingConfig(
                    mode=AIMode.GEMINI,
                    allow_cloud_data=True,
                    task_providers={
                        TaskType.CAMPAIGN_REASONING: "gemini",
                        TaskType.CREATIVE_IMAGE: "gemini",
                        TaskType.CREATIVE_VIDEO: "gemini",
                        TaskType.EXPERIMENT_INTERPRETATION: "gemini",
                    },
                ),
                gemini_provider=GeminiProvider(client=client),
            )
        else:
            self.provider_manager = ProviderManager()

        self.cache = cache
        self.tracker = tracker
        self.creative_analyzer = creative_analyzer
        self.prompt_version = prompt_version
        self.system_prompt = _load_reasoning_prompt()

    def analyze(
        self,
        bundle: EvidenceBundle,
        *,
        analyze_media: bool = True,
        use_cache: bool = True,
    ) -> tuple[CampaignAnalysis, dict[str, CreativeAnalysisResult], list[ExperimentAnalysisSummary]]:
        creative_analyses: dict[str, CreativeAnalysisResult] = {}
        if analyze_media and self.creative_analyzer is not None:
            creative_analyses = self.creative_analyzer.analyze_bundle_ads(
                bundle, use_cache=use_cache, include_peer_ads=True
            )

        experiment_summaries = analyze_experiments(bundle)
        provider = self.provider_manager.get_provider(TaskType.CAMPAIGN_REASONING)
        model_id = provider.get_model_for_task(TaskType.CAMPAIGN_REASONING.value)

        context = build_evidence_context(bundle, creative_analyses, experiment_summaries)
        context_json = json.dumps(context, sort_keys=True, ensure_ascii=False)
        cache_key = self.cache.hash_text(
            context_json,
            model_id,
            self.prompt_version,
            provider=provider.provider_name,
            schema_version=REASONING_SCHEMA_VERSION,
        )

        if use_cache:
            cached = self.cache.get("campaign_reasoning", cache_key)
            if cached is not None:
                analysis = validate_campaign_analysis_against_bundle(
                    CampaignAnalysis.model_validate(cached), bundle
                )
                self.tracker.record(
                    case_id=bundle.request.case_id,
                    provider=provider.provider_name,
                    model_id=model_id,
                    call_type="campaign_reasoning",
                    cached=True,
                    success=True,
                )
                return analysis, creative_analyses, experiment_summaries

        prompt_text = (
            "Analyze the following verified EvidenceBundle JSON and return a valid CampaignAnalysis.\n"
            "Remember: use ONLY IDs listed in `valid_evidence_ids`, do NOT compute final budget allocations, "
            "and do NOT treat pending/unavailable evidence as confirmed.\n\n"
            f"{context_json}"
        )

        last_exc: Optional[Exception] = None
        resp = None
        validated = None

        for attempt in range(2):
            attempt_prompt = prompt_text
            if attempt == 1 and last_exc is not None:
                attempt_prompt = (
                    f"{prompt_text}\n\n"
                    f"CORRECTION REQUIRED: Your previous output failed validation with: {last_exc}\n"
                    "Return each evidence_refs ID as a separate plain string from `valid_evidence_ids` "
                    "(no prefixes like 'ad_67:', no comma-joined strings) and valid JSON matching CampaignAnalysis."
                )
            try:
                resp = provider.generate_structured(
                    prompt=attempt_prompt,
                    system_instruction=self.system_prompt,
                    response_schema=CampaignAnalysis,
                )
                validated = validate_campaign_analysis_against_bundle(resp.parsed, bundle)
                break
            except (ProviderMalformedResponseError, ValueError) as exc:
                last_exc = exc
                self.tracker.record(
                    case_id=bundle.request.case_id,
                    provider=provider.provider_name,
                    model_id=model_id,
                    call_type="campaign_reasoning",
                    cached=False,
                    success=False,
                    error=str(exc),
                    retry_count=attempt,
                )
                if attempt == 1:
                    raise
            except Exception as exc:
                self.tracker.record(
                    case_id=bundle.request.case_id,
                    provider=provider.provider_name,
                    model_id=model_id,
                    call_type="campaign_reasoning",
                    cached=False,
                    success=False,
                    error=str(exc),
                    retry_count=attempt,
                )
                raise

        assert resp is not None and validated is not None

        self.tracker.record(
            case_id=bundle.request.case_id,
            provider=resp.usage.provider,
            model_id=resp.usage.model_id,
            token_unit=resp.usage.token_unit,
            call_type="campaign_reasoning",
            input_tokens=resp.usage.input_tokens,
            output_tokens=resp.usage.output_tokens,
            total_tokens=resp.usage.total_tokens,
            cached=False,
            latency_ms=resp.latency_ms,
            success=True,
            retry_count=resp.retry_count,
        )

        if use_cache:
            self.cache.set("campaign_reasoning", cache_key, validated.model_dump(mode="json"))

        return validated, creative_analyses, experiment_summaries
