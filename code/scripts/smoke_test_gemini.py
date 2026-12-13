"""Optional live Gemini Developer API smoke test (never exposes secrets).

Usage:
    PYTHONPATH=code python3 -m scripts.smoke_test_gemini
"""

from __future__ import annotations

import sys

from pydantic import BaseModel

from campaign_pilot.ai.gemini_client import GeminiClient, GeminiConfigError
from campaign_pilot.ai.usage_tracker import UsageTracker


class _SmokeResponse(BaseModel):
    status: str
    message: str


def main() -> int:
    tracker = UsageTracker()
    try:
        client = GeminiClient()
    except GeminiConfigError as exc:
        print(f"SKIPPED: {exc}")
        return 0

    try:
        res = client.generate_structured(
            contents=["Return status='ok' and a short message confirming structured JSON output works."],
            system_instruction="Respond with valid JSON matching the schema.",
            response_schema=_SmokeResponse,
        )
        tracker.record(
            case_id="smoke_test",
            model_id=res.model_id,
            call_type="smoke_test",
            input_tokens=res.usage.input_tokens,
            output_tokens=res.usage.output_tokens,
            total_tokens=res.usage.total_tokens,
            cached=False,
            latency_ms=res.latency_ms,
            success=True,
            retry_count=res.retry_count,
        )
        print(f"PASS: model={res.model_id} status={res.parsed.status} usage={tracker.summary()}")
        return 0
    except Exception as exc:
        tracker.record(
            case_id="smoke_test",
            model_id=client.model,
            call_type="smoke_test",
            cached=False,
            success=False,
            error=str(exc),
        )
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
