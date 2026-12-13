"""Separate objective evaluators for cost_per_outcome, net_value, and max_confirmed_outcomes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from campaign_pilot.models import MarketingRequest

from .metrics import CandidateMetrics


@dataclass(frozen=True)
class ObjectiveEvaluation:
    objective: str
    supported: bool
    primary_metric_name: str
    primary_metric_value: Optional[float]
    primary_metric_unit: str
    efficiency_score: Optional[float]  # Higher is better for ranking eligible candidates
    reason: str


def evaluate_objective(req: MarketingRequest, m: CandidateMetrics) -> ObjectiveEvaluation:
    """Evaluate a candidate's performance under the request's specific objective."""
    obj = req.objective

    if m.outcome_status != "confirmed" or m.confirmed_outcomes is None:
        return ObjectiveEvaluation(
            objective=obj,
            supported=False,
            primary_metric_name=obj,
            primary_metric_value=None,
            primary_metric_unit="USD" if obj in ("cost_per_outcome", "net_value") else "outcomes",
            efficiency_score=None,
            reason=f"Primary outcome status is {m.outcome_status}, not confirmed.",
        )

    if obj == "cost_per_outcome":
        if m.confirmed_outcomes <= 0 or m.cost_per_outcome_usd is None or m.cost_per_outcome_usd <= 0:
            return ObjectiveEvaluation(
                objective=obj,
                supported=False,
                primary_metric_name="cost_per_outcome",
                primary_metric_value=None,
                primary_metric_unit="USD",
                efficiency_score=None,
                reason="Zero confirmed qualifying outcomes; cost_per_outcome is undefined.",
            )
        # Higher efficiency = lower CPA = 1 / CPA
        return ObjectiveEvaluation(
            objective=obj,
            supported=True,
            primary_metric_name="cost_per_outcome",
            primary_metric_value=m.cost_per_outcome_usd,
            primary_metric_unit="USD",
            efficiency_score=round(1.0 / m.cost_per_outcome_usd, 8),
            reason=f"Confirmed CPA is ${m.cost_per_outcome_usd:.2f} ({m.confirmed_outcomes} outcomes / ${m.spend_usd:.2f}).",
        )

    if obj == "net_value":
        if req.outcome_value_usd is None or m.net_value_usd is None or m.net_value_per_dollar is None:
            return ObjectiveEvaluation(
                objective=obj,
                supported=False,
                primary_metric_name="net_value",
                primary_metric_value=None,
                primary_metric_unit="USD",
                efficiency_score=None,
                reason="Missing outcome_value_usd; net_value cannot be computed without inventing economic value.",
            )
        if m.net_value_usd <= 0:
            return ObjectiveEvaluation(
                objective=obj,
                supported=False,
                primary_metric_name="net_value",
                primary_metric_value=m.net_value_usd,
                primary_metric_unit="USD",
                efficiency_score=None,
                reason=f"Non-positive historical net_value (${m.net_value_usd:.2f}); forward spend unsupported.",
            )
        return ObjectiveEvaluation(
            objective=obj,
            supported=True,
            primary_metric_name="net_value",
            primary_metric_value=m.net_value_usd,
            primary_metric_unit="USD",
            efficiency_score=m.net_value_per_dollar,
            reason=f"Confirmed net_value is ${m.net_value_usd:.2f} (${m.net_value_per_dollar:.4f} per $1 spend).",
        )

    if obj == "max_confirmed_outcomes":
        if m.confirmed_outcomes <= 0 or m.outcomes_per_dollar is None:
            return ObjectiveEvaluation(
                objective=obj,
                supported=False,
                primary_metric_name="confirmed_outcomes",
                primary_metric_value=float(m.confirmed_outcomes),
                primary_metric_unit="outcomes",
                efficiency_score=None,
                reason="Zero confirmed outcomes; forward spend unsupported for outcome maximization.",
            )
        return ObjectiveEvaluation(
            objective=obj,
            supported=True,
            primary_metric_name="confirmed_outcomes",
            primary_metric_value=float(m.confirmed_outcomes),
            primary_metric_unit="outcomes",
            efficiency_score=m.outcomes_per_dollar,
            reason=f"{m.confirmed_outcomes} confirmed outcomes ({m.outcomes_per_dollar:.4f} outcomes per $1 spend).",
        )

    raise ValueError(f"Unsupported objective: {obj}")
