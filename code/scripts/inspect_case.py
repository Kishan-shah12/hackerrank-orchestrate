"""CLI to inspect the assembled EvidenceBundle for a marketing request case_id.

Usage:
    PYTHONPATH=code python3 -m scripts.inspect_case --case-id case_01
    PYTHONPATH=code python3 -m scripts.inspect_case --case-id case_01 --json-out /tmp/case_01.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from campaign_pilot.evidence_service import get_evidence_bundle


def print_summary(case_id: str, json_out: str | None = None, json_stdout: bool = False) -> int:
    bundle = get_evidence_bundle(case_id)
    if json_out:
        out_path = Path(json_out)
        out_path.write_text(json.dumps(bundle.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")

    if json_stdout:
        sys.stdout.write(json.dumps(bundle.to_dict(), indent=2, ensure_ascii=False) + "\n")
        return 0

    req = bundle.request
    brief = bundle.brief

    outcome_statuses = Counter()
    total_outcome_groups = 0
    for ev_list in bundle.outcomes_by_delivery.values():
        for ev in ev_list:
            total_outcome_groups += 1
            outcome_statuses[ev.authoritative_report.status] += 1

    sec_statuses = Counter()
    total_sec_groups = 0
    for sev_list in bundle.secondaries_by_delivery.values():
        for sev in sev_list:
            total_sec_groups += 1
            sec_statuses[sev.authoritative_report.status] += 1
    missing_sec_deliveries = sum(
        1 for d in bundle.candidate_deliveries if d.delivery_id not in bundle.secondaries_by_delivery
    )

    conflicts = [al for al in bundle.ad_limits if al.has_conflict]
    active_limits = [al for al in bundle.ad_limits if al.active_limit is not None]

    total_assets = sum(len(ad.creative_assets) for ad in bundle.ads_by_id.values())
    missing_assets = sum(
        1 for ad in bundle.ads_by_id.values() for a in ad.creative_assets if not a.exists
    )
    total_video_segments = sum(len(v) for v in bundle.video_segments_by_delivery.values())

    print(f"Case & Client:       {req.case_id} ({req.source_table}) | {req.campaign_id} — {brief.title}")
    print(f"Primary Objective:   {req.objective} (event: {req.success_event})")
    print(f"Secondary Constraint:{req.secondary_metric} {req.secondary_operator} {req.secondary_limit_pct}%")
    print(f"Budget & as_of:      ${req.budget_usd:.2f} | as_of={req.as_of} | deadline={req.decision_deadline}")
    print(f"Eligible Scopes:     {len(bundle.eligible_scopes)} (excluded: {len(bundle.excluded_scopes)})")
    print(f"Candidate Deliveries:{len(bundle.candidate_deliveries)} (excluded post-as_of: {bundle.excluded_future_deliveries_count})")
    print(f"Ads:                 {len(bundle.ads_by_id)}")
    print(f"Outcome Reports:     {total_outcome_groups} groups | statuses={dict(outcome_statuses)}")
    print(f"Secondary Reports:   {total_sec_groups} groups | statuses={dict(sec_statuses)} | deliveries without secondary={missing_sec_deliveries}")
    print(f"Ad Limits:           {len(active_limits)} active ({len(bundle.ad_limits)} total pairs) | conflicts={len(conflicts)}")
    print(f"Completed A/B Tests: {len(bundle.comparisons)} ({[c.comparison_id for c in bundle.comparisons]})")
    print(f"Video Evidence:      {len(bundle.video_segments_by_delivery)} deliveries, {total_video_segments} segments")
    print(f"Creative Assets:     {total_assets} assets | missing={missing_assets}")
    print(f"Peer Benchmarks:     {len(bundle.peer_benchmarks)} peer ads ({sum(len(p.deliveries) for p in bundle.peer_benchmarks)} deliveries)")
    print(f"Source References:   {len(bundle.source_references)} records")
    if bundle.warnings:
        print(f"Warnings ({len(bundle.warnings)}):")
        for w in bundle.warnings:
            print(f"  - [{w.code}] {w.message}")
    if json_out:
        print(f"Exported JSON:       {json_out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect EvidenceBundle for a marketing request case_id.")
    parser.add_argument("--case-id", required=True, help="Case ID (e.g. case_01 or case_36)")
    parser.add_argument("--json-out", help="Optional path to write full EvidenceBundle JSON")
    parser.add_argument("--json", action="store_true", help="Print full EvidenceBundle JSON to stdout")
    args = parser.parse_args(argv)
    return print_summary(args.case_id, json_out=args.json_out, json_stdout=args.json)


if __name__ == "__main__":
    raise SystemExit(main())
