"""Hard eligibility, spend-cap, and secondary-limit constraint checks."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from campaign_pilot.models import AdLimitEvidence, EvidenceBundle

from .metrics import CandidateMetrics


@dataclass(frozen=True)
class ConstraintEvaluation:
    ad_id: str
    scope_id: str
    eligible: bool
    max_spend_usd: float
    blocking_reasons: list[str] = field(default_factory=list)
    limit_refs: list[str] = field(default_factory=list)


def evaluate_constraints(bundle: EvidenceBundle, m: CandidateMetrics) -> ConstraintEvaluation:
    """Enforce scope eligibility, ad eligibility, scope caps, active ad_limits, and secondary limits."""
    reasons: list[str] = []
    refs: list[str] = []

    scope_by_id = {s.scope_id: s for s in bundle.eligible_scopes}
    scope = scope_by_id.get(m.scope_id)
    if scope is None or scope.eligible != 1:
        reasons.append(f"Scope {m.scope_id} is not eligible.")

    ad = bundle.ads_by_id.get(m.ad_id)
    if ad is None:
        reasons.append(f"Ad {m.ad_id} is not in eligible campaign ads.")
    elif ad.ad_source == "peer":
        reasons.append(f"Ad {m.ad_id} is a peer benchmark ad and cannot receive spend.")

    # Cap starts at request budget
    caps: list[float] = [bundle.request.budget_usd]
    if scope is not None and scope.max_spend_usd is not None:
        caps.append(scope.max_spend_usd)
        refs.append(scope.scope_id)

    # Check active ad_limits for (scope_id, ad_id)
    matching_limits: list[AdLimitEvidence] = [
        al for al in bundle.ad_limits if al.scope_id == m.scope_id and al.ad_id == m.ad_id
    ]
    for al in matching_limits:
        if al.has_conflict:
            reasons.append(f"Conflicting active ad_limits for ({m.scope_id}, {m.ad_id}): {al.conflict_note}")
        if al.active_limit is not None:
            refs.append(al.active_limit.limit_id)
            if al.active_limit.max_spend_usd is not None:
                caps.append(al.active_limit.max_spend_usd)
            if al.active_limit.remaining_capacity is not None and al.active_limit.remaining_capacity <= 0:
                reasons.append(
                    f"Ad limit {al.active_limit.limit_id} has remaining_capacity={al.active_limit.remaining_capacity}."
                )

    effective_cap = max(0.0, round(min(caps), 2)) if caps else 0.0
    if effective_cap <= 0.0:
        reasons.append("Effective spend cap is $0.00.")

    # Secondary constraint check: fail closed on violations, pending, or missing reports
    if m.secondary_status == "confirmed":
        if m.meets_secondary_limit is False:
            reasons.append(
                f"Secondary metric {m.secondary_metric}={m.secondary_rate_pct}% violates "
                f"{bundle.request.secondary_operator} {bundle.request.secondary_limit_pct}%."
            )
    elif m.secondary_status == "pending":
        reasons.append(
            f"Secondary metric {m.secondary_metric} is pending settlement as of {bundle.request.as_of}."
        )
    else:
        reasons.append(
            f"Secondary metric {m.secondary_metric} is unavailable (missing report or zero denominator)."
        )

    return ConstraintEvaluation(
        ad_id=m.ad_id,
        scope_id=m.scope_id,
        eligible=len(reasons) == 0,
        max_spend_usd=effective_cap if len(reasons) == 0 else 0.0,
        blocking_reasons=reasons,
        limit_refs=list(dict.fromkeys(refs)),
    )
