"""Tests for Phase 5 orchestrator and independent evaluator."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from campaign_pilot.ai.gemini_client import GeminiConfigError
from campaign_pilot.ai.providers.base import ProviderConfigError
from campaign_pilot.allocation.decision_engine import decide_case
from campaign_pilot.config import DEFAULT_PATHS
from campaign_pilot.orchestrator import OUTPUT_COLUMNS, load_checkpoints, run_full_pipeline
from evaluation.evaluate_all import evaluate_csv, evaluate_output_row


def test_independent_evaluator_on_diagnostic_decisions() -> None:
    for cid in ("case_01", "case_02", "case_12", "case_36", "case_37", "case_54"):
        _, _, row = decide_case(cid, use_ai=False)
        verdict = evaluate_output_row(row, include_sample=True)
        assert verdict.passed, f"{cid} failed: {verdict.issues}"


def test_independent_evaluator_checks_all_37_sample_output_rows() -> None:
    verdicts = evaluate_csv(DEFAULT_PATHS.sample_output_csv, include_sample=True)
    assert len(verdicts) == 37
    # Ensure structural, budget, and constraint invariants hold across sample_output.csv
    for v in verdicts:
        assert v.decision_ok, f"Decision check failed for {v.case_id}: {v.issues}"


def test_orchestrator_fails_closed_without_api_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_MODE", "gemini")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises((GeminiConfigError, ProviderConfigError)):
        run_full_pipeline(
            checkpoint_path=tmp_path / "ckpt.jsonl",
            trace_path=tmp_path / "traces.jsonl",
            usage_log_path=tmp_path / "usage.jsonl",
            output_csv_path=tmp_path / "output.csv",
            max_cases=1,
        )
    assert not (tmp_path / "output.csv").exists()


def test_orchestrator_checkpoint_resume_and_csv_generation(tmp_path: Path) -> None:
    ckpt = tmp_path / "ckpt.jsonl"
    traces = tmp_path / "traces.jsonl"
    usage = tmp_path / "usage.jsonl"
    out_csv = tmp_path / "output.csv"

    calls = []

    def fake_decide_case(case_id: str, **kwargs):
        calls.append(case_id)
        return decide_case(case_id, use_ai=False, paths=kwargs.get("paths"))

    with patch("campaign_pilot.orchestrator.decide_case", side_effect=fake_decide_case):
        res1 = run_full_pipeline(
            checkpoint_path=ckpt,
            trace_path=traces,
            usage_log_path=usage,
            output_csv_path=out_csv,
            max_cases=3,
        )
        assert res1["completed_count"] == 3
        assert res1["wrote_output_csv"] is True
        assert len(calls) == 3

        # Re-run: all 3 should resume from checkpoint with 0 new decide_case calls
        res2 = run_full_pipeline(
            checkpoint_path=ckpt,
            trace_path=traces,
            usage_log_path=usage,
            output_csv_path=out_csv,
            max_cases=3,
        )
        assert res2["completed_count"] == 3
        assert len(calls) == 3

    with out_csv.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        assert list(reader.fieldnames or []) == OUTPUT_COLUMNS
        rows = list(reader)
        assert len(rows) == 3
