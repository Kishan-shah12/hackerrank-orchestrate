"""Independent evaluator for CampaignPilot AI (Phase 5).

Verifies Evidence, Reasoning, and Decision invariants for every row in an output CSV
against the ground-truth EvidenceBundle without trusting the agent's rationale.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from campaign_pilot.ai.schemas import collect_valid_evidence_ids
from campaign_pilot.config import DEFAULT_PATHS, DatasetPaths
from campaign_pilot.evidence_service import get_evidence_bundle
from campaign_pilot.repository import EvidenceRepository


@dataclass(frozen=True)
class CaseVerdict:
    case_id: str
    passed: bool
    evidence_ok: bool
    reasoning_ok: bool
    decision_ok: bool
    issues: list[str] = field(default_factory=list)


def evaluate_output_row(
    row: dict[str, str],
    *,
    paths: Optional[DatasetPaths] = None,
    include_sample: bool = False,
) -> CaseVerdict:
    """Independently evaluate one output CSV row against its EvidenceBundle."""
    p = paths or DEFAULT_PATHS
    cid = row.get("case_id", "").strip()
    issues: list[str] = []

    if not cid:
        return CaseVerdict(
            case_id="(missing)",
            passed=False,
            evidence_ok=False,
            reasoning_ok=False,
            decision_ok=False,
            issues=["Missing case_id."],
        )

    bundle = get_evidence_bundle(cid, paths=p, include_sample=include_sample)
    req = bundle.request
    valid_ids = collect_valid_evidence_ids(bundle)
    eligible_scope_by_id = {s.scope_id: s for s in bundle.eligible_scopes if s.eligible == 1}
    peer_ad_ids = {pb.ad.ad_id for pb in bundle.peer_benchmarks}

    # Parse all 5 _json columns
    parsed_cols: dict[str, list[Any]] = {}
    json_cols = (
        "allocations_json",
        "decision_metrics_json",
        "creative_recommendations_json",
        "comparisons_json",
        "evidence_refs_json",
    )
    for jc in json_cols:
        try:
            val = json.loads(row.get(jc, ""))
            if not isinstance(val, list):
                issues.append(f"{jc} is not a JSON array.")
                val = []
            parsed_cols[jc] = val
        except Exception as exc:
            issues.append(f"{jc} invalid JSON: {exc}")
            parsed_cols[jc] = []

    # A. Evidence checks
    ev_issues: list[str] = []
    for ref in parsed_cols["evidence_refs_json"]:
        sid = ref.get("source_id") if isinstance(ref, dict) else None
        if not sid or sid not in valid_ids:
            ev_issues.append(f"Invalid or unknown evidence_refs source_id={sid!r}.")

    # B. Reasoning checks
    rs_issues: list[str] = []
    for dm in parsed_cols["decision_metrics_json"]:
        if not isinstance(dm, dict):
            rs_issues.append("Non-object item in decision_metrics_json.")
            continue
        sec = dm.get("secondary")
        if isinstance(sec, dict):
            if sec.get("status") == "pending" and sec.get("value") is not None:
                rs_issues.append("Pending secondary metric has non-null numeric value.")
            if sec.get("status") == "pending" and sec.get("meets_limit") is not None:
                rs_issues.append("Pending secondary metric has non-null meets_limit.")

    # C. Decision & constraint checks
    dec_issues: list[str] = []
    try:
        unalloc = float(row.get("unallocated_budget_usd", ""))
    except Exception:
        unalloc = -1.0
        dec_issues.append("Invalid unallocated_budget_usd.")

    if unalloc < -1e-6:
        dec_issues.append(f"Negative unallocated_budget_usd: {unalloc}")

    total_alloc = 0.0
    scope_totals: dict[str, float] = {}
    pair_totals: dict[tuple[str, str], float] = {}

    for alloc in parsed_cols["allocations_json"]:
        if not isinstance(alloc, dict):
            dec_issues.append("Non-object item in allocations_json.")
            continue
        aid = alloc.get("ad_variant_id")
        scope_obj = alloc.get("scope") or {}
        sid = scope_obj.get("scope_id") if isinstance(scope_obj, dict) else None
        amt = alloc.get("allocation_usd")

        if not isinstance(amt, (int, float)) or amt < 0:
            dec_issues.append(f"Invalid negative/non-numeric allocation_usd={amt!r}")
            continue
        if sid not in eligible_scope_by_id:
            dec_issues.append(f"Allocated to ineligible or unknown scope_id={sid!r}")
        if aid in peer_ad_ids or aid not in bundle.ads_by_id:
            dec_issues.append(f"Allocated to peer or unknown ad_variant_id={aid!r}")

        total_alloc += float(amt)
        if sid:
            scope_totals[sid] = scope_totals.get(sid, 0.0) + float(amt)
        if sid and aid:
            pair_totals[(sid, aid)] = pair_totals.get((sid, aid), 0.0) + float(amt)

    if total_alloc > req.budget_usd + 1e-2:
        dec_issues.append(f"Allocated ${total_alloc:.2f} exceeds budget ${req.budget_usd:.2f}")
    if unalloc >= 0 and abs((total_alloc + unalloc) - req.budget_usd) > 1e-2:
        dec_issues.append(
            f"Budget mismatch: allocated {total_alloc:.2f} + unallocated {unalloc:.2f} != {req.budget_usd:.2f}"
        )

    for sid, stot in scope_totals.items():
        if sid in eligible_scope_by_id:
            cap = eligible_scope_by_id[sid].max_spend_usd
            if cap is not None and stot > cap + 1e-2:
                dec_issues.append(f"Scope {sid} allocation ${stot:.2f} exceeds cap ${cap:.2f}")

    for al in bundle.ad_limits:
        ptot = pair_totals.get((al.scope_id, al.ad_id), 0.0)
        if ptot > 0 and al.active_limit is not None and al.active_limit.max_spend_usd is not None:
            if ptot > al.active_limit.max_spend_usd + 1e-2:
                dec_issues.append(
                    f"Pair ({al.scope_id}, {al.ad_id}) allocation ${ptot:.2f} exceeds ad_limit ${al.active_limit.max_spend_usd:.2f}"
                )

    all_issues = issues + ev_issues + rs_issues + dec_issues
    return CaseVerdict(
        case_id=cid,
        passed=len(all_issues) == 0,
        evidence_ok=len(issues) == 0 and len(ev_issues) == 0,
        reasoning_ok=len(issues) == 0 and len(rs_issues) == 0,
        decision_ok=len(issues) == 0 and len(dec_issues) == 0,
        issues=all_issues,
    )


def evaluate_csv(
    csv_path: Path,
    *,
    paths: Optional[DatasetPaths] = None,
    include_sample: bool = False,
) -> list[CaseVerdict]:
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    return [evaluate_output_row(r, paths=paths, include_sample=include_sample) for r in rows]
