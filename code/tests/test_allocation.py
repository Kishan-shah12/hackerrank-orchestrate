"""Comprehensive pytest suite for CampaignPilot AI Phase 4 Allocation Engine."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from campaign_pilot.ai.schemas import CampaignAnalysis, ProposedTest
from campaign_pilot.allocation.candidate_scorer import score_candidates
from campaign_pilot.allocation.decision_engine import (
    AllocationDecision,
    decide_case,
    serialize_to_output_row,
)
from campaign_pilot.allocation.metrics import CandidateMetrics, compute_candidate_metrics
from campaign_pilot.allocation.optimizer import AllocationItem, optimize_allocations
from campaign_pilot.allocation.risk import assess_risk, wilson_interval_pct
from campaign_pilot.allocation.validation import DecisionValidationError, validate_decision
from campaign_pilot.evidence_service import get_evidence_bundle
from campaign_pilot.models import (
    AdLimitEvidence,
    AdLimitRecord,
    AdVariant,
    CandidateScope,
    DeliveryEvidence,
    EvidenceBundle,
    OutcomeEvidence,
    OutcomeReportRecord,
    SecondaryEvidence,
    SecondaryReportRecord,
)


def test_real_cost_per_outcome_case_01_no_ai() -> None:
    decision, bundle, row = decide_case("case_01", use_ai=False)
    assert decision.ai_mode == "diagnostic_no_ai"
    assert decision.objective == "cost_per_outcome"
    # ad_12/scope_110 ($55 limit) and ad_13/scope_29 ($110 scope cap) -> $165 allocated, $15 unallocated
    total_alloc = sum(a.allocation_usd for a in decision.allocations)
    assert total_alloc == 165.0
    assert decision.unallocated_budget_usd == 15.0
    assert abs((total_alloc + decision.unallocated_budget_usd) - bundle.request.budget_usd) < 1e-6
    assert json.loads(row["allocations_json"])
    assert row["case_id"] == "case_01"


def test_real_net_value_case_12_exact_formula() -> None:
    decision, bundle, _ = decide_case("case_12", use_ai=False)
    assert decision.objective == "net_value"
    by_pair = {(c.metrics.ad_id, c.metrics.scope_id): c for c in decision.scored_candidates}
    # Verified against sample_output.csv: ad_51/scope_46 = 19 * 26 - 58 = 436.0
    assert by_pair[("ad_51", "scope_46")].metrics.net_value_usd == 436.0
    # ad_53/scope_101 = 15 * 26 - 61 = 329.0 (highest net value per dollar = 5.3934)
    assert by_pair[("ad_53", "scope_101")].metrics.net_value_usd == 329.0
    # ad_52 has pending secondary report -> must NOT receive allocation
    assert by_pair[("ad_52", "scope_46")].eligible_for_allocation is False
    assert by_pair[("ad_52", "scope_101")].eligible_for_allocation is False
    # ad_51 violates playset_return_rate <= 13% -> must NOT receive allocation
    assert by_pair[("ad_51", "scope_46")].eligible_for_allocation is False


def test_real_max_confirmed_outcomes_case_54() -> None:
    decision, bundle, _ = decide_case("case_54", use_ai=False)
    assert decision.objective == "max_confirmed_outcomes"
    total_alloc = sum(a.allocation_usd for a in decision.allocations)
    assert abs((total_alloc + decision.unallocated_budget_usd) - bundle.request.budget_usd) < 1e-6


def test_missing_economic_inputs_for_net_value_fails_safe() -> None:
    bundle = get_evidence_bundle("case_12")
    req_missing = replace(bundle.request, outcome_value_usd=None)
    bundle_missing = replace(bundle, request=req_missing)
    metrics = compute_candidate_metrics(bundle_missing)
    scored = score_candidates(bundle_missing, metrics)
    assert all(not s.eligible_for_allocation for s in scored)
    opt = optimize_allocations(bundle_missing, scored)
    assert opt.allocations == []
    assert opt.unallocated_budget_usd == bundle.request.budget_usd


def test_pending_outcomes_and_missing_secondary_excluded() -> None:
    bundle = get_evidence_bundle("case_01")
    # Make delivery_02 outcome pending and remove secondary report for delivery_03
    new_outcomes = dict(bundle.outcomes_by_delivery)
    new_outcomes["delivery_02"] = [
        OutcomeEvidence(
            source_table="outcome_reports",
            primary_key="r_pend",
            delivery_id="delivery_02",
            event=bundle.request.success_event,
            stage="outcome",
            authoritative_report=OutcomeReportRecord(
                source_table="outcome_reports",
                primary_key="r_pend",
                report_id="r_pend",
                delivery_id="delivery_02",
                event=bundle.request.success_event,
                stage="outcome",
                count=None,
                reported_on="2026-06-05",
                settles_on="2026-06-09",
                measurement_definition="Open",
                status="pending",
            ),
        )
    ]
    new_secs = dict(bundle.secondaries_by_delivery)
    new_secs.pop("delivery_03", None)
    b2 = replace(bundle, outcomes_by_delivery=new_outcomes, secondaries_by_delivery=new_secs)
    scored = score_candidates(b2, compute_candidate_metrics(b2))
    assert all(not s.eligible_for_allocation for s in scored)
    opt = optimize_allocations(b2, scored)
    assert opt.allocations == []
    assert opt.unallocated_budget_usd == bundle.request.budget_usd


def test_wilson_interval_and_small_sample_risk() -> None:
    lo, hi = wilson_interval_pct(1, 10)
    assert 0.0 <= lo < 10.0 < hi <= 100.0
    m = CandidateMetrics(
        ad_id="ad_1",
        scope_id="sc_1",
        delivery_ids=["d1"],
        spend_usd=50.0,
        impressions=1000,
        clicks=20,
        confirmed_outcomes=5,
        outcome_status="confirmed",
        cost_per_outcome_usd=10.0,
        net_value_usd=None,
        net_value_per_dollar=None,
        outcomes_per_dollar=0.1,
        secondary_metric="return_rate",
        secondary_numerator=1,
        secondary_denominator=10,
        secondary_rate_pct=10.0,
        secondary_status="confirmed",
        meets_secondary_limit=True,
    )
    req = get_evidence_bundle("case_01").request
    risk = assess_risk(req, m)
    assert risk.risk_level == "moderate"
    assert risk.crosses_secondary_limit is True
    assert len(risk.risk_notes) >= 1


def test_ad_limit_conflict_blocks_allocation() -> None:
    bundle = get_evidence_bundle("case_01")
    conflicting = [
        AdLimitEvidence(
            source_table="ad_limits",
            primary_key="l1",
            scope_id="scope_110",
            ad_id="ad_12",
            active_limit=AdLimitRecord(
                source_table="ad_limits",
                primary_key="l1",
                limit_id="l1",
                scope_id="scope_110",
                ad_id="ad_12",
                max_spend_usd=55.0,
                remaining_capacity=None,
                effective_on="2026-06-05",
                reported_on="2026-06-05",
                reason="Provisional",
                authority_status="provisional",
            ),
            has_conflict=True,
            conflict_note="Ambiguous tie",
        )
    ]
    b2 = replace(bundle, ad_limits=conflicting)
    scored = score_candidates(b2, compute_candidate_metrics(b2))
    by_pair = {(c.metrics.ad_id, c.metrics.scope_id): c for c in scored}
    assert by_pair[("ad_12", "scope_110")].eligible_for_allocation is False


def test_validator_fails_closed_on_invalid_allocations() -> None:
    bundle = get_evidence_bundle("case_01")
    scored = score_candidates(bundle, compute_candidate_metrics(bundle))

    # 1. Over-budget allocation must raise
    bad_decision = AllocationDecision(
        case_id="case_01",
        objective="cost_per_outcome",
        ai_mode="diagnostic_no_ai",
        scored_candidates=scored,
        allocations=[
            AllocationItem("ad_12", "scope_110", 500.0, None, None, "over budget"),
        ],
        unallocated_budget_usd=0.0,
        test_recommendations=[],
        experiment_summaries=[],
        ai_analysis=None,
        evidence_refs=[{"source_id": "case_01", "detail": "test"}],
        rationale="bad",
    )
    with pytest.raises(DecisionValidationError):
        validate_decision(bad_decision, bundle)

    # 2. Peer ad allocation must raise
    peer_id = bundle.peer_benchmarks[0].ad.ad_id
    peer_decision = replace(
        bad_decision,
        allocations=[AllocationItem(peer_id, "scope_110", 10.0, None, None, "peer")],
        unallocated_budget_usd=170.0,
    )
    with pytest.raises(DecisionValidationError):
        validate_decision(peer_decision, bundle)

    # 3. Hallucinated evidence_ref must raise
    bad_ref_decision = replace(
        bad_decision,
        allocations=[],
        unallocated_budget_usd=180.0,
        evidence_refs=[{"source_id": "FAKE_ID_999", "detail": "fake"}],
    )
    with pytest.raises(DecisionValidationError):
        validate_decision(bad_ref_decision, bundle)


def test_test_budget_not_double_counted() -> None:
    bundle = get_evidence_bundle("case_01")
    scored = score_candidates(bundle, compute_candidate_metrics(bundle))
    fake_ai = CampaignAnalysis(
        case_id="case_01",
        campaign_understanding="u",
        primary_objective_interpretation="p",
        secondary_constraint_interpretation="s",
        proposed_tests=[
            ProposedTest(
                test_goal="Test new opening",
                arms=["control", "new_opening"],
                primary_variable_changed="video opening",
                held_fixed=["Seattle audience", "copy", "CTA"],
                decision_rule="Switch if CPA drops and uninstalls <= 10%",
                evidence_refs=["delivery_03"],
            )
        ],
        strategic_conclusion="Fund Boston text and Seattle video.",
    )
    opt = optimize_allocations(bundle, scored, ai_analysis=fake_ai)
    assert opt.unallocated_budget_usd == 15.0
    assert len(opt.test_recommendations) == 1
    assert opt.test_recommendations[0].available_for_test_usd == 15.0


def test_real_cases_regression_across_six_diverse_cases() -> None:
    # 6 real cases across all 3 objectives + pending/excluded/peer/ab_test
    for cid in ("case_01", "case_02", "case_12", "case_36", "case_37", "case_54"):
        decision, bundle, serialized = decide_case(cid, use_ai=False)
        total_alloc = sum(a.allocation_usd for a in decision.allocations)
        assert abs((total_alloc + decision.unallocated_budget_usd) - bundle.request.budget_usd) < 1e-2
        assert isinstance(json.loads(serialized["allocations_json"]), list)
        assert isinstance(json.loads(serialized["decision_metrics_json"]), list)
