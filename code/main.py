"""Entry point for CampaignPilot AI full 500-case execution.

Usage:
    python3 code/main.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_CODE_DIR = Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from campaign_pilot.ai.gemini_client import GeminiConfigError  # noqa: E402
from campaign_pilot.orchestrator import run_full_pipeline  # noqa: E402


def main() -> int:
    try:
        summary = run_full_pipeline()
    except GeminiConfigError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if summary.get("failed_count", 0) > 0 or not summary.get("wrote_output_csv", False):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
