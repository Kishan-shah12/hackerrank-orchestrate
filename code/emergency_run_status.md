# CampaignPilot AI — Emergency Run Status Report

**Inspection Timestamp**: `2026-12-13T17:01+05:30` (`2026-12-13T11:31Z`)  
**Running Task**: `1a89681f-89a2-4f21-b0da-c7861c027928/task-501` (`Status: RUNNING`)

---

## 1. Exact Execution Counts & Timing

1. **Successfully completed scored cases**: **23** (23 unique `case_id`s)
2. **Failed cases**: **0**
3. **Current / next `case_id` in progress**: **`case_67`**
4. **Actual elapsed time (logged)**: **380.23 seconds** (~6.34 minutes, from `2026-12-13T11:24:21.125416+00:00` to `2026-12-13T11:30:41.350752+00:00`)
5. **Actual average time per completed case**:
   - Overall across 23 cases (including 12 pre-cached cases): **16.53 s/case**
   - Uncached rate (~11 newly processed cases): **~34.5 s/case** (expected to drop toward ~20 s/case once all 221 ads are cached)
6. **Durable checkpointing**: **Yes**. Each completed case is immediately appended to:
   - `code/.cache/full_run_checkpoints.jsonl` (23 lines)
   - `code/evaluation/scored_traces.jsonl` (23 lines)
   - `code/evaluation/usage_log.jsonl` (76 records)
7. **`output.csv` write behavior**: **Written only at the end** (`output.csv` does **not** exist yet; `orchestrator.py` writes it only when all 500 cases finish with 0 failures).
8. **Realistic completion time**: **~2.7 to 3.5 hours remaining** for the remaining **477** cases (`500 - 23`).

---

## 2. Partial Export & Packaging Readiness

- **Partial CSV capability**: Because `code/.cache/full_run_checkpoints.jsonl` stores the complete validated `row` dictionary for every completed `case_id`, an honest partial CSV of the completed cases can be exported at any time if the deadline arrives before 500/500 finish (without padding or fabricating missing cases).
- **Packaging (`code.zip`, `chat_transcript.zip`)**: Not yet created; `code/evaluation/scored_traces.jsonl` and `code/evaluation/usage_log.jsonl` are actively being appended by `task-501`, and `code/evaluation/evaluation.md` / `usage_report.md` require `python3 code/evaluation/main.py` after `output.csv` is written.
