"""Statistical uncertainty and risk assessment (Wilson confidence bounds)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

from campaign_pilot.models import MarketingRequest

from .metrics import CandidateMetrics


@dataclass(frozen=True)
class RiskAssessment:
    ad_id: str
    scope_id: str
    risk_level: str  # "low" | "moderate" | "high"
    wilson_lower_pct: Optional[float]
    wilson_upper_pct: Optional[float]
    crosses_secondary_limit: Optional[bool]
    risk_notes: list[str] = field(default_factory=list)


def wilson_interval_pct(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Compute 95% Wilson score confidence interval (in percent) for k/n."""
    if n <= 0:
        raise ValueError("Denominator n must be positive for Wilson interval.")
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = (z / denom) * math.sqrt((p * (1.0 - p) / n) + (z2 / (4.0 * n * n)))
    lo = max(0.0, (center - half) * 100.0)
    hi = min(100.0, (center + half) * 100.0)
    return round(lo, 2), round(hi, 2)


def assess_risk(req: MarketingRequest, m: CandidateMetrics) -> RiskAssessment:
    """Assess statistical and data-quality uncertainty for a candidate."""
    notes: list[str] = []
    w_lo: Optional[float] = None
    w_hi: Optional[float] = None
    crosses: Optional[bool] = None

    if m.outcome_status != "confirmed":
        notes.append(f"Primary outcome is {m.outcome_status}; statistical reliability cannot be established.")

    if m.secondary_status == "confirmed" and m.secondary_numerator is not None and m.secondary_denominator > 0:
        w_lo, w_hi = wilson_interval_pct(m.secondary_numerator, m.secondary_denominator)
        if req.secondary_operator == "<=":
            crosses = w_hi > req.secondary_limit_pct
        else:
            crosses = w_lo < req.secondary_limit_pct
        if m.secondary_denominator < 20:
            notes.append(
                f"Small secondary sample size (n={m.secondary_denominator}); 95% Wilson CI is [{w_lo}%, {w_hi}%]."
            )
        if crosses:
            notes.append(
                f"95% Wilson CI [{w_lo}%, {w_hi}%] crosses secondary limit {req.secondary_operator} {req.secondary_limit_pct}%."
            )
    else:
        notes.append(f"Secondary metric is {m.secondary_status}; compliance is uncertain.")

    if m.outcome_status != "confirmed" or m.secondary_status != "confirmed":
        level = "high"
    elif crosses or m.secondary_denominator < 15:
        level = "moderate"
    else:
        level = "low"

    return RiskAssessment(
        ad_id=m.ad_id,
        scope_id=m.scope_id,
        risk_level=level,
        wilson_lower_pct=w_lo,
        wilson_upper_pct=w_hi,
        crosses_secondary_limit=crosses,
        risk_notes=notes,
    )
