"""Pydantic v2 structured output schemas and EvidenceBundle reference validators."""

from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

if TYPE_CHECKING:
    from campaign_pilot.models import EvidenceBundle


class EvidenceStatus(str, Enum):
    CONFIRMED = "confirmed"
    PENDING = "pending"
    UNAVAILABLE = "unavailable"
    PARTIAL_WINDOW = "partial_window"
    RECONCILED = "reconciled"
    SIGNED = "signed"
    CONFLICTING = "conflicting"


class ConfidenceLevel(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class CreativeMediaType(str, Enum):
    IMAGE = "image"
    VIDEO = "video"
    CAROUSEL = "carousel"
    TEXT_ONLY = "text_only"


class CreativeAnalysisResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ad_id: str
    media_type: CreativeMediaType
    visual_subject: str
    product_positioning: str
    visible_text_and_headline: str
    offer: str
    cta: str
    branding: str
    composition: str
    audience_relevance: str
    video_opening: str
    product_demonstration: str
    cta_timing: str
    timestamps: list[str] = Field(default_factory=list)
    uncertainty_notes: list[str] = Field(default_factory=list)


class EvidenceFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding: str
    evidence_refs: list[str] = Field(min_length=1)
    evidence_status: EvidenceStatus
    confidence: ConfidenceLevel
    reasoning: str


class AdAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ad_id: str
    delivery_ids: list[str] = Field(default_factory=list)
    eligible: bool
    summary: str
    primary_metric_assessment: str
    secondary_metric_assessment: str
    evidence_refs: list[str] = Field(min_length=1)
    evidence_status: EvidenceStatus
    confidence: ConfidenceLevel


class ComparisonAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comparison_id: str
    arms: list[str] = Field(min_length=1)
    varied_element: str
    held_fixed: str
    comparable_audience_and_placement: bool
    isolates_single_variable: bool
    causal_attribution_supported: bool
    summary: str
    evidence_refs: list[str] = Field(min_length=1)
    evidence_status: EvidenceStatus
    confidence: ConfidenceLevel


class CreativeRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ad_id: Optional[str] = None
    observed_creative_facts: list[str] = Field(min_length=1)
    hypotheses: list[str] = Field(min_length=1)
    recommended_changes: list[str] = Field(min_length=1)
    proposed_validation_method: str
    intended_metric_improvement: str
    evidence_refs: list[str] = Field(min_length=1)
    confidence: ConfidenceLevel


class ProposedTest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    test_goal: str
    arms: list[str] = Field(min_length=2)
    primary_variable_changed: str
    held_fixed: list[str] = Field(min_length=1)
    decision_rule: str
    evidence_refs: list[str] = Field(min_length=1)


class CampaignAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    campaign_understanding: str
    primary_objective_interpretation: str
    secondary_constraint_interpretation: str
    performance_findings: list[EvidenceFinding] = Field(default_factory=list)
    ad_assessments: list[AdAssessment] = Field(default_factory=list)
    comparison_assessments: list[ComparisonAssessment] = Field(default_factory=list)
    creative_recommendations: list[CreativeRecommendation] = Field(default_factory=list)
    proposed_tests: list[ProposedTest] = Field(default_factory=list)
    evidence_gaps: list[str] = Field(default_factory=list)
    conflicting_evidence: list[str] = Field(default_factory=list)
    uncertainty_notes: list[str] = Field(default_factory=list)
    strategic_conclusion: str

    @field_validator("case_id")
    @classmethod
    def _case_id_non_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("case_id must be non-empty")
        return v


def collect_valid_evidence_ids(bundle: "EvidenceBundle") -> set[str]:
    """Return every valid primary_key / source ID present in `bundle`."""
    valid: set[str] = {
        bundle.request.case_id,
        bundle.brief.campaign_id,
        bundle.brief.source_table,
    }
    for ref in bundle.source_references:
        valid.add(ref.primary_key)
    for sc in bundle.eligible_scopes:
        valid.add(sc.scope_id)
    for sc in bundle.excluded_scopes:
        valid.add(sc.scope_id)
    for d in bundle.candidate_deliveries:
        valid.add(d.delivery_id)
    for aid in bundle.ads_by_id:
        valid.add(aid)
    for ev_list in bundle.outcomes_by_delivery.values():
        for ev in ev_list:
            for h in ev.history:
                valid.add(h.report_id)
    for sev_list in bundle.secondaries_by_delivery.values():
        for sev in sev_list:
            for h in sev.history:
                valid.add(h.report_id)
    for al in bundle.ad_limits:
        for h in al.history:
            valid.add(h.limit_id)
    for comp in bundle.comparisons:
        valid.add(comp.comparison_id)
        for arm in comp.arms:
            valid.add(arm.arm_id)
            valid.add(arm.delivery_id)
            valid.add(arm.primary_key)
    for vsegs in bundle.video_segments_by_delivery.values():
        for vs in vsegs:
            valid.add(vs.segment_report_id)
    for pb in bundle.peer_benchmarks:
        valid.add(pb.ad.ad_id)
        for d in pb.deliveries:
            valid.add(d.delivery_id)
        for sc in pb.scopes:
            valid.add(sc.scope_id)
    return valid


def normalize_evidence_refs(refs: list[str], valid_ids: set[str]) -> list[str]:
    """
    Safely normalize `evidence_refs`:
    - Preserves order and removes exact duplicates.
    - If an item contains comma/colon/semicolon delimiters, splits it ONLY if every
      trimmed non-empty token is in `valid_ids`; otherwise leaves the original item
      intact so validation rejects it.
    """
    import re

    out: list[str] = []
    seen: set[str] = set()
    for item in refs:
        trimmed = item.strip()
        if any(sep in trimmed for sep in (",", ":", ";")) and trimmed not in valid_ids:
            tokens = [t.strip() for t in re.split(r"[,:;]+", trimmed) if t.strip()]
            if tokens and all(t in valid_ids for t in tokens):
                for t in tokens:
                    if t not in seen:
                        seen.add(t)
                        out.append(t)
                continue
        val = trimmed if trimmed in valid_ids else item
        if val not in seen:
            seen.add(val)
            out.append(val)
    return out


def validate_campaign_analysis_against_bundle(
    analysis: CampaignAnalysis, bundle: "EvidenceBundle"
) -> CampaignAnalysis:
    """Normalize valid comma-joined evidence_refs and reject any hallucinated IDs."""
    if analysis.case_id != bundle.request.case_id:
        raise ValueError(
            f"case_id mismatch: got {analysis.case_id!r}, expected {bundle.request.case_id!r}"
        )

    valid_ids = collect_valid_evidence_ids(bundle)
    valid_ad_ids = set(bundle.ads_by_id.keys()) | {pb.ad.ad_id for pb in bundle.peer_benchmarks}
    valid_delivery_ids = {d.delivery_id for d in bundle.candidate_deliveries} | {
        d.delivery_id for pb in bundle.peer_benchmarks for d in pb.deliveries
    }
    valid_comparison_ids = {c.comparison_id for c in bundle.comparisons}

    def _check_refs(refs: list[str], context: str) -> list[str]:
        norm = normalize_evidence_refs(refs, valid_ids)
        bad = [r for r in norm if r not in valid_ids]
        if bad:
            raise ValueError(f"Hallucinated evidence_refs in {context}: {bad}")
        return norm

    norm_findings = []
    for idx, f in enumerate(analysis.performance_findings):
        norm_refs = _check_refs(f.evidence_refs, f"performance_findings[{idx}]")
        norm_findings.append(f.model_copy(update={"evidence_refs": norm_refs}))

    norm_ads = []
    for idx, a in enumerate(analysis.ad_assessments):
        if a.ad_id not in valid_ad_ids:
            raise ValueError(f"Unknown ad_id in ad_assessments[{idx}]: {a.ad_id!r}")
        bad_delivs = [d for d in a.delivery_ids if d not in valid_delivery_ids]
        if bad_delivs:
            raise ValueError(f"Unknown delivery_ids in ad_assessments[{idx}]: {bad_delivs}")
        norm_refs = _check_refs(a.evidence_refs, f"ad_assessments[{idx}]")
        norm_ads.append(a.model_copy(update={"evidence_refs": norm_refs}))

    norm_comps = []
    for idx, c in enumerate(analysis.comparison_assessments):
        if c.comparison_id not in valid_comparison_ids:
            raise ValueError(
                f"Unknown comparison_id in comparison_assessments[{idx}]: {c.comparison_id!r}"
            )
        norm_refs = _check_refs(c.evidence_refs, f"comparison_assessments[{idx}]")
        norm_comps.append(c.model_copy(update={"evidence_refs": norm_refs}))

    norm_creatives = []
    for idx, cr in enumerate(analysis.creative_recommendations):
        if cr.ad_id is not None and cr.ad_id not in valid_ad_ids:
            raise ValueError(
                f"Unknown ad_id in creative_recommendations[{idx}]: {cr.ad_id!r}"
            )
        norm_refs = _check_refs(cr.evidence_refs, f"creative_recommendations[{idx}]")
        norm_creatives.append(cr.model_copy(update={"evidence_refs": norm_refs}))

    norm_tests = []
    for idx, pt in enumerate(analysis.proposed_tests):
        norm_refs = _check_refs(pt.evidence_refs, f"proposed_tests[{idx}]")
        norm_tests.append(pt.model_copy(update={"evidence_refs": norm_refs}))

    return analysis.model_copy(
        update={
            "performance_findings": norm_findings,
            "ad_assessments": norm_ads,
            "comparison_assessments": norm_comps,
            "creative_recommendations": norm_creatives,
            "proposed_tests": norm_tests,
        }
    )
