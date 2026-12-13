# CampaignPilot AI — Dual-Provider Validation Report

## 1. Operating Modes & Routing Verified

- **`local` (default)**: Routes all tasks (`campaign_reasoning`, `creative_image`, `creative_video`, `experiment_interpretation`) to local Ollama (`http://localhost:11434`). Works with zero `GEMINI_API_KEY`.
- **`gemini`**: Routes all tasks to Google Gemini via `google-genai==1.14.0` (requires `GEMINI_API_KEY`).
- **`hybrid`**: Default routing sends `campaign_reasoning` & `experiment_interpretation` to `gemini` and `creative_image` & `creative_video` to `ollama`, with per-task overrides (`CAMPAIGN_REASONER_PROVIDER`, `CREATIVE_ANALYZER_PROVIDER`, `EXPERIMENT_ANALYZER_PROVIDER`). Requires `ALLOW_CLOUD_DATA=true` before any task routes to `gemini`.

---

## 2. Live Provider Health Check (`scripts.check_ai_providers`)

```bash
PYTHONPATH=code python3 -m scripts.check_ai_providers
```
- **Ollama (`http://localhost:11434`)**:
  - Reachable: **Yes**
  - `qwen2.5:3b` (text): **Installed** (`1.9 GB`)
  - `qwen2.5vl:3b` (vision): **Not installed** (`ollama pull qwen2.5vl:3b` required for local image/video-frame vision)
  - `ffmpeg`: **Not installed** (`brew install ffmpeg` required for local video frame extraction)
- **Gemini (`google-genai==1.14.0`)**:
  - Available: **No** (`GEMINI_API_KEY` not set)

---

## 3. Unit Test Results (`pytest`)

```bash
PYTHONPATH=code python3 -m pytest code/tests/ -v
```
- **Result**: **47 passed in 1.16s**
  - `test_evidence_retrieval.py`: 14 passed
  - `test_ai_layer.py`: 10 passed (mocked Gemini)
  - `test_allocation.py`: 10 passed
  - `test_orchestrator_and_evaluator.py`: 4 passed
  - `test_dual_providers.py`: 9 passed (local mode, gemini mode, hybrid routing, `ALLOW_CLOUD_DATA` privacy gate, per-task overrides, unavailable provider / no silent fallback, Ollama structured JSON & `prompt_eval_count`/`eval_count`, missing FFmpeg error, provider-separated caching)

---

## 4. Live Local Model Verification (`qwen2.5:3b` on `case_01`)

```bash
PYTHONPATH=code python3 -m scripts.analyze_case --case-id case_01 --mode local --no-media
```
- **Status**: **Passed (exit code 0)**
- **Provider / Model**: `ollama` / `qwen2.5:3b`
- **Latency**: `20,623.73 ms` (~20.6s)
- **Ollama Eval Counters**: `prompt_eval_count = 2050`, `eval_count = 539`, `total_tokens = 2589` (`token_unit = "ollama_eval_counts"`)
- **Validation**: Output passed Pydantic `CampaignAnalysis` validation and strict `EvidenceBundle` source-ID validation (`ab-test_01:arm_01:delivery_01`, `ab-test_01:arm_02:delivery_02`).
- **Quality & Performance Observation**: `qwen2.5:3b` correctly identified the `cost_per_outcome` objective, `10%` uninstall limit, and pending `delivery_04` secondary report, but left `performance_findings` / `ad_assessments` arrays empty and took ~20.6s for a single text-only call. Python's deterministic Phase 4 engine remains essential for exact metrics, constraint enforcement, and budget allocation.

---

## 5. Unavailable Live Tests & Remaining Blockers

- **Live Local Vision (`qwen2.5vl:3b`) & Video Frame Extraction (`ffmpeg`)**: Not executed because `qwen2.5vl:3b` is not pulled locally and `ffmpeg` is not installed.
- **Live Gemini (`gemini` / `hybrid` cloud calls)**: Not executed (`0` live Gemini calls) because `GEMINI_API_KEY` is not configured.
