"""Checkpointed full-dataset orchestration controller for CampaignPilot AI (Phase 5)."""

from __future__ import annotations

import csv
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Optional

from campaign_pilot.ai.gemini_client import GeminiConfigError
from campaign_pilot.ai.providers.base import PrivacyBlockedError, ProviderConfigError
from campaign_pilot.ai.usage_tracker import UsageTracker
from campaign_pilot.allocation.decision_engine import decide_case
from campaign_pilot.config import DEFAULT_PATHS, DatasetPaths
from campaign_pilot.repository import EvidenceRepository

OUTPUT_COLUMNS = [
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
]


def load_checkpoints(checkpoint_path: Path) -> dict[str, dict[str, Any]]:
    """Load previously completed successful case rows keyed by case_id."""
    completed: dict[str, dict[str, Any]] = {}
    if not checkpoint_path.exists():
        return completed
    with checkpoint_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            if rec.get("status") == "success" and isinstance(rec.get("row"), dict):
                cid = rec["row"]["case_id"]
                completed[cid] = rec["row"]
    return completed


def run_full_pipeline(
    *,
    paths: Optional[DatasetPaths] = None,
    checkpoint_path: Optional[Path] = None,
    trace_path: Optional[Path] = None,
    usage_log_path: Optional[Path] = None,
    output_csv_path: Optional[Path] = None,
    model: Optional[str] = None,
    max_cases: Optional[int] = None,
) -> dict[str, Any]:
    """
    Execute the full AI decision pipeline across all scored requests in `marketing_requests.csv`.

    - Never falls back to `--no-ai`. Fails immediately on missing `GEMINI_API_KEY`.
    - Supports safe resume from `checkpoint_path`.
    - Writes `output.csv` at repository root only when all 500 scored cases succeed.
    """
    p = paths or DEFAULT_PATHS
    ckpt = checkpoint_path or (p.code_dir / ".cache" / "full_run_checkpoints.jsonl")
    traces = trace_path or (p.code_dir / "evaluation" / "scored_traces.jsonl")
    usage_log = usage_log_path or (p.code_dir / "evaluation" / "usage_log.jsonl")
    out_csv = output_csv_path or (p.repo_root / "output.csv")

    ckpt.parent.mkdir(parents=True, exist_ok=True)
    traces.parent.mkdir(parents=True, exist_ok=True)

    repo = EvidenceRepository(p)
    scored_requests = repo.get_scored_requests()
    if max_cases is not None:
        scored_requests = scored_requests[:max_cases]

    completed = load_checkpoints(ckpt)
    tracker = UsageTracker(log_path=usage_log)
    failures: list[dict[str, str]] = []

    for req in scored_requests:
        if req.case_id in completed:
            continue
        try:
            decision, bundle, row = decide_case(
                req.case_id,
                use_ai=True,
                analyze_media=True,
                use_cache=True,
                model=model,
                paths=p,
                tracker=tracker,
            )
            completed[req.case_id] = row
            with ckpt.open("a", encoding="utf-8") as cfh:
                cfh.write(json.dumps({"case_id": req.case_id, "status": "success", "row": row}, ensure_ascii=False) + "\n")
            with traces.open("a", encoding="utf-8") as tfh:
                tfh.write(
                    json.dumps(
                        {
                            "case_id": req.case_id,
                            "campaign_id": req.campaign_id,
                            "as_of": req.as_of,
                            "objective": req.objective,
                            "ai_mode": decision.ai_mode,
                            "eligible_scopes": len(bundle.eligible_scopes),
                            "candidate_deliveries": len(bundle.candidate_deliveries),
                            "allocations": [asdict(a) for a in decision.allocations],
                            "unallocated_budget_usd": decision.unallocated_budget_usd,
                            "source_references_count": len(bundle.source_references),
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        except (GeminiConfigError, ProviderConfigError, PrivacyBlockedError):
            raise
        except Exception as exc:
            err_rec = {"case_id": req.case_id, "status": "error", "error": str(exc)}
            failures.append(err_rec)
            with ckpt.open("a", encoding="utf-8") as cfh:
                cfh.write(json.dumps(err_rec, ensure_ascii=False) + "\n")

    ordered_rows = [completed[r.case_id] for r in scored_requests if r.case_id in completed]
    wrote_csv = False
    if len(ordered_rows) == len(scored_requests) and not failures:
        with out_csv.open("w", encoding="utf-8", newline="") as ofh:
            writer = csv.DictWriter(ofh, fieldnames=OUTPUT_COLUMNS, lineterminator="\n")
            writer.writeheader()
            for row in ordered_rows:
                writer.writerow(row)
        wrote_csv = True

    return {
        "total_requests": len(scored_requests),
        "completed_count": len(ordered_rows),
        "failed_count": len(failures),
        "failures": failures,
        "wrote_output_csv": wrote_csv,
        "output_csv_path": str(out_csv),
        "usage_summary": tracker.summary(),
    }
