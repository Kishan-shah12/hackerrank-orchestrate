# Phase 3 — AI Intelligence Layer Validation Report

## 1. Model & SDK Configuration

- **Default Model**: `gemini-3.8-flash` (configurable via `GEMINI_MODEL` or `--model`)
- **SDK**: `google-genai==1.14.0`, `pydantic==2.13.4`, `python-dotenv`
- **Python**: `3.9.6`
- **Interactions API / SDK Note**: `google-genai==1.14.0` does not expose `client.interactions` (`hasattr(client, "interactions") == False`). `GeminiClient` checks `hasattr(self._client, "interactions")` and uses `client.models.generate_content` with `types.GenerateContentConfig(response_mime_type="application/json", response_schema=...)` on `1.14.0`, while remaining forward-compatible with `client.interactions.create`.

## 2. Setup Instructions

1. Copy `code/.env.example` to `code/.env` (or export environment variables):
   ```bash
   export GEMINI_API_KEY="<your-key>"
   export GEMINI_MODEL="gemini-3.8-flash"
   ```
2. Run the optional live smoke test:
   ```bash
   PYTHONPATH=code python3 -m scripts.smoke_test_gemini
   ```
3. Run single-case AI analysis (without budget allocation):
   ```bash
   PYTHONPATH=code python3 -m scripts.analyze_case --case-id case_01
   ```

## 3. API Workflow & Caching

1. **Evidence Assembly (Phase 2)**: `get_evidence_bundle(case_id)` retrieves scopes, deliveries (`<= as_of`), ads, resolved outcomes/secondaries (`<= as_of`), ad limits (`effective_on <= as_of`, `reported_on <= as_of`), A/B tests, video segments, and isolated peer benchmarks.
2. **Creative Analysis (`creative_analyzer.py`)**:
   - Images and carousels (newline-separated `media_path`) are sent via `types.Part.from_bytes` with verified MIME types (`image/jpeg`, `image/png`, `image/webp`, `image/gif`).
   - Videos are uploaded via Gemini Files API (`upload_and_wait_file`), polled until `ACTIVE`, and their file `name`/`uri` is cached by `SHA256(file_bytes) + mime_type` so unchanged videos are reused via `files.get` rather than re-uploaded.
   - Creative analysis results are cached persistently in `code/.cache/creative_analysis/` keyed by `SHA256(media_bytes + model_id + prompt_version)`.
3. **Experiment Analysis (`experiment_analyzer.py`)**: Deterministically computes per-arm spend, impressions, clicks, primary outcomes, CPA, secondary rates, and causal-isolation checks before reasoning.
4. **Campaign Reasoning (`campaign_reasoner.py`)**:
   - Sends the Python-computed evidence context + creative analyses + experiment summaries + `valid_evidence_ids` to Gemini with `CampaignAnalysis` Pydantic schema (`extra="forbid"`).
   - `validate_campaign_analysis_against_bundle()` rejects any response containing hallucinated `case_id`, `ad_id`, `delivery_id`, `comparison_id`, or `evidence_refs`.
   - Cached in `code/.cache/campaign_reasoning/` keyed by `SHA256(context_json + model_id + prompt_version)`. API errors are never cached.

## 4. Test & Live Verification Results

- **Local Environment Check**:
  - `.env` at repository root: **not present**
  - `code/.env`: **not present**
  - `GEMINI_API_KEY` env var: **not set**
  - `GEMINI_MODEL`: defaults to `gemini-3.8-flash`
  - `google-genai` SDK version: `1.14.0`
- **Live Gemini Smoke Test**:
  ```bash
  PYTHONPATH=code python3 -m scripts.smoke_test_gemini
  ```
  Result: `SKIPPED: GEMINI_API_KEY is not set. Add it to your environment or code/.env.`
  - **Actual live API connection result**: **Not executed (blocked by missing `GEMINI_API_KEY`)**
  - **Number of live API calls**: **0**
  - **`case_01` (`--no-media`, with media, cache re-run)**: **Not executed** (requires `GEMINI_API_KEY`)
  - **Live token usage**: **Unavailable** (0 live calls made)
- **Pytest Suite**:
  ```bash
  PYTHONPATH=code python3 -m pytest code/tests/ -v
  ```
  Result: **24 passed in 0.53s** (10 mocked Phase 3 AI tests in `code/tests/test_ai_layer.py` + 14 Phase 2 retrieval tests in `code/tests/test_evidence_retrieval.py`).

## 5. Measured Token Usage & Cache Performance

- **Live token usage**: Unavailable (0 live Gemini calls made without `GEMINI_API_KEY`).
- **Mocked unit test verification**: Verified `UsageTracker` records `input_tokens`, `output_tokens`, `total_tokens` when present, sets `token_status="unavailable"` when `usage_metadata` is `None` (never fabricating counts), and sets `cached=True` with `0` additional `generate_content` calls on cache hits and `files.upload` reuse on prompt-version invalidation.

## 6. Sample Validation Set (Ready for Live Execution)

Once `GEMINI_API_KEY` is configured, run the 5 diverse sample cases covering `cost_per_outcome`, `net_value`, `max_confirmed_outcomes`, pending/excluded evidence, A/B tests, and video/image media:
- `case_01` (`cost_per_outcome`, pending secondary on `delivery_04`, `ab-test_01`, video `ad_13` + `video_segment_metrics`, peer benchmark)
- `case_02` (`cost_per_outcome`, excluded scopes, pending secondaries on `delivery_07` & `delivery_17`)
- `case_36` (`net_value`, `marketing_requests.csv`, Target)
- `case_54` (`max_confirmed_outcomes`, `marketing_requests.csv`, Samsung)
- `case_05` / `case_03` (additional sample requests with media/comparisons)
