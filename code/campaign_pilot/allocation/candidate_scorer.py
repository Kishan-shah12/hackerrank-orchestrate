"""Candidate scoring combining metrics, objective, constraints, and statistical risk."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from campaign_pilot.models import EvidenceBundle

from .constraints import ConstraintEvaluation, evaluate_constraints
from .metrics import CandidateMetrics
from .objective import ObjectiveEvaluation, evaluate_objective
from .risk import RiskAssessment, assess_risk


@dataclass(frozen=True)
class ScoredCandidate:
    metrics: CandidateMetrics
    objective: ObjectiveEvaluation
    constraints: ConstraintEvaluation
    risk: RiskAssessment
    eligible_for_allocation: bool
    max_allocatable_usd: float
    priority_score: Optional[float]
    exclusion_reasons: list[str] = field(default_factory=list)


def score_candidates(
    bundle: EvidenceBundle,
    metrics_list: list[CandidateMetrics],
) -> list[ScoredCandidate]:
    """Score all (ad_id, scope_id) candidates deterministically."""
    scored: list[ScoredCandidate] = []
    for m in metrics_list:
        obj = evaluate_objective(bundle.request, m)
        con = evaluate_constraints(bundle, m)
        risk = assess_risk(bundle.request, m)

        reasons = list(con.blocking_reasons)
        if not obj.supported:
            reasons.append(obj.reason)

        eligible = con.eligible and obj.supported
        max_alloc = con.max_spend_usd if eligible else 0.0
        priority = obj.efficiency_score if eligible else None

        scored.append(
            ScoredCandidate(
                metrics=m,
                objective=obj,
                constraints=con,
                risk=risk,
                eligible_for_allocation=eligible,
                max_allocatable_usd=max_alloc,
                priority_score=priority,
                exclusion_reasons=reasons,
            )
        )
    return scored
