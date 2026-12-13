"""CLI to run Phase 3 AI analysis on a single case_id using local, gemini, or hybrid mode.

Usage:
    PYTHONPATH=code python3 -m scripts.analyze_case --case-id case_01 --mode local
    PYTHONPATH=code python3 -m scripts.analyze_case --case-id case_01 --mode gemini
    PYTHONPATH=code python3 -m scripts.analyze_case --case-id case_01 --mode hybrid
"""

from __future__ import annotations

import argparse
import json
import sys

from campaign_pilot.ai.cache import PersistentCache
from campaign_pilot.ai.campaign_reasoner import CampaignReasoner
from campaign_pilot.ai.creative_analyzer import CreativeAnalyzer
from campaign_pilot.ai.providers.base import ProviderError
from campaign_pilot.ai.providers.provider_manager import ProviderManager
from campaign_pilot.ai.providers.routing import RoutingConfig
from campaign_pilot.ai.usage_tracker import UsageTracker
from campaign_pilot.config import DEFAULT_PATHS
from campaign_pilot.evidence_service import get_evidence_bundle


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Analyze a CampaignPilot AI case_id.")
    parser.add_argument("--case-id", required=True, help="Case ID to analyze")
    parser.add_argument(
        "--mode",
        choices=("local", "gemini", "hybrid"),
        default=None,
        help="Operating mode override (defaults to AI_MODE env var or 'local')",
    )
    parser.add_argument("--no-media", action="store_true", help="Skip multimodal creative analysis")
    parser.add_argument("--no-cache", action="store_true", help="Bypass persistent cache")
    parser.add_argument("--json", action="store_true", help="Emit compact JSON output")
    args = parser.parse_args(argv)

    bundle = get_evidence_bundle(args.case_id)
    cache = PersistentCache(DEFAULT_PATHS.code_dir / ".cache")
    tracker = UsageTracker()

    try:
        routing = RoutingConfig.from_env(mode_override=args.mode)
        pm = ProviderManager(routing=routing)
        creative_analyzer = CreativeAnalyzer(provider_manager=pm, cache=cache, tracker=tracker)
        reasoner = CampaignReasoner(
            provider_manager=pm,
            cache=cache,
            tracker=tracker,
            creative_analyzer=creative_analyzer,
        )
        analysis, creative_analyses, _ = reasoner.analyze(
            bundle,
            analyze_media=not args.no_media,
            use_cache=not args.no_cache,
        )
    except ProviderError as exc:
        print(f"Provider error: {exc}", file=sys.stderr)
        return 2

    output = {
        "mode": routing.mode.value,
        "task_routing": {k.value: v for k, v in routing.task_providers.items()},
        "analysis": analysis.model_dump(mode="json"),
        "creative_analyses": {k: v.model_dump(mode="json") for k, v in creative_analyses.items()},
        "evidence_references": [
            {"source_table": r.source_table, "primary_key": r.primary_key, "role": r.role}
            for r in bundle.source_references
        ],
        "token_usage": tracker.summary(),
        "warnings": [{"code": w.code, "message": w.message} for w in bundle.warnings],
    }

    indent = None if args.json else 2
    sys.stdout.write(json.dumps(output, indent=indent, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
