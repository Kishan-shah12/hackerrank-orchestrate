"""Evidence assembly service for CampaignPilot AI (Phase 2)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from .brief_parser import BriefIndex
from .config import DEFAULT_PATHS, DatasetPaths
from .media import resolve_ad_media
from .models import (
    AdVariant,
    CandidateScope,
    ComparisonArmRecord,
    ComparisonEvidence,
    DeliveryEvidence,
    EvidenceBundle,
    MissingEvidenceWarning,
    PeerBenchmarkEvidence,
    SourceReference,
    VideoSegmentRecord,
)
from .report_resolver import (
    resolve_ad_limits,
    resolve_outcome_reports,
    resolve_secondary_reports,
)
from .repository import EvidenceRepository


def _row_to_scope(r: Any, exclusion_reason: str | None = None) -> CandidateScope:
    return CandidateScope(
        source_table="case_scopes",
        primary_key=r["scope_id"],
        scope_id=r["scope_id"],
        case_id=r["case_id"],
        country=r["country"],
        region=r["region"],
        audience=r["audience"],
        platform=r["platform"],
        channel=r["channel"],
        device=r["device"],
        os=r["os"],
        language=r["language"],
        age_band=r["age_band"],
        eligible=r["eligible"],
        max_spend_usd=r["max_spend_usd"],
        exclusion_reason=exclusion_reason,
    )


def _row_to_delivery(r: Any) -> DeliveryEvidence:
    return DeliveryEvidence(
        source_table="delivery_report",
        primary_key=r["delivery_id"],
        delivery_id=r["delivery_id"],
        scope_id=r["scope_id"],
        delivery_date=r["delivery_date"],
        impressions=r["impressions"],
        clicks=r["clicks"],
        interactions=r["interactions"],
        video_starts=r["video_starts"],
        spend_usd=r["spend_usd"],
        ad_id=r["ad_id"],
    )


def _row_to_ad(r: Any, paths: DatasetPaths) -> AdVariant:
    return AdVariant(
        source_table="ads",
        primary_key=r["ad_id"],
        ad_id=r["ad_id"],
        campaign_id=r["campaign_id"],
        ad_copy=r["ad_copy"],
        cta=r["cta"],
        media_path=r["media_path"],
        ad_source=r["ad_source"],
        brand=r["brand"],
        creative_assets=resolve_ad_media(r["ad_id"], r["media_path"], paths=paths),
    )


def get_evidence_bundle(
    case_id: str,
    repo: EvidenceRepository | None = None,
    paths: DatasetPaths | None = None,
    brief_index: BriefIndex | None = None,
    include_sample: bool = True,
) -> EvidenceBundle:
    """
    Retrieve and assemble all historically valid evidence for `case_id` as of `request.as_of`.

    Enforces:
    - Temporal cutoffs (delivery_date <= as_of, reported_on <= as_of, effective_on <= as_of).
    - No row multiplication across one-to-many tables (each queried independently by delivery_id).
    - Strict separation of peer benchmark ads/scopes from eligible spending candidates.
    """
    p = paths or DEFAULT_PATHS
    repository = repo or EvidenceRepository(p)
    briefs = brief_index or BriefIndex.load(p)

    request = repository.get_request(case_id, include_sample=include_sample)
    as_of = request.as_of
    brief = briefs.get(request.campaign_id)
    if brief.campaign_id != request.campaign_id:
        raise ValueError(
            f"Brief campaign_id mismatch: {brief.campaign_id} != {request.campaign_id}"
        )

    warnings: list[MissingEvidenceWarning] = []
    source_refs: list[SourceReference] = [
        SourceReference(request.source_table, request.primary_key, "marketing_request"),
        SourceReference(brief.source_table, brief.primary_key, "campaign_brief"),
    ]

    # 1. Case scopes: separate eligible vs excluded
    raw_scopes = repository.get_scopes_for_case(case_id)
    eligible_scopes: list[CandidateScope] = []
    excluded_scopes: list[CandidateScope] = []
    for sr in raw_scopes:
        if sr["eligible"] == 1:
            sc = _row_to_scope(sr)
            eligible_scopes.append(sc)
            source_refs.append(SourceReference("case_scopes", sc.scope_id, "eligible_scope"))
        else:
            reason = f"eligible={sr['eligible']}"
            sc = _row_to_scope(sr, exclusion_reason=reason)
            excluded_scopes.append(sc)
            source_refs.append(SourceReference("case_scopes", sc.scope_id, "excluded_scope"))

    if not eligible_scopes:
        warnings.append(
            MissingEvidenceWarning(
                code="NO_ELIGIBLE_SCOPES",
                message=f"No eligible scopes found for case_id={case_id}.",
            )
        )

    # 2. Candidate deliveries (for eligible scopes only, delivery_date <= as_of)
    eligible_scope_ids = [s.scope_id for s in eligible_scopes]
    all_scope_deliveries = repository.get_deliveries_for_scopes(eligible_scope_ids, as_of=None)
    candidate_deliveries: list[DeliveryEvidence] = []
    excluded_future_deliveries_count = 0
    for dr in all_scope_deliveries:
        if dr["delivery_date"] > as_of:
            excluded_future_deliveries_count += 1
            continue
        candidate_deliveries.append(_row_to_delivery(dr))

    if excluded_future_deliveries_count > 0:
        warnings.append(
            MissingEvidenceWarning(
                code="FUTURE_DELIVERIES_EXCLUDED",
                message=f"Excluded {excluded_future_deliveries_count} delivery record(s) after as_of={as_of}.",
            )
        )

    # 3. Associated ads (verify none are peer ads)
    raw_ad_ids = sorted({d.ad_id for d in candidate_deliveries})
    ads_by_id: dict[str, AdVariant] = {}
    for ar in repository.get_ads_by_ids(raw_ad_ids):
        ad = _row_to_ad(ar, p)
        if ad.ad_source == "peer":
            warnings.append(
                MissingEvidenceWarning(
                    code="PEER_AD_IN_CASE_DELIVERY",
                    message=f"Excluded peer ad {ad.ad_id} from candidate ads.",
                    ad_id=ad.ad_id,
                )
            )
            continue
        ads_by_id[ad.ad_id] = ad
        source_refs.append(SourceReference("ads", ad.ad_id, "candidate_ad"))
        for asset in ad.creative_assets:
            if not asset.exists:
                warnings.append(
                    MissingEvidenceWarning(
                        code="MISSING_MEDIA_FILE",
                        message=asset.error or f"Missing media: {asset.relative_path}",
                        ad_id=ad.ad_id,
                    )
                )

    candidate_deliveries = [d for d in candidate_deliveries if d.ad_id in ads_by_id]
    for d in candidate_deliveries:
        source_refs.append(SourceReference("delivery_report", d.delivery_id, "candidate_delivery"))

    candidate_delivery_ids = [d.delivery_id for d in candidate_deliveries]
    candidate_ad_ids = sorted(ads_by_id.keys())

    # 4. Independent one-to-many queries by delivery_id (no cross-table join multiplication)
    raw_outcomes = repository.get_outcome_reports_for_deliveries(candidate_delivery_ids, as_of=as_of)
    outcomes_by_delivery = resolve_outcome_reports(raw_outcomes, as_of=as_of)
    for did, ev_list in outcomes_by_delivery.items():
        for ev in ev_list:
            for h in ev.history:
                source_refs.append(SourceReference("outcome_reports", h.report_id, "outcome_report"))
            if ev.authoritative_report.status in ("pending", "open_review", "unavailable"):
                warnings.append(
                    MissingEvidenceWarning(
                        code="OUTCOME_NOT_SETTLED",
                        message=f"{ev.delivery_id} {ev.event} ({ev.stage}) is {ev.authoritative_report.status} as of {as_of}.",
                        delivery_id=did,
                    )
                )

    raw_secondaries = repository.get_secondary_reports_for_deliveries(candidate_delivery_ids, as_of=as_of)
    secondaries_by_delivery = resolve_secondary_reports(raw_secondaries, as_of=as_of)
    for did in candidate_delivery_ids:
        sec_list = secondaries_by_delivery.get(did, [])
        if not sec_list:
            warnings.append(
                MissingEvidenceWarning(
                    code="MISSING_SECONDARY_REPORT",
                    message=f"No secondary_reports row for {did} as of {as_of}.",
                    delivery_id=did,
                )
            )
        for sev in sec_list:
            for h in sev.history:
                source_refs.append(SourceReference("secondary_reports", h.report_id, "secondary_report"))
            if sev.authoritative_report.status in ("pending", "unavailable"):
                warnings.append(
                    MissingEvidenceWarning(
                        code="SECONDARY_NOT_SETTLED",
                        message=f"{did} secondary metric {sev.metric} is {sev.authoritative_report.status} as of {as_of}.",
                        delivery_id=did,
                    )
                )

    # 5. Ad limits for (eligible_scope_ids, candidate_ad_ids)
    raw_limits = repository.get_ad_limits(eligible_scope_ids, candidate_ad_ids, as_of=as_of)
    ad_limits = resolve_ad_limits(raw_limits, as_of=as_of)
    for al in ad_limits:
        for h in al.history:
            source_refs.append(SourceReference("ad_limits", h.limit_id, "ad_limit"))
        if al.has_conflict:
            warnings.append(
                MissingEvidenceWarning(
                    code="AD_LIMIT_CONFLICT",
                    message=al.conflict_note or "Conflicting active ad limits.",
                    scope_id=al.scope_id,
                    ad_id=al.ad_id,
                )
            )

    # 6. A/B comparisons involving candidate deliveries
    raw_ab = repository.get_ab_tests_for_deliveries(candidate_delivery_ids, as_of=as_of)
    ab_by_comp: dict[str, list[ComparisonArmRecord]] = defaultdict(list)
    for r in raw_ab:
        rec = ComparisonArmRecord(
            source_table="ab_tests",
            primary_key=f"{r['comparison_id']}:{r['arm_id']}:{r['delivery_id']}",
            comparison_id=r["comparison_id"],
            arm_id=r["arm_id"],
            delivery_id=r["delivery_id"],
            assignment_method=r["assignment_method"],
            changed_element=r["changed_element"],
            held_fixed=r["held_fixed"],
            reported_on=r["reported_on"],
        )
        ab_by_comp[rec.comparison_id].append(rec)
        source_refs.append(SourceReference("ab_tests", rec.primary_key, "ab_test_arm"))

    comparisons: list[ComparisonEvidence] = []
    for cid, arms in sorted(ab_by_comp.items()):
        comparisons.append(
            ComparisonEvidence(
                source_table="ab_tests",
                primary_key=cid,
                comparison_id=cid,
                reported_on=max(a.reported_on for a in arms),
                arms=arms,
                delivery_ids=sorted({a.delivery_id for a in arms}),
            )
        )

    # 7. Video segment metrics
    raw_vseg = repository.get_video_segments_for_deliveries(candidate_delivery_ids, as_of=as_of)
    video_segments_by_delivery: dict[str, list[VideoSegmentRecord]] = defaultdict(list)
    for r in raw_vseg:
        vrec = VideoSegmentRecord(
            source_table="video_segment_metrics",
            primary_key=r["segment_report_id"],
            segment_report_id=r["segment_report_id"],
            delivery_id=r["delivery_id"],
            segment_start_ms=r["segment_start_ms"],
            segment_end_ms=r["segment_end_ms"],
            playbacks_at_start=r["playbacks_at_start"],
            playbacks_at_end=r["playbacks_at_end"],
            cta_clicks=r["cta_clicks"],
            reported_on=r["reported_on"],
        )
        video_segments_by_delivery[vrec.delivery_id].append(vrec)
        source_refs.append(
            SourceReference("video_segment_metrics", vrec.segment_report_id, "video_segment")
        )

    # 8. Peer benchmarks (strictly separate from candidate scopes & deliveries)
    peer_benchmarks: list[PeerBenchmarkEvidence] = []
    raw_peer_ads = repository.get_peer_ads_for_campaign(request.campaign_id)
    if raw_peer_ads:
        peer_ad_ids = [r["ad_id"] for r in raw_peer_ads]
        peer_deliv_rows = repository.get_deliveries_for_ads(peer_ad_ids, as_of=as_of)
        peer_deliv_ids = [r["delivery_id"] for r in peer_deliv_rows]
        peer_scope_ids = sorted({r["scope_id"] for r in peer_deliv_rows})
        peer_scope_rows = repository.get_scopes_by_ids(peer_scope_ids)
        peer_scope_by_id = {
            r["scope_id"]: _row_to_scope(r, exclusion_reason="peer_benchmark_only")
            for r in peer_scope_rows
        }
        peer_outcomes = resolve_outcome_reports(
            repository.get_outcome_reports_for_deliveries(peer_deliv_ids, as_of=as_of),
            as_of=as_of,
        )
        peer_secondaries = resolve_secondary_reports(
            repository.get_secondary_reports_for_deliveries(peer_deliv_ids, as_of=as_of),
            as_of=as_of,
        )
        peer_vseg_rows = repository.get_video_segments_for_deliveries(peer_deliv_ids, as_of=as_of)
        peer_vseg_by_deliv: dict[str, list[VideoSegmentRecord]] = defaultdict(list)
        for r in peer_vseg_rows:
            peer_vseg_by_deliv[r["delivery_id"]].append(
                VideoSegmentRecord(
                    source_table="video_segment_metrics",
                    primary_key=r["segment_report_id"],
                    segment_report_id=r["segment_report_id"],
                    delivery_id=r["delivery_id"],
                    segment_start_ms=r["segment_start_ms"],
                    segment_end_ms=r["segment_end_ms"],
                    playbacks_at_start=r["playbacks_at_start"],
                    playbacks_at_end=r["playbacks_at_end"],
                    cta_clicks=r["cta_clicks"],
                    reported_on=r["reported_on"],
                )
            )

        delivs_by_peer_ad: dict[str, list[DeliveryEvidence]] = defaultdict(list)
        for dr in peer_deliv_rows:
            delivs_by_peer_ad[dr["ad_id"]].append(_row_to_delivery(dr))

        for ar in raw_peer_ads:
            pad = _row_to_ad(ar, p)
            p_delivs = delivs_by_peer_ad.get(pad.ad_id, [])
            p_dids = [d.delivery_id for d in p_delivs]
            p_scopes = [
                peer_scope_by_id[sid]
                for sid in sorted({d.scope_id for d in p_delivs})
                if sid in peer_scope_by_id
            ]
            source_refs.append(SourceReference("ads", pad.ad_id, "peer_benchmark_ad"))
            for d in p_delivs:
                source_refs.append(
                    SourceReference("delivery_report", d.delivery_id, "peer_benchmark_delivery")
                )
            peer_benchmarks.append(
                PeerBenchmarkEvidence(
                    source_table="ads",
                    primary_key=pad.ad_id,
                    ad=pad,
                    scopes=p_scopes,
                    deliveries=p_delivs,
                    outcomes_by_delivery={
                        did: peer_outcomes[did] for did in p_dids if did in peer_outcomes
                    },
                    secondaries_by_delivery={
                        did: peer_secondaries[did] for did in p_dids if did in peer_secondaries
                    },
                    video_segments_by_delivery={
                        did: peer_vseg_by_deliv[did]
                        for did in p_dids
                        if did in peer_vseg_by_deliv
                    },
                )
            )

    # Deduplicate source_references preserving order
    seen_refs: set[tuple[str, str, str]] = set()
    unique_refs: list[SourceReference] = []
    for ref in source_refs:
        key = (ref.source_table, ref.primary_key, ref.role)
        if key not in seen_refs:
            seen_refs.add(key)
            unique_refs.append(ref)

    return EvidenceBundle(
        request=request,
        brief=brief,
        eligible_scopes=eligible_scopes,
        excluded_scopes=excluded_scopes,
        candidate_deliveries=candidate_deliveries,
        excluded_future_deliveries_count=excluded_future_deliveries_count,
        ads_by_id=ads_by_id,
        outcomes_by_delivery=outcomes_by_delivery,
        secondaries_by_delivery=secondaries_by_delivery,
        ad_limits=ad_limits,
        comparisons=comparisons,
        video_segments_by_delivery=dict(video_segments_by_delivery),
        peer_benchmarks=peer_benchmarks,
        source_references=unique_refs,
        warnings=warnings,
    )
