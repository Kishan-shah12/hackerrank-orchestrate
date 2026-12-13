# CampaignPilot AI — Solution README

Evidence-grounded, multimodal marketing budget allocation agent and independent evaluator for **HackerRank Orchestrate — December 2026**.

## 1. Setup

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r code/requirements.txt
```

Configure your Gemini Developer API key (never commit `.env`):

```bash
cp code/.env.example code/.env
# Edit code/.env and set GEMINI_API_KEY=<your-key>
# Optional: GEMINI_MODEL=gemini-3.8-flash
```

Verify connectivity:

```bash
PYTHONPATH=code python3 -m scripts.smoke_test_gemini
```

## 2. Reproduce `output.csv` and Evaluation Reports

Run the full 500-case AI pipeline (checkpointed and resumable):

```bash
python3 code/main.py
```

This generates:
- `output.csv` at the repository root (only when all 500 scored requests succeed)
- `code/evaluation/scored_traces.jsonl`
- `code/evaluation/usage_log.jsonl`

Run the independent evaluator and generate `code/evaluation/evaluation.md` and `code/evaluation/usage_report.md`:

```bash
python3 code/evaluation/main.py
```

## 3. Architecture & Methodology

- **Phase 2 (`campaign_pilot/`)**: Read-only SQLite/CSV retrieval enforcing `as_of` temporal cutoffs (`delivery_date <= as_of`, `reported_on <= as_of`, `effective_on <= as_of`), report version resolution without summing, and strict isolation of `ad_source = 'peer'` benchmarks.
- **Phase 3 (`campaign_pilot/ai/`)**: Multimodal creative inspection (images/carousels via `Part.from_bytes`, videos via Gemini Files API with SHA-256 upload reuse), deterministic A/B experiment analysis (`experiment_analyzer.py`), and structured `CampaignAnalysis` reasoning (`campaign_reasoner.py`) with strict source-ID validation against `EvidenceBundle`.
- **Phase 4 (`campaign_pilot/allocation/`)**: Deterministic financial metrics (`cost_per_outcome`, `net_value`, `max_confirmed_outcomes`), hard constraint enforcement, 95% Wilson score confidence intervals, constrained greedy marginal-efficiency allocation, and fail-closed validation.
- **Evaluator (`evaluation/evaluate_all.py`)**: Independently checks Evidence, Reasoning, and Decision invariants for every row in `output.csv` against `EvidenceBundle`.

## 4. Reproducibility & Nondeterminism

- All financial calculations, constraints, and rankings are deterministic in Python.
- Gemini reasoning (`temperature=0.1`) and creative analysis can vary slightly across uncached runs; persistent SHA-256 caching in `code/.cache/` ensures identical inputs reuse cached outputs.
- Run the unit & integration test suite anytime:
  ```bash
  PYTHONPATH=code python3 -m pytest code/tests/ -v
  ```
