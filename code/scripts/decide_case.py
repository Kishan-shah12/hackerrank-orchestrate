"""CLI to run the full Phase 4 financial allocation pipeline on a single case_id.

Usage:
    PYTHONPATH=code python3 -m scripts.decide_case --case-id case_01
    PYTHONPATH=code python3 -m scripts.decide_case --case-id case_01 --no-ai
"""

from __future__ import annotations

import argparse
import json
import sys

from campaign_pilot.ai.gemini_client import GeminiConfigError
from campaign_pilot.allocation.decision_engine import decide_case


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run CampaignPilot AI Phase 4 decision engine for a case_id.")
    parser.add_argument("--case-id", required=True, help="Case ID to decide")
    parser.add_argument(
        "--no-ai",
        action="store_true",
        help="Diagnostic mode: skip Gemini reasoning and run deterministic Python allocation only.",
    )
    parser.add_argument("--no-media", action="store_true", help="Skip multimodal media analysis")
    parser.add_argument("--no-cache", action="store_true", help="Bypass persistent AI cache")
    parser.add_argument("--model", default=None, help="Override GEMINI_MODEL")
    parser.add_argument("--output-row", action="store_true", help="Print output_json.md-formatted CSV row JSON")
    args = parser.parse_args(argv)

    try:
        decision, bundle, serialized = decide_case(
            args.case_id,
            use_ai=not args.no_ai,
            analyze_media=not args.no_media,
            use_cache=not args.no_cache,
            model=args.model,
        )
    except GeminiConfigError as exc:
        print(
            f"Configuration error: {exc}\n"
            "Pass --no-ai for deterministic diagnostic mode, or set GEMINI_API_KEY for full AI mode.",
            file=sys.stderr,
        )
        return 2

    if args.output_row:
        sys.stdout.write(json.dumps(serialized, indent=2, ensure_ascii=False) + "\n")
        return 0

    payload = {
        "case_id": decision.case_id,
        "objective": decision.objective,
        "ai_mode": decision.ai_mode,
        "budget_usd": bundle.request.budget_usd,
        "allocations": [
            {
                "ad_variant_id": a.ad_variant_id,
                "scope_id": a.scope_id,
                "allocation_usd": a.allocation_usd,
                "estimated_outcomes": a.estimated_outcomes,
                "estimated_net_value_usd": a.estimated_net_value_usd,
                "rationale": a.rationale,
            }
            for a in decision.allocations
        ],
        "unallocated_budget_usd": decision.unallocated_budget_usd,
        "candidates": [
            {
                "ad_id": c.metrics.ad_id,
                "scope_id": c.metrics.scope_id,
                "eligible_for_allocation": c.eligible_for_allocation,
                "max_allocatable_usd": c.max_allocatable_usd,
                "primary_value": c.objective.primary_metric_value,
                "primary_status": c.metrics.outcome_status,
                "secondary_rate_pct": c.metrics.secondary_rate_pct,
                "secondary_status": c.metrics.secondary_status,
                "meets_secondary_limit": c.metrics.meets_secondary_limit,
                "risk_level": c.risk.risk_level,
                "wilson_ci_pct": [c.risk.wilson_lower_pct, c.risk.wilson_upper_pct],
                "exclusion_reasons": c.exclusion_reasons,
            }
            for c in decision.scored_candidates
        ],
        "optimization_notes": decision.optimization_notes,
        "rationale": decision.rationale,
        "serialized_output_row": serialized,
    }
    sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
