"""Deterministic A/B experiment analyzer grounded in EvidenceBundle."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, field
from typing import Any

from campaign_pilot.models import ComparisonEvidence, EvidenceBundle


@dataclass(frozen=True)
class ArmMetricSummary:
    arm_id: str
    delivery_ids: list[str]
    ad_ids: list[str]
    spend_usd: float
    impressions: int
    clicks: int
    primary_outcomes: int | None
    primary_status: str
    cost_per_outcome_usd: float | None
    secondary_numerator: int | None
    secondary_denominator: int
    secondary_rate_pct: float | None
    secondary_status: str
    meets_secondary_limit: bool | None
    changed_element: str
    held_fixed: str
    assignment_method: str


@dataclass(frozen=True)
class ExperimentAnalysisSummary:
    comparison_id: str
    reported_on: str
    arms: list[ArmMetricSummary]
    isolates_single_variable: bool
    comparable_audience_and_placement: bool
    causal_attribution_supported: bool
    causal_note: str
    recommendation_if_insufficient: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _check_limit(rate_pct: float | None, op: str, limit_pct: float) -> bool | None:
    if rate_pct is None:
        return None
    if op == "<=":
        return rate_pct <= limit_pct
    if op == ">=":
        return rate_pct >= limit_pct
    return None


def analyze_experiments(bundle: EvidenceBundle) -> list[ExperimentAnalysisSummary]:
    """Compute exact per-arm metrics and causal-isolation checks for completed A/B tests."""
    deliv_by_id = {d.delivery_id: d for d in bundle.candidate_deliveries}
    for pb in bundle.peer_benchmarks:
        for d in pb.deliveries:
            deliv_by_id.setdefault(d.delivery_id, d)

    req = bundle.request
    summaries: list[ExperimentAnalysisSummary] = []

    for comp in bundle.comparisons:
        arms_by_id = defaultdict(list)
        for arm in comp.arms:
            arms_by_id[arm.arm_id].append(arm)

        arm_summaries: list[ArmMetricSummary] = []
        for arm_id, arm_records in sorted(arms_by_id.items()):
            dids = [a.delivery_id for a in arm_records]
            ad_ids = sorted({deliv_by_id[did].ad_id for did in dids if did in deliv_by_id})
            spend = round(sum(deliv_by_id[did].spend_usd for did in dids if did in deliv_by_id), 4)
            imps = sum(deliv_by_id[did].impressions for did in dids if did in deliv_by_id)
            clicks = sum(deliv_by_id[did].clicks for did in dids if did in deliv_by_id)

            # Primary outcome matching request.success_event and stage='outcome'
            primary_total = 0
            primary_statuses: list[str] = []
            for did in dids:
                evs = [
                    e
                    for e in bundle.outcomes_by_delivery.get(did, [])
                    if e.stage == "outcome" and e.event == req.success_event
                ]
                if not evs:
                    primary_statuses.append("unavailable")
                for e in evs:
                    auth = e.authoritative_report
                    primary_statuses.append(auth.status)
                    if auth.count is not None and auth.status in ("confirmed", "signed", "reconciled"):
                        primary_total += auth.count

            if all(s in ("confirmed", "signed", "reconciled") for s in primary_statuses) and primary_statuses:
                p_status = "confirmed"
                p_val: int | None = primary_total
                cpo = round(spend / primary_total, 4) if primary_total > 0 else None
            elif any(s in ("pending", "open_review") for s in primary_statuses):
                p_status = "pending"
                p_val = None
                cpo = None
            else:
                p_status = "unavailable"
                p_val = None
                cpo = None

            # Secondary metric matching request.secondary_metric
            sec_num = 0
            sec_den = 0
            sec_statuses: list[str] = []
            for did in dids:
                sevs = [
                    s for s in bundle.secondaries_by_delivery.get(did, []) if s.metric == req.secondary_metric
                ]
                if not sevs:
                    sec_statuses.append("unavailable")
                for s in sevs:
                    auth = s.authoritative_report
                    sec_statuses.append(auth.status)
                    if auth.status == "confirmed" and auth.numerator is not None and auth.denominator:
                        sec_num += auth.numerator
                        sec_den += auth.denominator

            if all(s == "confirmed" for s in sec_statuses) and sec_statuses and sec_den > 0:
                s_status = "confirmed"
                s_num_out: int | None = sec_num
                s_rate: float | None = round((sec_num / sec_den) * 100.0, 4)
                meets = _check_limit(s_rate, req.secondary_operator, req.secondary_limit_pct)
            elif any(s == "pending" for s in sec_statuses):
                s_status = "pending"
                s_num_out = None
                s_rate = None
                meets = None
            else:
                s_status = "unavailable"
                s_num_out = None
                s_rate = None
                meets = None

            arm_summaries.append(
                ArmMetricSummary(
                    arm_id=arm_id,
                    delivery_ids=dids,
                    ad_ids=ad_ids,
                    spend_usd=spend,
                    impressions=imps,
                    clicks=clicks,
                    primary_outcomes=p_val,
                    primary_status=p_status,
                    cost_per_outcome_usd=cpo,
                    secondary_numerator=s_num_out,
                    secondary_denominator=sec_den,
                    secondary_rate_pct=s_rate,
                    secondary_status=s_status,
                    meets_secondary_limit=meets,
                    changed_element=arm_records[0].changed_element,
                    held_fixed=arm_records[0].held_fixed,
                    assignment_method=arm_records[0].assignment_method,
                )
            )

        all_changed = " ".join(a.changed_element.lower() for a in comp.arms)
        all_assign = " ".join(a.assignment_method.lower() for a in comp.arms)
        all_fixed = " ".join(a.held_fixed.lower() for a in comp.arms)

        multi_var = "both " in all_changed or "multiple" in all_changed or " and " in all_changed.split("changed")[-1][:60]
        confounded_assign = any(
            k in all_assign
            for k in (
                "overlap",
                "cannot clear",
                "unlinked",
                "automatic audience expansion",
                "still open",
                "repeat shoppers",
            )
        )
        comparable = ("audience" in all_fixed or "random" in all_assign) and not confounded_assign
        isolates = not multi_var
        causal_ok = comparable and isolates and all(a.primary_status == "confirmed" for a in arm_summaries)

        if causal_ok:
            note = "Randomized/comparable assignment isolating a single primary change with settled outcomes."
            rec = None
        else:
            reasons = []
            if not isolates:
                reasons.append("multiple creative elements varied simultaneously")
            if not comparable:
                reasons.append("assignment/audience/placement comparability is compromised or unverified")
            if not all(a.primary_status == "confirmed" for a in arm_summaries):
                reasons.append("one or more arms have pending or unavailable outcomes")
            note = "Causal attribution is unsupported: " + "; ".join(reasons) + "."
            rec = "Run a controlled A/B test holding audience, placement, offer, and spend fixed while changing one primary creative variable."

        summaries.append(
            ExperimentAnalysisSummary(
                comparison_id=comp.comparison_id,
                reported_on=comp.reported_on,
                arms=arm_summaries,
                isolates_single_variable=isolates,
                comparable_audience_and_placement=comparable,
                causal_attribution_supported=causal_ok,
                causal_note=note,
                recommendation_if_insufficient=rec,
            )
        )

    return summaries
