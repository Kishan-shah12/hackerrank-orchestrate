"""Entry point to evaluate output.csv and generate evaluation.md and usage_report.md.

Usage:
    python3 code/evaluation/main.py
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

_CODE_DIR = Path(__file__).resolve().parent.parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from campaign_pilot.config import DEFAULT_PATHS  # noqa: E402
from evaluation.evaluate_all import CaseVerdict, evaluate_csv  # noqa: E402


def write_evaluation_report(verdicts: list[CaseVerdict], out_path: Path) -> None:
    passed = sum(1 for v in verdicts if v.passed)
    failed = len(verdicts) - passed
    ev_fail = sum(1 for v in verdicts if not v.evidence_ok)
    rs_fail = sum(1 for v in verdicts if not v.reasoning_ok)
    dec_fail = sum(1 for v in verdicts if not v.decision_ok)

    lines = [
        "# CampaignPilot AI — Evaluation Report",
        "",
        f"- **Total Scored Cases Evaluated**: {len(verdicts)}",
        f"- **Passed**: {passed}",
        f"- **Failed**: {failed}",
        f"- **Evidence Failures**: {ev_fail}",
        f"- **Reasoning Failures**: {rs_fail}",
        f"- **Decision / Constraint Failures**: {dec_fail}",
        "",
        "## Per-Case Verdicts",
        "",
        "| case_id | Verdict | Evidence | Reasoning | Decision | Issues |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for v in verdicts:
        status = "PASS" if v.passed else "FAIL"
        iss = "; ".join(v.issues) if v.issues else "None"
        lines.append(
            f"| `{v.case_id}` | {status} | {v.evidence_ok} | {v.reasoning_ok} | {v.decision_ok} | {iss} |"
        )
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_usage_report(usage_log_path: Path, out_path: Path, total_requests: int) -> None:
    records = []
    if usage_log_path.exists():
        for line in usage_log_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                records.append(json.loads(line))

    if not records:
        raise FileNotFoundError(f"No usage records found at {usage_log_path}; cannot generate usage_report.md.")

    by_model: Counter[str] = Counter()
    by_type: Counter[str] = Counter()
    in_tok = 0
    out_tok = 0
    tot_tok = 0
    unavail = 0
    cached = 0
    uncached = 0
    errors = 0
    retries = 0
    media_calls = 0

    for r in records:
        by_model[r.get("model_id", "unknown")] += 1
        by_type[r.get("call_type", "unknown")] += 1
        if r.get("input_tokens") is not None:
            in_tok += int(r["input_tokens"])
        if r.get("output_tokens") is not None:
            out_tok += int(r["output_tokens"])
        if r.get("total_tokens") is not None:
            tot_tok += int(r["total_tokens"])
        if r.get("token_status") == "unavailable":
            unavail += 1
        if r.get("cached"):
            cached += 1
        else:
            uncached += 1
        if not r.get("success", True):
            errors += 1
        retries += int(r.get("retry_count", 0) or 0)
        media_calls += int(r.get("media_calls", 0) or 0)

    avg_tok = round(tot_tok / total_requests, 2) if total_requests > 0 else 0.0

    lines = [
        "# CampaignPilot AI — Token Usage & Cost Report",
        "",
        "Generated strictly from actual recorded API calls in `code/evaluation/usage_log.jsonl`.",
        "",
        f"- **Scored Requests in Run**: {total_requests}",
        f"- **Total Recorded Calls**: {len(records)} (uncached={uncached}, cached={cached})",
        f"- **Failed Calls**: {errors} | **Total Retries**: {retries}",
        f"- **Media Asset Calls**: {media_calls}",
        f"- **Calls by Model**: {dict(by_model)}",
        f"- **Calls by Task Type**: {dict(by_type)}",
        f"- **Input Tokens**: {in_tok}",
        f"- **Output Tokens**: {out_tok}",
        f"- **Total Tokens**: {tot_tok}",
        f"- **Average Tokens per Request**: {avg_tok}",
        f"- **Calls with Unavailable Token Metadata**: {unavail}",
        "- **Estimated Cost**: See model provider pricing for the recorded model(s) above; unavailable where token metadata was not returned.",
    ]
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    output_csv = DEFAULT_PATHS.repo_root / "output.csv"
    if not output_csv.exists():
        print(f"ERROR: {output_csv} does not exist. Run `python3 code/main.py` first.", file=sys.stderr)
        return 2

    verdicts = evaluate_csv(output_csv, paths=DEFAULT_PATHS, include_sample=False)
    eval_md = DEFAULT_PATHS.code_dir / "evaluation" / "evaluation.md"
    write_evaluation_report(verdicts, eval_md)

    usage_log = DEFAULT_PATHS.code_dir / "evaluation" / "usage_log.jsonl"
    usage_md = DEFAULT_PATHS.code_dir / "evaluation" / "usage_report.md"
    write_usage_report(usage_log, usage_md, total_requests=len(verdicts))

    failed = sum(1 for v in verdicts if not v.passed)
    print(f"Evaluated {len(verdicts)} cases: passed={len(verdicts) - failed}, failed={failed}")
    return 1 if failed > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
