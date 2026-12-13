"""Token usage, latency, caching, and error tracking without fabricating counts or logging secrets."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


_SECRET_RE = re.compile(r"(AIza[0-9A-Za-z_-]{20,}|api_key=[^\s&]+)", re.IGNORECASE)


def _redact(text: str | None) -> str | None:
    if text is None:
        return None
    return _SECRET_RE.sub("[REDACTED]", text)


@dataclass(frozen=True)
class UsageRecord:
    timestamp_utc: str
    case_id: str
    model_id: str
    call_type: str  # "creative_analysis", "campaign_reasoning", "file_upload", "smoke_test"
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    token_status: str  # "available" | "unavailable" | "cached"
    media_calls: int
    cached: bool
    latency_ms: float
    success: bool
    error: str | None
    retry_count: int


class UsageTracker:
    """In-memory and optional JSONL usage tracker."""

    def __init__(self, log_path: Path | None = None) -> None:
        self.log_path = log_path
        self.records: list[UsageRecord] = []

    def record(
        self,
        *,
        case_id: str,
        model_id: str,
        call_type: str,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        total_tokens: int | None = None,
        media_calls: int = 0,
        cached: bool = False,
        latency_ms: float = 0.0,
        success: bool = True,
        error: str | None = None,
        retry_count: int = 0,
    ) -> UsageRecord:
        if cached:
            token_status = "cached"
        elif input_tokens is not None or output_tokens is not None or total_tokens is not None:
            token_status = "available"
        else:
            token_status = "unavailable"

        rec = UsageRecord(
            timestamp_utc=datetime.now(timezone.utc).isoformat(),
            case_id=case_id,
            model_id=model_id,
            call_type=call_type,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            token_status=token_status,
            media_calls=media_calls,
            cached=cached,
            latency_ms=round(latency_ms, 2),
            success=success,
            error=_redact(error),
            retry_count=retry_count,
        )
        self.records.append(rec)
        if self.log_path is not None:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(asdict(rec), ensure_ascii=False) + "\n")
        return rec

    def summary(self) -> dict[str, Any]:
        total_in = sum(r.input_tokens or 0 for r in self.records)
        total_out = sum(r.output_tokens or 0 for r in self.records)
        total_all = sum(r.total_tokens or 0 for r in self.records)
        return {
            "calls": len(self.records),
            "cached_calls": sum(1 for r in self.records if r.cached),
            "live_calls": sum(1 for r in self.records if not r.cached),
            "errors": sum(1 for r in self.records if not r.success),
            "input_tokens": total_in,
            "output_tokens": total_out,
            "total_tokens": total_all,
            "unavailable_token_calls": sum(1 for r in self.records if r.token_status == "unavailable"),
            "records": [asdict(r) for r in self.records],
        }
