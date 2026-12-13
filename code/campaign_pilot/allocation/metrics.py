"""Validated financial & performance metric calculations from EvidenceBundle."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional

from campaign_pilot.models import DeliveryEvidence, EvidenceBundle


@dataclass(frozen=True)
class CandidateMetrics:
    """Aggregated historical metrics at the (ad_id, scope_id) candidate grain."""

    ad_id: str
    scope_id: str
    delivery_ids: list[str]
    spend_usd: float
    impressions: int
    clicks: int
    confirmed_outcomes: Optional[int]
    outcome_status: str  # "confirmed" | "pending" | "unavailable" | "conflicting"
    cost_per_outcome_usd: Optional[float]
    net_value_usd: Optional[float]
    net_value_per_dollar: Optional[float]
    outcomes_per_dollar: Optional[float]
    secondary_metric: str
    secondary_numerator: Optional[int]
    secondary_denominator: int
    secondary_rate_pct: Optional[float]
    secondary_status: str  # "confirmed" | "pending" | "unavailable"
    meets_secondary_limit: Optional[bool]
    evidence_refs: list[str] = field(default_factory=list)


def _check_secondary_limit(rate_pct: Optional[float], op: str, limit_pct: float) -> Optional[bool]:
    if rate_pct is None:
        return None
    if op == "<=":
        return rate_pct <= limit_pct
    if op == ">=":
        return rate_pct >= limit_pct
    return None


def compute_candidate_metrics(bundle: EvidenceBundle) -> list[CandidateMetrics]:
    """
    Aggregate historical delivery, outcome, and secondary metrics per (ad_id, scope_id).

    - Uses only deliveries in `bundle.candidate_deliveries` (already filtered <= as_of and eligible scopes).
    - Matches `outcome_reports` where `stage == 'outcome'` and `event == request.success_event`.
    - Matches `secondary_reports` where `metric == request.secondary_metric`.
    - Never sums multiple versions of the same report (uses `authoritative_report`).
    - Never treats pending or unavailable reports as confirmed 0.
    - Never invents missing `outcome_value_usd` or `incentive_cost_usd`.
    """
    req = bundle.request
    by_pair: dict[tuple[str, str], list[DeliveryEvidence]] = defaultdict(list)
    for d in bundle.candidate_deliveries:
        by_pair[(d.ad_id, d.scope_id)].append(d)

    results: list[CandidateMetrics] = []
    for (ad_id, scope_id), deliveries in sorted(by_pair.items()):
        dids = [d.delivery_id for d in deliveries]
        spend = round(sum(d.spend_usd for d in deliveries), 4)
        imps = sum(d.impressions for d in deliveries)
        clicks = sum(d.clicks for d in deliveries)
        refs: list[str] = [scope_id, ad_id, *dids]

        # Primary outcomes
        out_total = 0
        out_statuses: list[str] = []
        for did in dids:
            matching = [
                ev
                for ev in bundle.outcomes_by_delivery.get(did, [])
                if ev.stage == "outcome" and ev.event == req.success_event
            ]
            if not matching:
                out_statuses.append("unavailable")
                continue
            for ev in matching:
                auth = ev.authoritative_report
                refs.append(auth.report_id)
                out_statuses.append(auth.status)
                if auth.count is not None and auth.status in ("confirmed", "signed", "reconciled"):
                    out_total += auth.count

        if out_statuses and all(s in ("confirmed", "signed", "reconciled") for s in out_statuses):
            outcome_status = "confirmed"
            confirmed_outcomes: Optional[int] = out_total
        elif any(s in ("pending", "open_review") for s in out_statuses):
            outcome_status = "pending"
            confirmed_outcomes = None
        else:
            outcome_status = "unavailable"
            confirmed_outcomes = None

        cpo: Optional[float] = None
        opd: Optional[float] = None
        net_val: Optional[float] = None
        nv_per_dollar: Optional[float] = None

        if outcome_status == "confirmed" and confirmed_outcomes is not None:
            if confirmed_outcomes > 0:
                cpo = round(spend / confirmed_outcomes, 4)
            if spend > 0:
                opd = round(confirmed_outcomes / spend, 6)
            if req.outcome_value_usd is not None:
                unit_net = req.outcome_value_usd - (req.incentive_cost_usd or 0.0)
                net_val = round(confirmed_outcomes * unit_net - spend, 4)
                if spend > 0:
                    nv_per_dollar = round(net_val / spend, 6)

        # Secondary metrics
        sec_num = 0
        sec_den = 0
        sec_statuses: list[str] = []
        for did in dids:
            matching_sec = [
                sev
                for sev in bundle.secondaries_by_delivery.get(did, [])
                if sev.metric == req.secondary_metric
            ]
            if not matching_sec:
                sec_statuses.append("unavailable")
                continue
            for sev in matching_sec:
                auth = sev.authoritative_report
                refs.append(auth.report_id)
                sec_statuses.append(auth.status)
                if auth.status == "confirmed" and auth.numerator is not None and auth.denominator:
                    sec_num += auth.numerator
                    sec_den += auth.denominator

        if sec_statuses and all(s == "confirmed" for s in sec_statuses) and sec_den > 0:
            sec_status = "confirmed"
            sec_num_out: Optional[int] = sec_num
            sec_rate: Optional[float] = round((sec_num / sec_den) * 100.0, 4)
            meets_limit = _check_secondary_limit(
                sec_rate, req.secondary_operator, req.secondary_limit_pct
            )
        elif any(s == "pending" for s in sec_statuses):
            sec_status = "pending"
            sec_num_out = None
            sec_rate = None
            meets_limit = None
        else:
            sec_status = "unavailable"
            sec_num_out = None
            sec_rate = None
            meets_limit = None

        results.append(
            CandidateMetrics(
                ad_id=ad_id,
                scope_id=scope_id,
                delivery_ids=dids,
                spend_usd=spend,
                impressions=imps,
                clicks=clicks,
                confirmed_outcomes=confirmed_outcomes,
                outcome_status=outcome_status,
                cost_per_outcome_usd=cpo,
                net_value_usd=net_val,
                net_value_per_dollar=nv_per_dollar,
                outcomes_per_dollar=opd,
                secondary_metric=req.secondary_metric,
                secondary_numerator=sec_num_out,
                secondary_denominator=sec_den,
                secondary_rate_pct=sec_rate,
                secondary_status=sec_status,
                meets_secondary_limit=meets_limit,
                evidence_refs=list(dict.fromkeys(refs)),
            )
        )

    return results
