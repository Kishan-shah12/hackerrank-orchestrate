# CampaignPilot AI — Solution README

Evidence-grounded, multimodal marketing budget allocation agent and independent evaluator for **HackerRank Orchestrate — December 2026** (*Are the Campaigns Working?*).

- **Author**: Kishan Sah (`Kishan-shah12`)
- **Repository**: https://github.com/Kishan-shah12/hackerrank-orchestrate

![CampaignPilot AI Demo](./assets/hackerrank-orchestrate-december26.gif)

---

## 1. Setup

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r code/requirements.txt
cp code/.env.example code/.env
```

### Provider Modes (`AI_MODE`)
1. **`local` (default, no API key required)**:
   - Uses local Ollama (`http://localhost:11434`, `OLLAMA_TEXT_MODEL=qwen2.5:3b`, `OLLAMA_VISION_MODEL=qwen2.5vl:3b`).
   - For macOS environments without `qwen2.5vl:3b` / `ffmpeg`, set `ALLOW_LOCAL_VISION_FALLBACK=true` to use native Apple `Vision` (`VNRecognizeTextRequest` + `VNClassifyImageRequest`) and `AVFoundation` (`AVAssetImageGenerator`) paired with `qwen2.5:3b`.
2. **`gemini` (cloud)**:
   - Set `AI_MODE=gemini`, `GEMINI_API_KEY=<your-key>`, and optional `GEMINI_MODEL=gemini-3.8-flash` in `code/.env`.
3. **`hybrid`**:
   - Routes `campaign_reasoning` and `experiment_interpretation` to Gemini and `creative_image` / `creative_video` to Ollama (or `macos_vision`). Requires `ALLOW_CLOUD_DATA=true` when any task routes to Gemini.

Check provider readiness without exposing secrets:

```bash
PYTHONPATH=code python3 -m scripts.check_ai_providers
```

---

## 2. Reproduce `output.csv` and Evaluation Reports

Run the checkpointed, resumable 500-case pipeline:

```bash
AI_MODE=local ALLOW_LOCAL_VISION_FALLBACK=true python3 code/main.py
```

This writes:
- `output.csv` at the repository root (written only when all 500 scored requests succeed)
- `code/.cache/full_run_checkpoints.jsonl` (per-case durable checkpoints)
- `code/evaluation/scored_traces.jsonl` (scored execution traces)
- `code/evaluation/usage_log.jsonl` (per-call token/eval counts, provider, and latency)

Run the independent evaluator and generate `code/evaluation/evaluation.md` and `code/evaluation/usage_report.md`:

```bash
python3 code/evaluation/main.py
```

### Single-Case Diagnostic CLIs
```bash
PYTHONPATH=code python3 -m scripts.inspect_case --case-id case_01
PYTHONPATH=code python3 -m scripts.analyze_case --case-id case_01 --mode local
PYTHONPATH=code python3 -m scripts.decide_case --case-id case_01 --no-ai
```

---

## 3. Solution Architecture

- **Phase 1 — Data Audit (`audit_data.py`, `dataset_audit.md`)**: Read-only inventory of 4 CSVs, 8 SQLite databases, 30 campaign briefs, and 88 creative media assets.
- **Phase 2 — Evidence Retrieval (`campaign_pilot/`)**: Read-only `?mode=ro` SQLite/CSV access enforcing `as_of` cutoffs (`delivery_date <= as_of`, `reported_on <= as_of`, `effective_on <= as_of`), report version resolution without summing or merging `funnel`/`outcome` stages, `ad_limits` precedence/conflict detection, carousel `\n`-split media resolution, and strict isolation of `ad_source = 'peer'` benchmarks.
- **Phase 3 — Dual-Provider AI Intelligence (`campaign_pilot/ai/`)**:
  - `providers/`: Unified `AIProvider` interface for `ollama`, `gemini`, `macos_vision`, and `hybrid` routing with explicit `ALLOW_CLOUD_DATA` privacy gate and zero silent fallback.
  - `experiment_analyzer.py`: Deterministically computes per-arm spend, outcomes, CPA, secondary rates, and causal-isolation checks from `ab_tests.sqlite`. Completed A/B tests are credited for a creative element only when audience, placement, and spend are comparable and a single variable is isolated; otherwise `causal_attribution_supported = false` and a controlled follow-up test is proposed.
  - `campaign_reasoner.py` & `schemas.py`: Enforces `CampaignAnalysis` Pydantic validation, safe `evidence_refs` normalization, single-retry correction, and strict rejection of any fabricated source IDs.
- **Phase 4 — Financial Allocation (`campaign_pilot/allocation/`)**: Deterministic evaluators for `cost_per_outcome`, `net_value` (`O * (V - C_inc) - S`), and `max_confirmed_outcomes`; hard constraint checks; 95% Wilson score confidence intervals; constrained greedy marginal-efficiency allocation leaving unsupported/capped budget unallocated; and fail-closed `validate_decision()`.
- **Phase 5 — Independent Evaluator (`evaluation/evaluate_all.py`)**: Independently verifies Evidence (valid `source_id`s), Reasoning (`pending` metrics remain `null`), and Decision (budget reconciliation, scope/ad limits, no peer or ineligible spend) for every row in `output.csv`.

---

## 4. Reproducibility, Costs & Nondeterminism

- All retrieval, financial formulas, constraints, and allocation rankings are 100% deterministic in Python.
- LLM outputs (`temperature=0.1`) may vary slightly across uncached runs; persistent SHA-256 caching in `code/.cache/` (keyed by `provider`, `model_id`, `prompt_version`, `schema_version`, and content hash) ensures identical inputs reuse cached outputs.
- Local Ollama inference (`qwen2.5:3b`) incurs **$0** API cost and logs `prompt_eval_count` / `eval_count`; Gemini usage metadata is recorded separately when cloud mode is used.
- Run the full test suite (**48 tests**):
  ```bash
  PYTHONPATH=code python3 -m pytest code/tests/ -v
  ```
