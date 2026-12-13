"""Fail-closed independent validator for AllocationDecision."""

from __future__ import annotations

from typing import TYPE_CHECKING

from campaign_pilot.ai.schemas import collect_valid_evidence_ids
from campaign_pilot.models import EvidenceBundle

if TYPE_CHECKING:
    from .decision_engine import AllocationDecision


class DecisionValidationError(ValueError):
    """Raised when an AllocationDecision violates hard financial or evidence invariants."""


def validate_decision(decision: "AllocationDecision", bundle: EvidenceBundle) -> None:
    """
    Independently verify all hard invariants on `decision`. Fail closed on any violation.
    """
    req = bundle.request
    eligible_scope_by_id = {s.scope_id: s for s in bundle.eligible_scopes if s.eligible == 1}
    valid_ids = collect_valid_evidence_ids(bundle)

    if decision.case_id != req.case_id:
        raise DecisionValidationError(
            f"case_id mismatch: {decision.case_id} != {req.case_id}"
        )

    if decision.unallocated_budget_usd < -1e-6:
        raise DecisionValidationError(
            f"Negative unallocated_budget_usd: {decision.unallocated_budget_usd}"
        )

    total_allocated = 0.0
    allocated_by_scope: dict[str, float] = {}
    allocated_by_pair: dict[tuple[str, str], float] = {}

    candidate_by_pair = {
        (c.metrics.ad_id, c.metrics.scope_id): c for c in decision.scored_candidates
    }

    for item in decision.allocations:
        if item.allocation_usd < 0:
            raise DecisionValidationError(
                f"Negative allocation {item.allocation_usd} for ({item.ad_variant_id}, {item.scope_id})"
            )
        if item.scope_id not in eligible_scope_by_id:
            raise DecisionValidationError(
                f"Allocation to ineligible or unknown scope_id={item.scope_id}"
            )
        ad = bundle.ads_by_id.get(item.ad_variant_id)
        if ad is None or ad.ad_source == "peer":
            raise DecisionValidationError(
                f"Allocation to invalid or peer ad_variant_id={item.ad_variant_id}"
            )

        cand = candidate_by_pair.get((item.ad_variant_id, item.scope_id))
        if cand is None or not cand.eligible_for_allocation:
            raise DecisionValidationError(
                f"Allocation to unsupported/ineligible candidate ({item.ad_variant_id}, {item.scope_id})"
            )
        if cand.metrics.meets_secondary_limit is not True:
            raise DecisionValidationError(
                f"Allocation to candidate ({item.ad_variant_id}, {item.scope_id}) without confirmed secondary compliance"
            )

        total_allocated += item.allocation_usd
        allocated_by_scope[item.scope_id] = allocated_by_scope.get(item.scope_id, 0.0) + item.allocation_usd
        allocated_by_pair[(item.scope_id, item.ad_variant_id)] = (
            allocated_by_pair.get((item.scope_id, item.ad_variant_id), 0.0) + item.allocation_usd
        )

    if total_allocated > req.budget_usd + 1e-2:
        raise DecisionValidationError(
            f"Total allocated ${total_allocated:.2f} exceeds budget ${req.budget_usd:.2f}"
        )

    if abs((total_allocated + decision.unallocated_budget_usd) - req.budget_usd) > 1e-2:
        raise DecisionValidationError(
            f"Budget reconciliation failed: {total_allocated:.2f} + {decision.unallocated_budget_usd:.2f} != {req.budget_usd:.2f}"
        )

    for sid, s_total in allocated_by_scope.items():
        cap = eligible_scope_by_id[sid].max_spend_usd
        if cap is not None and s_total > cap + 1e-2:
            raise DecisionValidationError(
                f"Scope {sid} allocation ${s_total:.2f} exceeds max_spend_usd ${cap:.2f}"
            )

    for al in bundle.ad_limits:
        pair_total = allocated_by_pair.get((al.scope_id, al.ad_id), 0.0)
        if pair_total > 0:
            if al.has_conflict:
                raise DecisionValidationError(
                    f"Allocated to ({al.scope_id}, {al.ad_id}) despite unresolved ad_limit conflict"
                )
            if al.active_limit is not None and al.active_limit.max_spend_usd is not None:
                if pair_total > al.active_limit.max_spend_usd + 1e-2:
                    raise DecisionValidationError(
                        f"Pair ({al.scope_id}, {al.ad_id}) allocation ${pair_total:.2f} exceeds active limit ${al.active_limit.max_spend_usd:.2f}"
                    )

    for ref in decision.evidence_refs:
        if ref["source_id"] not in valid_ids:
            raise DecisionValidationError(
                f"Invalid evidence reference source_id={ref['source_id']!r}"
            )
