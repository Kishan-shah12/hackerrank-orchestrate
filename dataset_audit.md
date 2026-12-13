# CampaignPilot AI — Dataset & Repository Audit

Generated from read-only inspection via [`code/audit_data.py`](code/audit_data.py) using Python's standard library (`sqlite3` in `?mode=ro` read-only URI mode). No dataset files or starter files were modified, deleted, or renamed, and no AI API calls were made.

---

## Part A — Repository Inventory

- **Repository root**: `hackerrank-orchestrate-december26/`
- **Total directories**: 44 (excluding hidden directories)
- **Total files**: 141 (excluding hidden files)

### Top-Level Files & Directories
- `AGENTS.md` — challenge instructions, checks, and `log.txt` format
- `README.md` — quick start, dataset overview, output contract, submission overview
- `problem_statement.md` — full problem statement and evaluation criteria
- `SUBMISSION.md` — packaging and upload instructions (`code.zip`, `output.csv`, `chat_transcript.zip`)
- `agent_trace_instructions.md` — trace export instructions
- `code/` — implementation and evaluation directory
- `dataset/` — supplied input dataset

### Existing Starter Code (Preserved Untouched)
All four starter files in `code/` are currently 0-byte empty placeholders:
- `code/main.py` (0 bytes)
- `code/evaluation/main.py` (0 bytes)
- `code/evaluation/evaluation.md` (0 bytes)
- `code/evaluation/usage_report.md` (0 bytes)

*(New audit deliverable added: `code/audit_data.py`.)*

### Dataset Assets Identified
- **CSVs (4)**:
  - `dataset/marketing_requests.csv`
  - `dataset/sample_marketing_requests.csv`
  - `dataset/sample_output.csv`
  - `dataset/output.csv` (blank template)
- **SQLite databases (8)**:
  - `dataset/ab_tests.sqlite`
  - `dataset/ad_limits.sqlite`
  - `dataset/ads.sqlite`
  - `dataset/case_scopes.sqlite`
  - `dataset/delivery_report.sqlite`
  - `dataset/outcome_reports.sqlite`
  - `dataset/secondary_reports.sqlite`
  - `dataset/video_segment_metrics.sqlite`
- **Campaign briefs (30)**: `dataset/campaign_briefs/*.md` (30 Markdown files)
- **Media directories (39)**: `dataset/media/<brand-slug>/` (39 subdirectories containing 88 files total)

---

## Part B — CSV Audit

### 1. Inventory of All CSV Files

| File | Rows | Columns | Duplicate `case_id` |
| --- | ---: | --- | ---: |
| `dataset/marketing_requests.csv` | 500 | 13 | 0 |
| `dataset/sample_marketing_requests.csv` | 37 | 13 | 0 |
| `dataset/sample_output.csv` | 37 | 8 | 0 |
| `dataset/output.csv` | 0 | 8 | 0 |

### 2. `dataset/marketing_requests.csv` (500 Scored Requests)
- **Exact columns (13)**:
  `case_id`, `campaign_id`, `question`, `as_of`, `decision_deadline`, `budget_usd`, `objective`, `success_event`, `outcome_value_usd`, `incentive_cost_usd`, `secondary_metric`, `secondary_operator`, `secondary_limit_pct`
- **Counts & Date Range**:
  - Total requests: **500**
  - Unique `case_id`s: **500** (no duplicates)
  - Unique `campaign_id`s: **30** (`campaign_01` through `campaign_30`)
  - `as_of` min / max: **`2026-01-13`** to **`2026-12-20`**
  - `decision_deadline` min / max: **`2026-01-17`** to **`2026-12-23`**
- **Missing Values**:
  - `outcome_value_usd`: **464** missing (present in 36 rows, float strings e.g. `42.0`, `26.0`)
  - `incentive_cost_usd`: **490** missing (present in 10 rows, float strings e.g. `0.55`, `2.00`)
  - All other 11 columns (`case_id`, `campaign_id`, `question`, `as_of`, `decision_deadline`, `budget_usd`, `objective`, `success_event`, `secondary_metric`, `secondary_operator`, `secondary_limit_pct`): **0** missing
- **Requests per Campaign**:
  - 20 requests each: `campaign_02`, `campaign_11`, `campaign_26` (3 campaigns)
  - 18 requests each: `campaign_15`, `campaign_16`, `campaign_19`, `campaign_23` (4 campaigns)
  - 16 requests each: remaining 23 campaigns (`campaign_01`, `campaign_03`–`campaign_10`, `campaign_12`–`campaign_14`, `campaign_17`, `campaign_18`, `campaign_20`–`campaign_22`, `campaign_24`, `campaign_25`, `campaign_27`–`campaign_30`)
- **Objective Distribution**:
  - `cost_per_outcome`: **418** (83.6%)
  - `net_value`: **52** (10.4%)
  - `max_confirmed_outcomes`: **30** (6.0%)
- **Secondary Operator Distribution**:
  - `<=`: **490**
  - `>=`: **10**
- **Secondary Metric Distribution (33 distinct metrics)**:
  `seven_day_uninstall_rate` (32), `failed_guide_delivery_rate` (30), `late_gift_fulfillment_rate` (20), `late_gift_delivery_rate` (20), `coastal_collection_return_rate` (20), `stock_related_cancellation_rate` (18), `invalid_campaign_code_rate` (18), `first_order_delivery_failure_rate` (18), `eligible_fold8_return_rate` (16), `two_channel_publication_failure_rate` (16), `kit_eligibility_rejection_rate` (16), `number_transfer_failure_rate` (16), `first_sandbox_publish_failure_rate` (16), `paid_pickup_cancellation_rate` (16), `install_eligibility_rejection_rate` (16), `first_exercise_test_failure_rate` (16), `eligible_air_monarch_iv_return_rate` (16), `eligible_soundgear_clips_return_rate` (16), `featured_bar_substitution_rate` (16), `live_mode_misrouting_rate` (16), `dealer_no_show_rate` (16), `eligible_case_return_rate` (16), `invalid_estimate_rate` (16), `substitution_rate` (16), `post_publish_verification_failure_rate` (16), `rejected_eligible_area_claim_rate` (14), `qualified_demo_no_show_rate` (14), `workflow_verification_failure_rate` (14), `approved_poster_share_of_qr_entries` (2), `correct_practice_org_share_of_workflow_starts` (2), `target_company_share_of_booked_demos` (2), `intended_audience_share_of_delivered_guides` (2), `first_attempt_assigned_test_link_share` (2).

### 3. `sample_marketing_requests.csv` vs `sample_output.csv`
- Both files have **37** rows, **0** duplicate `case_id`s, and **exact 1:1 `case_id` match in identical order** (`in_requests_not_output = []`, `in_output_not_requests = []`).
- **0 overlap** between `sample_marketing_requests.csv` `case_id`s (`case_01`–`case_37`? Note: `case_36` and `case_37` appear in `marketing_requests.csv`, while `sample_marketing_requests.csv` has 37 disjoint `case_id`s — zero intersection between the two sets).
- All 5 `_json` columns in `sample_output.csv` (`allocations_json`, `decision_metrics_json`, `creative_recommendations_json`, `comparisons_json`, `evidence_refs_json`) parse cleanly as JSON arrays (`0` errors).
- In `sample_marketing_requests.csv`, `outcome_value_usd` is missing in 35/37 rows and `incentive_cost_usd` is missing in 37/37 rows.

### 4. Blank Output Template (`dataset/output.csv`)
- **0 data rows**, exact 8-column header:
  `case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale`

---

## Part C — SQLite Audit (Read-Only)

Every `.sqlite` file in `dataset/` contains **exactly 1 table** with the same base name, and **0 declared SQLite `FOREIGN KEY` constraints** (`PRAGMA foreign_key_list` is empty on all tables).

### 1. `case_scopes.sqlite` → table `case_scopes` (**1,239 rows**)
- **Primary Key**: `scope_id`
- **Candidate Relationship Columns**: `scope_id`, `case_id`
- **Schema (`PRAGMA table_info`)**:

| cid | name | type | notnull | pk | null/empty |
| ---: | --- | --- | ---: | ---: | ---: |
| 0 | `scope_id` | TEXT | 1 | 1 | 0 |
| 1 | `case_id` | TEXT | 0 | 0 | 45 |
| 2 | `country` | TEXT | 1 | 0 | 0 |
| 3 | `region` | TEXT | 0 | 0 | 0 |
| 4 | `audience` | TEXT | 1 | 0 | 0 |
| 5 | `platform` | TEXT | 1 | 0 | 0 |
| 6 | `channel` | TEXT | 1 | 0 | 0 |
| 7 | `device` | TEXT | 0 | 0 | 0 |
| 8 | `os` | TEXT | 0 | 0 | 0 |
| 9 | `language` | TEXT | 0 | 0 | 2 |
| 10 | `age_band` | TEXT | 0 | 0 | 0 |
| 11 | `eligible` | INTEGER | 0 | 0 | 45 |
| 12 | `max_spend_usd` | REAL | 0 | 0 | 593 |

- **Representative Rows (3)**:
  1. `scope_01` | `case_10` | `KR` | `Seoul` | `working professionals considering a foldable phone` | `Facebook` | `facebook_feed` | `mobile` | `iOS` | `ko-KR` | `25–44` | `eligible=0` | `max_spend_usd=None`
  2. `scope_02` | `case_06` | `US` | `United States` | `platform engineering leads` | `Facebook` | `facebook_feed` | `mobile` | `iOS` | `en-US` | `18+` | `eligible=1` | `max_spend_usd=74.0`
  3. `scope_03` | `case_30` | `SG` | `Singapore` | `internal developer-tooling and platform engineering teams` | `Facebook` | `facebook_feed` | `desktop` | `web` | `en-SG` | `25–49` | `eligible=0` | `max_spend_usd=None`
- **Key Distributions**: `eligible`: `1` (726), `0` (468), `NULL` (45 — all 45 correspond to `ad_source = 'peer'` ads). `platform`: Facebook (683), Instagram (275), LinkedIn (110), YouTube (67), Google Ads (64), Fanout (40).

### 2. `ads.sqlite` → table `ads` (**221 rows**)
- **Primary Key**: `ad_id`
- **Candidate Relationship Columns**: `ad_id`, `campaign_id`
- **Schema (`PRAGMA table_info`)**:

| cid | name | type | notnull | pk | null/empty |
| ---: | --- | --- | ---: | ---: | ---: |
| 0 | `ad_id` | TEXT | 1 | 1 | 0 |
| 1 | `campaign_id` | TEXT | 1 | 0 | 0 |
| 2 | `ad_copy` | TEXT | 0 | 0 | 3 |
| 3 | `cta` | TEXT | 0 | 0 | 18 |
| 4 | `media_path` | TEXT | 1 | 0 | 8 |
| 5 | `ad_source` | TEXT | 1 | 0 | 0 |
| 6 | `brand` | TEXT | 1 | 0 | 0 |

- **Representative Rows (3)**:
  1. `ad_28` | `campaign_06` | `"Bring four eligible phones..."` | `Shop Now` | `media/att/bring-your-phone-still-1448495016928983.jpg` | `campaign` | `AT&T`
  2. `ad_52` | `campaign_11` | `"Discover the Calico Critters..."` | `Shop now` | `media/barnes-and-noble/calico-critters-cozy-cottage-1540755104503237.mp4` | `campaign` | `Barnes & Noble`
  3. `ad_121` | `campaign_25` | `"Long distance sisters = saying yes..."` | `Shop now` | `media/jbl/soundgear-sisters-getaway-1148597707925628.mp4` | `campaign` | `JBL`
- **Key Distributions**: `ad_source`: `campaign` (207), `peer` (14).

### 3. `delivery_report.sqlite` → table `delivery_report` (**2,155 rows**)
- **Primary Key**: `delivery_id`
- **Candidate Relationship Columns**: `delivery_id`, `scope_id`, `ad_id`
- **Schema (`PRAGMA table_info`)**:

| cid | name | type | notnull | pk | null/empty |
| ---: | --- | --- | ---: | ---: | ---: |
| 0 | `delivery_id` | TEXT | 1 | 1 | 0 |
| 1 | `scope_id` | TEXT | 1 | 0 | 0 |
| 2 | `delivery_date` | TEXT | 1 | 0 | 0 |
| 3 | `impressions` | INTEGER | 1 | 0 | 0 |
| 4 | `clicks` | INTEGER | 1 | 0 | 0 |
| 5 | `interactions` | INTEGER | 0 | 0 | 0 |
| 6 | `video_starts` | INTEGER | 0 | 0 | 1,252 |
| 7 | `spend_usd` | REAL | 1 | 0 | 0 |
| 8 | `ad_id` | TEXT | 1 | 0 | 0 |

- **Representative Rows (3)**:
  1. `delivery_01` | `scope_110` | `2026-05-26` | imp=6400 | clicks=168 | int=245 | video_starts=1040 | spend=72.0 | `ad_13`
  2. `delivery_02` | `scope_110` | `2026-05-26` | imp=6400 | clicks=132 | int=164 | video_starts=None | spend=72.0 | `ad_12`
  3. `delivery_03` | `scope_29` | `2026-05-27` | imp=7550 | clicks=193 | int=271 | video_starts=1180 | spend=90.0 | `ad_13`
- **Dates**: `delivery_date` spans **`2025-02-18`** to **`2026-12-09`** (344 distinct dates).

### 4. `outcome_reports.sqlite` → table `outcome_reports` (**4,571 rows**)
- **Primary Key**: `report_id`
- **Candidate Relationship Columns**: `report_id`, `delivery_id`
- **Schema (`PRAGMA table_info`)**:

| cid | name | type | notnull | pk | null/empty |
| ---: | --- | --- | ---: | ---: | ---: |
| 0 | `report_id` | TEXT | 1 | 1 | 0 |
| 1 | `delivery_id` | TEXT | 1 | 0 | 0 |
| 2 | `event` | TEXT | 1 | 0 | 0 |
| 3 | `stage` | TEXT | 1 | 0 | 0 |
| 4 | `count` | INTEGER | 0 | 0 | 62 |
| 5 | `reported_on` | TEXT | 1 | 0 | 0 |
| 6 | `settles_on` | TEXT | 0 | 0 | 4,509 |
| 7 | `measurement_definition` | TEXT | 0 | 0 | 4,049 |

- **Representative Rows (3)**:
  1. `outcome-report_01` | `delivery_01` | `attributed_new_install` | `funnel` | count=25 | `reported_on=2026-05-29` | `settles_on=None` | `measurement_definition=None`
  2. `outcome-report_02` | `delivery_01` | `first_fulfilled_attributed_app_order` | `outcome` | count=12 | `reported_on=2026-05-29` | `settles_on=None` | `measurement_definition=None`
  3. `outcome-report_03` | `delivery_02` | `attributed_new_install` | `funnel` | count=25 | `reported_on=2026-05-29` | `settles_on=None` | `measurement_definition=None`
- **Dates & Statuses**: `stage`: `funnel` (2,289), `outcome` (2,282). `reported_on`: `2025-02-19` to `2026-12-22`. `settles_on` (populated on 62 rows where `count` is NULL): `2026-01-12` to `2026-12-20`. `measurement_definition` includes critical status/reconciliation notes (e.g., `"Qualification review still open for this cohort."`, `"Final unique qualifying outcomes after reconciliation."`, `"Dashboard placeholder. The signed qualifying outcome report controls the decision."`).

### 5. `secondary_reports.sqlite` → table `secondary_reports` (**2,193 rows**)
- **Primary Key**: `report_id`
- **Candidate Relationship Columns**: `report_id`, `delivery_id`
- **Schema (`PRAGMA table_info`)**:

| cid | name | type | notnull | pk | null/empty |
| ---: | --- | --- | ---: | ---: | ---: |
| 0 | `report_id` | TEXT | 1 | 1 | 0 |
| 1 | `delivery_id` | TEXT | 1 | 0 | 0 |
| 2 | `metric` | TEXT | 1 | 0 | 0 |
| 3 | `numerator` | INTEGER | 0 | 0 | 77 |
| 4 | `denominator` | INTEGER | 0 | 0 | 0 |
| 5 | `window_days` | INTEGER | 1 | 0 | 0 |
| 6 | `reported_on` | TEXT | 1 | 0 | 0 |
| 7 | `settles_on` | TEXT | 0 | 0 | 2,116 |

- **Representative Rows (3)**:
  1. `secondary-report_01` | `delivery_01` | `seven_day_uninstall_rate` | `3/25` | `window_days=7` | `reported_on=2026-06-03` | `settles_on=None`
  2. `secondary-report_02` | `delivery_02` | `seven_day_uninstall_rate` | `1/25` | `window_days=7` | `reported_on=2026-06-03` | `settles_on=None`
  3. `secondary-report_03` | `delivery_03` | `seven_day_uninstall_rate` | `1/30` | `window_days=7` | `reported_on=2026-06-04` | `settles_on=None`
- **Windows & Dates**: `window_days`: 3 (1,660), 7 (502), 6 (10), 8 (6), 5 (6), 4 (6), 2 (3). `reported_on`: `2025-02-21` to `2026-12-25`. `settles_on` (populated on all 77 rows where `numerator` is NULL): `2026-01-18` to `2026-12-23`.

### 6. `ad_limits.sqlite` → table `ad_limits` (**792 rows**)
- **Primary Key**: `limit_id`
- **Candidate Relationship Columns**: `limit_id`, `scope_id`, `ad_id`
- **Schema (`PRAGMA table_info`)**:

| cid | name | type | notnull | pk | null/empty |
| ---: | --- | --- | ---: | ---: | ---: |
| 0 | `limit_id` | TEXT | 1 | 1 | 0 |
| 1 | `scope_id` | TEXT | 1 | 0 | 0 |
| 2 | `ad_id` | TEXT | 1 | 0 | 0 |
| 3 | `max_spend_usd` | REAL | 0 | 0 | 0 |
| 4 | `remaining_capacity` | INTEGER | 0 | 0 | 774 |
| 5 | `effective_on` | TEXT | 1 | 0 | 0 |
| 6 | `reported_on` | TEXT | 1 | 0 | 0 |
| 7 | `reason` | TEXT | 1 | 0 | 0 |

- **Representative Rows (3)**:
  1. `ad-limit_01` | `scope_110` | `ad_12` | `max_spend_usd=55.0` | `remaining_capacity=12` | `effective_on=2026-06-05` | `reported_on=2026-06-05` | `"Boston operations cleared up to $55 of additional spend for this placement and variant."`
  2. `ad-limit_02` | `scope_114` | `ad_71` | `max_spend_usd=0.0` | `remaining_capacity=None` | `effective_on=2026-05-10` | `reported_on=2026-05-10` | `"The creative names the other market's parlour."`
  3. `ad-limit_03` | `scope_114` | `ad_74` | `max_spend_usd=0.0` | `remaining_capacity=None` | `effective_on=2026-05-10` | `reported_on=2026-05-10` | `"The creative names the other market's parlour."`
- **Dates**: `effective_on`: `2026-01-08` to `2026-12-21`. `reported_on`: `2026-01-08` to `2026-12-17`. 792 rows cover 424 distinct `(scope_id, ad_id)` pairs (up to 3 rows per pair — provisional vs signed/revised clearances).

### 7. `ab_tests.sqlite` → table `ab_tests` (**210 rows**, **98** distinct `comparison_id`s)
- **Primary Key**: Composite `(comparison_id, arm_id, delivery_id)`
- **Candidate Relationship Columns**: `comparison_id`, `arm_id`, `delivery_id`
- **Schema (`PRAGMA table_info`)**:

| cid | name | type | notnull | pk | null/empty |
| ---: | --- | --- | ---: | ---: | ---: |
| 0 | `comparison_id` | TEXT | 1 | 1 | 0 |
| 1 | `arm_id` | TEXT | 1 | 2 | 0 |
| 2 | `delivery_id` | TEXT | 1 | 3 | 0 |
| 3 | `assignment_method` | TEXT | 1 | 0 | 0 |
| 4 | `changed_element` | TEXT | 1 | 0 | 0 |
| 5 | `held_fixed` | TEXT | 1 | 0 | 0 |
| 6 | `reported_on` | TEXT | 1 | 0 | 0 |

- **Representative Rows (3)**:
  1. `ab-test_01` | `arm_01` | `delivery_01` | `reported_on=2026-06-03` (Starbucks Boston control)
  2. `ab-test_01` | `arm_02` | `delivery_02` | `reported_on=2026-06-03` (Starbucks Boston treatment, video -> text only)
  3. `ab-test_32` | `arm_01` | `delivery_517` | `reported_on=2026-07-12` (CHAGEE LA control)
- **Dates**: `reported_on` spans `2025-07-28` to `2026-12-17`.

### 8. `video_segment_metrics.sqlite` → table `video_segment_metrics` (**594 rows**)
- **Primary Key**: `segment_report_id`
- **Candidate Relationship Columns**: `segment_report_id`, `delivery_id`
- **Schema (`PRAGMA table_info`)**:

| cid | name | type | notnull | pk | null/empty |
| ---: | --- | --- | ---: | ---: | ---: |
| 0 | `segment_report_id` | TEXT | 1 | 1 | 0 |
| 1 | `delivery_id` | TEXT | 1 | 0 | 0 |
| 2 | `segment_start_ms` | INTEGER | 1 | 0 | 0 |
| 3 | `segment_end_ms` | INTEGER | 1 | 0 | 0 |
| 4 | `playbacks_at_start` | INTEGER | 1 | 0 | 0 |
| 5 | `playbacks_at_end` | INTEGER | 1 | 0 | 0 |
| 6 | `cta_clicks` | INTEGER | 0 | 0 | 0 |
| 7 | `reported_on` | TEXT | 1 | 0 | 0 |

- **Representative Rows (3)**:
  1. `video-segment_01` | `delivery_03` | `0–3000 ms` | start=1180 | end=690 | cta_clicks=14 | `reported_on=2026-05-28`
  2. `video-segment_02` | `delivery_03` | `3000–4000 ms` | start=690 | end=580 | cta_clicks=36 | `reported_on=2026-05-28`
  3. `video-segment_03` | `delivery_45` | `0–3100 ms` | start=567 | end=390 | cta_clicks=10 | `reported_on=2026-05-17`
- **Ranges**: `segment_start_ms`: 0–34,610 ms; `segment_end_ms`: 550–35,800 ms; `reported_on`: `2026-02-05` to `2026-12-12`.

---

## Part D — Campaign Briefs Audit

- **Count & Format**: **30** Markdown files (`dataset/campaign_briefs/*.md`), all following a consistent structure:
  - `# <Brand> · <Campaign Title>`
  - `- **Campaign ID** \`campaign_XX\``
  - `## What the campaign is about` (target audience, geos, product/offer)
  - `## Success criteria` (`- **Primary metric** ...`, `- **Qualifying outcome** ...`)
  - `## Budget` (`- **Total budget** ...`, `- **Testing allowance** ...`, `- **Decision deadline** ...`)
- **Completeness**: All 30 briefs contain all 8 expected fields (`missing_fields_issues = []`), and all 30 `campaign_id`s match the 30 `campaign_id`s in `marketing_requests.csv` 1:1.
- **Note on Budgets**: Briefs specify overall campaign budgets (e.g., USD 440–810) and testing allowances, whereas each row in `marketing_requests.csv` specifies a per-request remaining/incremental `budget_usd` (e.g., `$125`, `$130`) and exact `as_of` / `decision_deadline` dates.

---

## Part E — Media Audit

- **Total media files on disk**: **88** across 39 `dataset/media/<brand>/` subdirectories:
  - **Images (`.jpg`)**: **60** files (2,127,028 bytes total)
  - **Videos (`.mp4`)**: **28** files (21,285,740 bytes total; min 189,048 B, max 3,775,385 B, avg 760,205.0 B)
  - **Other extensions**: **0**
- **Catalog References (`ads.sqlite.media_path`)**:
  - 213 of 221 `ads` rows have non-empty `media_path`; 8 rows have `""` (text-only ads).
  - **Carousel / Multi-image pitfall**: 6 `ads` rows (`ad_33`, `ad_36`, `ad_103`, `ad_104`, `ad_106`, `ad_153`) store **newline-separated (`\n`)** lists of 3 or 8 `.jpg` paths in `media_path`.
  - When split on `\n`, **all 88 media files on disk are referenced** (`unique_referenced_files_existing = 88`, `unreferenced_media_files_count = 0`) and there are **0 broken media references**.

---

## Part F — Verified Data Relationship Map

```text
marketing_requests.csv (500)
  ├──[campaign_id]──> campaign_briefs/*.md (30)                [N:1, 500/500 matched]
  └──[case_id]──────> case_scopes.sqlite (1,239)              [1:N, 500/500 matched; 45 peer scopes have case_id=NULL]
                        ├──[scope_id]──> delivery_report.sqlite (2,155) [1:N, 0 orphan deliveries; 3 scopes have 0 deliveries]
                        │                  ├──[ad_id]──────> ads.sqlite (221) [N:1, 0 orphans]
                        │                  │                   ├──[campaign_id]──> campaign_briefs/*.md / requests
                        │                  │                   └──[media_path (split \n)]──> dataset/media/* (88 files)
                        │                  ├──[delivery_id]──> outcome_reports.sqlite (4,571) [1:N, 0 orphans]
                        │                  ├──[delivery_id]──> secondary_reports.sqlite (2,193) [1:N, 59 deliveries have 0 secondary reports]
                        │                  ├──[delivery_id]──> ab_tests.sqlite (210 rows / 98 comparisons) [1:1 per delivery_id, up to 2 deliveries per (comparison_id, arm_id)]
                        │                  └──[delivery_id]──> video_segment_metrics.sqlite (594 rows / 270 deliveries) [1:N, 0 orphans]
                        └──[(scope_id, ad_id)]──> ad_limits.sqlite (792 rows / 424 pairs) [1:N, 0 orphan scope_id/ad_id]
```

---

## Part G — Unresolved Questions & Potential Data Pitfalls

1. **Strict `as_of` Temporal Cutoff**: `delivery_report.delivery_date` (up to `2026-12-09`), `outcome_reports.reported_on` (up to `2026-12-22`), `secondary_reports.reported_on` (up to `2026-12-25`), `ad_limits.reported_on`/`effective_on` (up to `2026-12-21`), and `ab_tests.reported_on` (up to `2026-12-17`) all contain dates *after* earlier requests' `as_of` dates (`2026-01-13`–`2026-12-20`). Every query must filter by `<= as_of` to avoid future-data leakage.
2. **Multiple `ad_limits` Rows per `(scope_id, ad_id)`**: 792 rows cover 424 `(scope_id, ad_id)` pairs (up to 3 rows per pair), including superseded provisional quotes vs signed clearances and future allocation windows (`effective_on > as_of`). Must select the latest applicable signed/effective limit as of `as_of`.
3. **Multiple `outcome_reports` Rows & Placeholders per `delivery_id`**: `outcome_reports` has both `stage='funnel'` and `stage='outcome'` rows, plus 62 rows with `count IS NULL` and `settles_on` populated, and `measurement_definition` notes indicating open reviews or dashboard placeholders superseded by signed reports.
4. **Pending Secondary Metrics**: 77 rows in `secondary_reports` have `numerator IS NULL` and `settles_on` populated; these must be surfaced as `pending` (`null` value, `meets_limit: null`) if `settles_on > as_of`, rather than treated as `0`.
5. **59 Deliveries Without Secondary Reports**: 59 `delivery_id`s have no row in `secondary_reports.sqlite` (must check whether those are funnel/peer deliveries or missing reports requiring `unavailable` status).
6. **Peer Scopes (`case_id IS NULL`)**: 45 `case_scopes` rows have `case_id IS NULL` and `eligible IS NULL`; they link to the 14 `ad_source = 'peer'` ads in `ads.sqlite` and must be retrieved via `ads.campaign_id` rather than `case_scopes.case_id`.
7. **Newline-Separated `media_path` in `ads.sqlite`**: 6 carousel ads store multiple `\n`-separated paths in `media_path`; media loaders must split on `\n`.
8. **Sparse `outcome_value_usd` & `incentive_cost_usd` in `marketing_requests.csv`**: Missing in 464 and 490 of 500 rows respectively (expected primarily for `net_value` / incentive-adjusted cases, but must be verified against the 52 `net_value` requests).
