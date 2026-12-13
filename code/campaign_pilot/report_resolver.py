"""Historically accurate report and ad-limit resolution as of request.as_of."""

from __future__ import annotations

from collections import defaultdict
from typing import Iterable, Mapping, Any

from .models import (
    AdLimitEvidence,
    AdLimitRecord,
    OutcomeEvidence,
    OutcomeReportRecord,
    SecondaryEvidence,
    SecondaryReportRecord,
)


def classify_outcome_status(
    count: int | None,
    settles_on: str | None,
    measurement_definition: str | None,
    as_of: str,
) -> str:
    """Classify an outcome_reports row using its actual count, settles_on, and measurement_definition."""
    mdef = (measurement_definition or "").lower()
    if count is None:
        if settles_on and settles_on > as_of:
            return "pending"
        if "open" in mdef or "still open" in mdef:
            return "open_review"
        if settles_on:
            return "pending"
        return "unavailable"

    if "placeholder" in mdef:
        return "placeholder"
    if "signed" in mdef:
        return "signed"
    if "reconcil" in mdef or "final" in mdef:
        return "reconciled"
    return "confirmed"


def _outcome_authority_rank(status: str) -> int:
    """Higher rank = more authoritative."""
    ranks = {
        "signed": 5,
        "reconciled": 5,
        "confirmed": 4,
        "placeholder": 2,
        "open_review": 1,
        "pending": 1,
        "unavailable": 0,
    }
    return ranks.get(status, 0)


def resolve_outcome_reports(
    rows: Iterable[Mapping[str, Any]], as_of: str
) -> dict[str, list[OutcomeEvidence]]:
    """
    Resolve outcome_reports grouped by (delivery_id, event, stage) as of `as_of`.

    - Filters out any row with reported_on > as_of.
    - Never sums multiple versions of the same (delivery_id, event, stage).
    - Never merges 'funnel' and 'outcome' stages.
    - Preserves full chronological history per (delivery_id, event, stage).
    """
    grouped: dict[tuple[str, str, str], list[OutcomeReportRecord]] = defaultdict(list)

    for r in rows:
        if r["reported_on"] > as_of:
            continue
        status = classify_outcome_status(
            r["count"], r["settles_on"], r["measurement_definition"], as_of
        )
        rec = OutcomeReportRecord(
            source_table="outcome_reports",
            primary_key=r["report_id"],
            report_id=r["report_id"],
            delivery_id=r["delivery_id"],
            event=r["event"],
            stage=r["stage"],
            count=r["count"],
            reported_on=r["reported_on"],
            settles_on=r["settles_on"],
            measurement_definition=r["measurement_definition"],
            status=status,
        )
        grouped[(rec.delivery_id, rec.event, rec.stage)].append(rec)

    by_delivery: dict[str, list[OutcomeEvidence]] = defaultdict(list)
    for (delivery_id, event, stage), records in sorted(grouped.items()):
        history = sorted(records, key=lambda x: (x.reported_on, x.report_id))
        # Authoritative selection: prefer settled/signed/reconciled/confirmed over placeholder/pending,
        # then most recent reported_on.
        best = max(
            history,
            key=lambda x: (_outcome_authority_rank(x.status), x.reported_on, x.report_id),
        )
        if len(history) == 1:
            note = f"Single report ({best.status}) as of {as_of}."
        else:
            note = (
                f"Selected {best.report_id} ({best.status}, reported {best.reported_on}) "
                f"from {len(history)} versions reported by {as_of}."
            )
        by_delivery[delivery_id].append(
            OutcomeEvidence(
                source_table="outcome_reports",
                primary_key=best.report_id,
                delivery_id=delivery_id,
                event=event,
                stage=stage,
                authoritative_report=best,
                history=history,
                resolution_note=note,
            )
        )

    return dict(by_delivery)


def classify_secondary_status(
    numerator: int | None,
    denominator: int | None,
    settles_on: str | None,
    as_of: str,
) -> tuple[str, float | None]:
    """Classify a secondary_reports row and compute rate_pct when confirmed."""
    if numerator is None or denominator is None or denominator == 0:
        if settles_on and (settles_on > as_of or numerator is None):
            return "pending", None
        return "unavailable", None
    rate_pct = round((numerator / denominator) * 100.0, 4)
    return "confirmed", rate_pct


def resolve_secondary_reports(
    rows: Iterable[Mapping[str, Any]], as_of: str
) -> dict[str, list[SecondaryEvidence]]:
    """
    Resolve secondary_reports grouped by (delivery_id, metric) as of `as_of`.

    - Filters out any row with reported_on > as_of.
    - Prefers confirmed over pending/unavailable, then latest reported_on.
    """
    grouped: dict[tuple[str, str], list[SecondaryReportRecord]] = defaultdict(list)

    for r in rows:
        if r["reported_on"] > as_of:
            continue
        status, rate_pct = classify_secondary_status(
            r["numerator"], r["denominator"], r["settles_on"], as_of
        )
        rec = SecondaryReportRecord(
            source_table="secondary_reports",
            primary_key=r["report_id"],
            report_id=r["report_id"],
            delivery_id=r["delivery_id"],
            metric=r["metric"],
            numerator=r["numerator"],
            denominator=r["denominator"],
            window_days=r["window_days"],
            reported_on=r["reported_on"],
            settles_on=r["settles_on"],
            status=status,
            rate_pct=rate_pct,
        )
        grouped[(rec.delivery_id, rec.metric)].append(rec)

    status_rank = {"confirmed": 3, "pending": 2, "unavailable": 1}
    by_delivery: dict[str, list[SecondaryEvidence]] = defaultdict(list)

    for (delivery_id, metric), records in sorted(grouped.items()):
        history = sorted(records, key=lambda x: (x.reported_on, x.report_id))
        best = max(
            history,
            key=lambda x: (status_rank.get(x.status, 0), x.reported_on, x.report_id),
        )
        if len(history) == 1:
            note = f"Single report ({best.status}) as of {as_of}."
        else:
            note = (
                f"Selected {best.report_id} ({best.status}, reported {best.reported_on}) "
                f"from {len(history)} versions reported by {as_of}."
            )
        by_delivery[delivery_id].append(
            SecondaryEvidence(
                source_table="secondary_reports",
                primary_key=best.report_id,
                delivery_id=delivery_id,
                metric=metric,
                authoritative_report=best,
                history=history,
                resolution_note=note,
            )
        )

    return dict(by_delivery)


def classify_limit_authority(reason: str, effective_on: str, as_of: str) -> str:
    rl = reason.lower()
    if effective_on > as_of or "next release" in rl or "next allocation window" in rl:
        return "future_release" if effective_on > as_of else "updated"
    if "signed" in rl:
        return "signed"
    if "updated" in rl or "revised" in rl or "current" in rl:
        return "updated"
    if "provisional" in rl or "earlier" in rl:
        return "provisional"
    return "other"


def resolve_ad_limits(
    rows: Iterable[Mapping[str, Any]], as_of: str
) -> list[AdLimitEvidence]:
    """
    Resolve ad_limits separately for each (scope_id, ad_id) as of `as_of`.

    - Excludes limits with reported_on > as_of.
    - Separates active limits (effective_on <= as_of) from future-effective limits (effective_on > as_of).
    - Among active limits, selects the latest effective_on, then latest reported_on.
    - Flags a conflict if multiple active limits share the exact latest (effective_on, reported_on)
      with differing max_spend_usd or remaining_capacity.
    """
    grouped: dict[tuple[str, str], list[AdLimitRecord]] = defaultdict(list)

    for r in rows:
        if r["reported_on"] > as_of:
            continue
        rec = AdLimitRecord(
            source_table="ad_limits",
            primary_key=r["limit_id"],
            limit_id=r["limit_id"],
            scope_id=r["scope_id"],
            ad_id=r["ad_id"],
            max_spend_usd=r["max_spend_usd"],
            remaining_capacity=r["remaining_capacity"],
            effective_on=r["effective_on"],
            reported_on=r["reported_on"],
            reason=r["reason"],
            authority_status=classify_limit_authority(r["reason"], r["effective_on"], as_of),
        )
        grouped[(rec.scope_id, rec.ad_id)].append(rec)

    resolved: list[AdLimitEvidence] = []
    for (scope_id, ad_id), records in sorted(grouped.items()):
        history = sorted(records, key=lambda x: (x.effective_on, x.reported_on, x.limit_id))
        active = [x for x in history if x.effective_on <= as_of]
        future = [x for x in history if x.effective_on > as_of]

        if not active:
            resolved.append(
                AdLimitEvidence(
                    source_table="ad_limits",
                    primary_key=future[0].limit_id if future else "none",
                    scope_id=scope_id,
                    ad_id=ad_id,
                    active_limit=None,
                    history=history,
                    future_limits=future,
                    has_conflict=False,
                    conflict_note="No limit effective on or before as_of; only future-effective limit(s) reported.",
                )
            )
            continue

        latest_eff = max(x.effective_on for x in active)
        at_eff = [x for x in active if x.effective_on == latest_eff]
        latest_rep = max(x.reported_on for x in at_eff)
        top_candidates = [x for x in at_eff if x.reported_on == latest_rep]

        has_conflict = False
        conflict_note = None
        if len(top_candidates) > 1:
            distinct_vals = {
                (c.max_spend_usd, c.remaining_capacity) for c in top_candidates
            }
            if len(distinct_vals) > 1:
                has_conflict = True
                conflict_note = (
                    f"Ambiguous tie at effective_on={latest_eff}, reported_on={latest_rep}: "
                    f"{[c.limit_id for c in top_candidates]}"
                )

        chosen = top_candidates[-1]
        resolved.append(
            AdLimitEvidence(
                source_table="ad_limits",
                primary_key=chosen.limit_id,
                scope_id=scope_id,
                ad_id=ad_id,
                active_limit=chosen,
                history=history,
                future_limits=future,
                has_conflict=has_conflict,
                conflict_note=conflict_note,
            )
        )

    return resolved
