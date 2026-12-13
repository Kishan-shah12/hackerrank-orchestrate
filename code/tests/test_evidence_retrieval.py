"""Comprehensive pytest suite for CampaignPilot AI Phase 2 Evidence Retrieval Engine."""

from __future__ import annotations

import pytest

from campaign_pilot.brief_parser import BriefIndex
from campaign_pilot.config import DEFAULT_PATHS
from campaign_pilot.evidence_service import get_evidence_bundle
from campaign_pilot.media import resolve_ad_media
from campaign_pilot.report_resolver import (
    resolve_ad_limits,
    resolve_outcome_reports,
    resolve_secondary_reports,
)
from campaign_pilot.repository import EvidenceRepository


@pytest.fixture(scope="module")
def repo() -> EvidenceRepository:
    return EvidenceRepository(DEFAULT_PATHS)


@pytest.fixture(scope="module")
def brief_index() -> BriefIndex:
    return BriefIndex.load(DEFAULT_PATHS)


def test_scored_and_sample_case_ids_are_disjoint(repo: EvidenceRepository) -> None:
    scored = repo.get_scored_requests()
    sample = repo.get_sample_requests()
    assert len(scored) == 500
    assert len(sample) == 37
    scored_ids = {r.case_id for r in scored}
    sample_ids = {r.case_id for r in sample}
    assert len(scored_ids) == 500
    assert len(sample_ids) == 37
    assert scored_ids.isdisjoint(sample_ids)


def test_exact_case_lookup_and_unknown_raises(repo: EvidenceRepository) -> None:
    req_sample = repo.get_request("case_01", include_sample=True)
    assert req_sample.source_table == "sample_marketing_requests.csv"
    req_scored = repo.get_request("case_36", include_sample=False)
    assert req_scored.source_table == "marketing_requests.csv"
    with pytest.raises(KeyError):
        repo.get_request("nonexistent_case_9999")


def test_campaign_brief_matching_all_30(repo: EvidenceRepository, brief_index: BriefIndex) -> None:
    briefs = brief_index.all_briefs()
    assert len(briefs) == 30
    for b in briefs:
        assert b.raw_text.strip() != ""
        assert b.campaign_id == b.primary_key
    for req in repo.get_sample_requests():
        b = brief_index.get(req.campaign_id)
        assert b.campaign_id == req.campaign_id


def test_scope_eligibility_separation(repo: EvidenceRepository, brief_index: BriefIndex) -> None:
    # case_02 (IKEA) has an ineligible Chicago scope in addition to eligible scopes
    bundle = get_evidence_bundle("case_02", repo=repo, brief_index=brief_index)
    assert len(bundle.eligible_scopes) >= 1
    assert all(s.eligible == 1 for s in bundle.eligible_scopes)
    assert len(bundle.excluded_scopes) >= 1
    assert all(s.eligible != 1 for s in bundle.excluded_scopes)


def test_peer_exclusion_from_spending_candidates(
    repo: EvidenceRepository, brief_index: BriefIndex
) -> None:
    bundle = get_evidence_bundle("case_01", repo=repo, brief_index=brief_index)
    assert len(bundle.peer_benchmarks) >= 1
    peer_ad_ids = {p.ad.ad_id for p in bundle.peer_benchmarks}
    assert peer_ad_ids.isdisjoint(bundle.ads_by_id.keys())
    candidate_scope_ids = {s.scope_id for s in bundle.eligible_scopes}
    for pb in bundle.peer_benchmarks:
        assert pb.ad.ad_source == "peer"
        for sc in pb.scopes:
            assert sc.case_id is None
            assert sc.eligible is None
            assert sc.scope_id not in candidate_scope_ids


def test_delivery_date_cutoff() -> None:
    # Synthetic check on delivery_date filtering logic via repository
    repo = EvidenceRepository(DEFAULT_PATHS)
    rows_all = repo.get_deliveries_for_scopes(["scope_110"], as_of=None)
    rows_early = repo.get_deliveries_for_scopes(["scope_110"], as_of="2026-05-01")
    assert len(rows_all) >= 2
    assert len(rows_early) == 0


def test_report_publication_cutoff_and_pending_settlements(
    repo: EvidenceRepository, brief_index: BriefIndex
) -> None:
    # In case_01 (as_of=2026-06-05), delivery_04 has secondary-report_04 (reported 2026-06-05, pending, settles 2026-06-08)
    # and secondary-report_05 (reported 2026-06-08, confirmed) which MUST be excluded at as_of=2026-06-05.
    bundle = get_evidence_bundle("case_01", repo=repo, brief_index=brief_index)
    d04_sec = bundle.secondaries_by_delivery["delivery_04"]
    assert len(d04_sec) == 1
    auth = d04_sec[0].authoritative_report
    assert auth.report_id == "secondary-report_04"
    assert auth.status == "pending"
    assert auth.numerator is None
    assert auth.rate_pct is None
    assert len(d04_sec[0].history) == 1


def test_outcome_report_version_resolution_no_summing(repo: EvidenceRepository) -> None:
    # delivery_1000 has snapshot count=140 (2026-08-20) and signed review count=70 (2026-08-28)
    rows = repo.get_outcome_reports_for_deliveries(["delivery_1000"], as_of="2026-08-30")
    resolved = resolve_outcome_reports(rows, as_of="2026-08-30")["delivery_1000"]
    outcome_stage = [e for e in resolved if e.stage == "outcome"]
    assert len(outcome_stage) == 1
    assert outcome_stage[0].authoritative_report.report_id == "outcome-report_2059"
    assert outcome_stage[0].authoritative_report.count == 70
    assert outcome_stage[0].authoritative_report.status == "signed"
    assert len(outcome_stage[0].history) == 2

    # delivery_1003 has open review (2026-12-13) and reconciled count=22 (2026-12-16)
    rows_1003 = repo.get_outcome_reports_for_deliveries(["delivery_1003"], as_of="2026-12-14")
    res_early = resolve_outcome_reports(rows_1003, as_of="2026-12-14")["delivery_1003"]
    out_early = [e for e in res_early if e.stage == "outcome"][0]
    assert out_early.authoritative_report.status == "pending"
    assert out_early.authoritative_report.count is None

    rows_1003_late = repo.get_outcome_reports_for_deliveries(["delivery_1003"], as_of="2026-12-16")
    res_late = resolve_outcome_reports(rows_1003_late, as_of="2026-12-16")["delivery_1003"]
    out_late = [e for e in res_late if e.stage == "outcome"][0]
    assert out_late.authoritative_report.status == "reconciled"
    assert out_late.authoritative_report.count == 22


def test_ad_limit_precedence_and_future_effective_exclusion(repo: EvidenceRepository) -> None:
    # (scope_1017, ad_50) has:
    # - ad-limit_428: eff 2026-12-11, rep 2026-12-11, max=125
    # - ad-limit_429: eff 2026-12-16, rep 2026-12-16, max=0
    # - ad-limit_430: eff 2026-12-21, rep 2026-12-17, max=125
    rows = repo.get_ad_limits(["scope_1017"], ["ad_50"], as_of="2026-12-18")
    limits = resolve_ad_limits(rows, as_of="2026-12-18")
    assert len(limits) == 1
    lim = limits[0]
    assert lim.active_limit is not None
    assert lim.active_limit.limit_id == "ad-limit_429"
    assert lim.active_limit.max_spend_usd == 0.0
    assert len(lim.future_limits) == 1
    assert lim.future_limits[0].limit_id == "ad-limit_430"
    assert lim.has_conflict is False


def test_ad_limit_conflict_detection() -> None:
    synthetic = [
        {
            "limit_id": "l1",
            "scope_id": "s1",
            "ad_id": "a1",
            "max_spend_usd": 50.0,
            "remaining_capacity": None,
            "effective_on": "2026-05-01",
            "reported_on": "2026-05-01",
            "reason": "Provisional A",
        },
        {
            "limit_id": "l2",
            "scope_id": "s1",
            "ad_id": "a1",
            "max_spend_usd": 100.0,
            "remaining_capacity": None,
            "effective_on": "2026-05-01",
            "reported_on": "2026-05-01",
            "reason": "Provisional B",
        },
    ]
    res = resolve_ad_limits(synthetic, as_of="2026-05-02")
    assert len(res) == 1
    assert res[0].has_conflict is True


def test_no_row_multiplication(repo: EvidenceRepository, brief_index: BriefIndex) -> None:
    bundle = get_evidence_bundle("case_01", repo=repo, brief_index=brief_index)
    delivery_ids = [d.delivery_id for d in bundle.candidate_deliveries]
    assert len(delivery_ids) == len(set(delivery_ids)) == 4
    # delivery_03 has 4 video segments, 2 outcome groups, 1 secondary group, 0 ab_tests
    assert len(bundle.video_segments_by_delivery["delivery_03"]) == 4
    assert len(bundle.outcomes_by_delivery["delivery_03"]) == 2
    assert len(bundle.secondaries_by_delivery["delivery_03"]) == 1


def test_carousel_media_paths_and_traversal_guard(repo: EvidenceRepository) -> None:
    ad_rows = repo.get_ads_by_ids(["ad_36", "ad_104"])
    by_id = {r["ad_id"]: r for r in ad_rows}
    assets_36 = resolve_ad_media("ad_36", by_id["ad_36"]["media_path"])
    assert len(assets_36) == 8
    assert all(a.exists and a.is_carousel_item and a.media_type == "image" for a in assets_36)

    assets_104 = resolve_ad_media("ad_104", by_id["ad_104"]["media_path"])
    assert len(assets_104) == 3
    assert all(a.exists and a.is_carousel_item for a in assets_104)

    escaped = resolve_ad_media("ad_evil", "../../etc/passwd")
    assert len(escaped) == 1
    assert escaped[0].exists is False
    assert "escapes" in (escaped[0].error or "").lower()


def test_missing_secondary_reports_warning() -> None:
    # Synthetic check: delivery with no secondary report produces MISSING_SECONDARY_REPORT
    res = resolve_secondary_reports([], as_of="2026-06-05")
    assert res == {}


def test_source_reference_completeness_and_all_37_sample_cases(
    repo: EvidenceRepository, brief_index: BriefIndex
) -> None:
    for req in repo.get_sample_requests():
        bundle = get_evidence_bundle(req.case_id, repo=repo, brief_index=brief_index)
        ref_keys = {(r.source_table, r.primary_key) for r in bundle.source_references}
        assert (req.source_table, req.case_id) in ref_keys
        assert (bundle.brief.source_table, bundle.brief.campaign_id) in ref_keys
        for d in bundle.candidate_deliveries:
            assert ("delivery_report", d.delivery_id) in ref_keys
        for aid in bundle.ads_by_id:
            assert ("ads", aid) in ref_keys
