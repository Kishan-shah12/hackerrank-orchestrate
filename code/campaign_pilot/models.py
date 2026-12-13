"""Typed dataclasses for CampaignPilot AI Phase 2 EvidenceBundle."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class MarketingRequest:
    source_table: str  # "marketing_requests.csv" or "sample_marketing_requests.csv"
    primary_key: str  # case_id
    case_id: str
    campaign_id: str
    question: str
    as_of: str
    decision_deadline: str
    budget_usd: float
    objective: str
    success_event: str
    outcome_value_usd: float | None
    incentive_cost_usd: float | None
    secondary_metric: str
    secondary_operator: str
    secondary_limit_pct: float


@dataclass(frozen=True)
class CampaignBrief:
    source_table: str  # "campaign_briefs/<filename>"
    primary_key: str  # campaign_id
    filename: str
    campaign_id: str
    title: str | None
    about: str | None
    primary_metric: str | None
    qualifying_outcome: str | None
    total_budget: str | None
    testing_allowance: str | None
    decision_deadline: str | None
    raw_text: str


@dataclass(frozen=True)
class CandidateScope:
    source_table: str  # "case_scopes"
    primary_key: str  # scope_id
    scope_id: str
    case_id: str | None
    country: str
    region: str | None
    audience: str
    platform: str
    channel: str
    device: str | None
    os: str | None
    language: str | None
    age_band: str | None
    eligible: int | None
    max_spend_usd: float | None
    exclusion_reason: str | None = None


@dataclass(frozen=True)
class CreativeAsset:
    source_table: str  # "ads" + filesystem
    primary_key: str  # ad_id
    ad_id: str
    relative_path: str
    resolved_path: str | None
    exists: bool
    media_type: str  # "image", "video", "other", "missing"
    extension: str
    size_bytes: int | None
    is_carousel_item: bool
    carousel_index: int | None
    error: str | None = None


@dataclass(frozen=True)
class AdVariant:
    source_table: str  # "ads"
    primary_key: str  # ad_id
    ad_id: str
    campaign_id: str
    ad_copy: str | None
    cta: str | None
    media_path: str
    ad_source: str
    brand: str
    creative_assets: list[CreativeAsset] = field(default_factory=list)


@dataclass(frozen=True)
class DeliveryEvidence:
    source_table: str  # "delivery_report"
    primary_key: str  # delivery_id
    delivery_id: str
    scope_id: str
    delivery_date: str
    impressions: int
    clicks: int
    interactions: int | None
    video_starts: int | None
    spend_usd: float
    ad_id: str


@dataclass(frozen=True)
class OutcomeReportRecord:
    source_table: str  # "outcome_reports"
    primary_key: str  # report_id
    report_id: str
    delivery_id: str
    event: str
    stage: str
    count: int | None
    reported_on: str
    settles_on: str | None
    measurement_definition: str | None
    status: str  # "confirmed", "pending", "reconciled", "signed", "placeholder", "open_review", "unavailable"


@dataclass(frozen=True)
class OutcomeEvidence:
    source_table: str  # "outcome_reports"
    primary_key: str  # authoritative report_id
    delivery_id: str
    event: str
    stage: str
    authoritative_report: OutcomeReportRecord
    history: list[OutcomeReportRecord] = field(default_factory=list)
    resolution_note: str = ""


@dataclass(frozen=True)
class SecondaryReportRecord:
    source_table: str  # "secondary_reports"
    primary_key: str  # report_id
    report_id: str
    delivery_id: str
    metric: str
    numerator: int | None
    denominator: int | None
    window_days: int
    reported_on: str
    settles_on: str | None
    status: str  # "confirmed", "pending", "unavailable"
    rate_pct: float | None


@dataclass(frozen=True)
class SecondaryEvidence:
    source_table: str  # "secondary_reports"
    primary_key: str  # authoritative report_id
    delivery_id: str
    metric: str
    authoritative_report: SecondaryReportRecord
    history: list[SecondaryReportRecord] = field(default_factory=list)
    resolution_note: str = ""


@dataclass(frozen=True)
class AdLimitRecord:
    source_table: str  # "ad_limits"
    primary_key: str  # limit_id
    limit_id: str
    scope_id: str
    ad_id: str
    max_spend_usd: float | None
    remaining_capacity: int | None
    effective_on: str
    reported_on: str
    reason: str
    authority_status: str  # "signed", "updated", "provisional", "future_release", "other"


@dataclass(frozen=True)
class AdLimitEvidence:
    source_table: str  # "ad_limits"
    primary_key: str  # active limit_id (or "unresolved" / latest)
    scope_id: str
    ad_id: str
    active_limit: AdLimitRecord | None
    history: list[AdLimitRecord] = field(default_factory=list)
    future_limits: list[AdLimitRecord] = field(default_factory=list)
    has_conflict: bool = False
    conflict_note: str | None = None


@dataclass(frozen=True)
class ComparisonArmRecord:
    source_table: str  # "ab_tests"
    primary_key: str  # f"{comparison_id}:{arm_id}:{delivery_id}"
    comparison_id: str
    arm_id: str
    delivery_id: str
    assignment_method: str
    changed_element: str
    held_fixed: str
    reported_on: str


@dataclass(frozen=True)
class ComparisonEvidence:
    source_table: str  # "ab_tests"
    primary_key: str  # comparison_id
    comparison_id: str
    reported_on: str
    arms: list[ComparisonArmRecord] = field(default_factory=list)
    delivery_ids: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class VideoSegmentRecord:
    source_table: str  # "video_segment_metrics"
    primary_key: str  # segment_report_id
    segment_report_id: str
    delivery_id: str
    segment_start_ms: int
    segment_end_ms: int
    playbacks_at_start: int
    playbacks_at_end: int
    cta_clicks: int | None
    reported_on: str


@dataclass(frozen=True)
class PeerBenchmarkEvidence:
    source_table: str  # "ads" + "case_scopes" + "delivery_report"
    primary_key: str  # ad_id
    ad: AdVariant
    scopes: list[CandidateScope] = field(default_factory=list)
    deliveries: list[DeliveryEvidence] = field(default_factory=list)
    outcomes_by_delivery: dict[str, list[OutcomeEvidence]] = field(default_factory=dict)
    secondaries_by_delivery: dict[str, list[SecondaryEvidence]] = field(default_factory=dict)
    video_segments_by_delivery: dict[str, list[VideoSegmentRecord]] = field(default_factory=dict)


@dataclass(frozen=True)
class SourceReference:
    source_table: str
    primary_key: str
    role: str


@dataclass(frozen=True)
class MissingEvidenceWarning:
    code: str
    message: str
    delivery_id: str | None = None
    scope_id: str | None = None
    ad_id: str | None = None


@dataclass
class EvidenceBundle:
    request: MarketingRequest
    brief: CampaignBrief
    eligible_scopes: list[CandidateScope]
    excluded_scopes: list[CandidateScope]
    candidate_deliveries: list[DeliveryEvidence]
    excluded_future_deliveries_count: int
    ads_by_id: dict[str, AdVariant]
    outcomes_by_delivery: dict[str, list[OutcomeEvidence]]
    secondaries_by_delivery: dict[str, list[SecondaryEvidence]]
    ad_limits: list[AdLimitEvidence]
    comparisons: list[ComparisonEvidence]
    video_segments_by_delivery: dict[str, list[VideoSegmentRecord]]
    peer_benchmarks: list[PeerBenchmarkEvidence]
    source_references: list[SourceReference]
    warnings: list[MissingEvidenceWarning]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
