# Phase 2 — Evidence Retrieval Engine Validation Report

## 1. Architecture & Modules Implemented

All modules live under `code/campaign_pilot/` with the CLI at `code/scripts/inspect_case.py` and tests at `code/tests/test_evidence_retrieval.py`:

- [`campaign_pilot/config.py`](campaign_pilot/config.py) — Centralizes repository and dataset paths resolved relative to the repo root (never `os.getcwd()`).
- [`campaign_pilot/models.py`](campaign_pilot/models.py) — Typed dataclasses (`MarketingRequest`, `CampaignBrief`, `CandidateScope`, `AdVariant`, `CreativeAsset`, `DeliveryEvidence`, `OutcomeEvidence`, `SecondaryEvidence`, `AdLimitEvidence`, `ComparisonEvidence`, `VideoSegmentRecord`, `PeerBenchmarkEvidence`, `SourceReference`, `MissingEvidenceWarning`, `EvidenceBundle`). Every record retains `source_table` and `primary_key`.
- [`campaign_pilot/repository.py`](campaign_pilot/repository.py) — Read-only SQLite (`?mode=ro`) and CSV access using `sqlite3.Row`, parameterized SQL, and context managers.
- [`campaign_pilot/brief_parser.py`](campaign_pilot/brief_parser.py) — Parses all 30 Markdown briefs, preserves `raw_text`, validates `campaign_id` uniqueness/matching, and never invents missing fields.
- [`campaign_pilot/report_resolver.py`](campaign_pilot/report_resolver.py) — Enforces `as_of` temporal cutoffs, preserves full report history, resolves `outcome_reports` per `(delivery_id, event, stage)` without summing versions or merging `funnel` and `outcome` stages, resolves `secondary_reports` per `(delivery_id, metric)`, and resolves `ad_limits` per `(scope_id, ad_id)` separating active (`effective_on <= as_of`) from future-effective limits (`effective_on > as_of`).
- [`campaign_pilot/media.py`](campaign_pilot/media.py) — Resolves `ads.media_path` relative to `dataset/`, splits newline-separated carousel paths, blocks path traversal outside `dataset/`, and records file existence, type, extension, and byte size.
- [`campaign_pilot/evidence_service.py`](campaign_pilot/evidence_service.py) — Implements `get_evidence_bundle(case_id)` using independent per-table queries grouped by `delivery_id` (zero cross-table row multiplication) and strictly isolates peer ads (`ad_source = 'peer'`, `case_id IS NULL` scopes) into `peer_benchmarks`.
- [`scripts/inspect_case.py`](scripts/inspect_case.py) — CLI (`PYTHONPATH=code python3 -m scripts.inspect_case --case-id CASE_ID`) with `--json` / `--json-out` export.

---

## 2. Pytest Verification

Command run from repository root:
```bash
PYTHONPATH=code python3 -m pytest code/tests/test_evidence_retrieval.py -v
```
Result: **14 passed in 0.30s** covering:
- Disjointness of the 500 scored `case_id`s and 37 sample `case_id`s
- Exact case lookup and `KeyError` on unknown `case_id`
- All 30 campaign briefs matching and `raw_text` preservation
- Scope eligibility separation (`eligible == 1` vs `0`/`None`)
- Peer exclusion from spending candidates
- Delivery date cutoff (`delivery_date <= as_of`)
- Report publication cutoff (`reported_on <= as_of`) and pending settlements
- Outcome report version resolution (no summing, stage separation)
- Ad limit precedence and future-effective exclusion + conflict detection
- No row multiplication across one-to-many tables
- Carousel media path splitting and path-traversal guard
- Missing secondary reports handling
- Source reference completeness across all 37 sample requests

---

## 3. Five Inspected Cases (`scripts.inspect_case`)

1. **`case_37` (`marketing_requests.csv`, `cost_per_outcome`)** — `campaign_21` (PUMA), `$130.00`, `as_of=2026-10-15`, `deadline=2026-10-19`, secondary `seven_day_uninstall_rate <= 10.0%`.
   - Retrieved: 2 eligible scopes (0 excluded), 3 candidate deliveries, 2 ads, 7 confirmed outcome groups, 3 confirmed secondary groups, 2 active ad limits (0 conflicts), 2 creative assets (0 missing), 0 A/B tests, 0 peer benchmarks, 21 source references.
2. **`case_36` (`marketing_requests.csv`, `net_value`)** — `campaign_02` (Target), `$125.00`, `as_of=2026-12-16`, `deadline=2026-12-19`, secondary `late_gift_fulfillment_rate <= 6.0%`.
   - Retrieved: 1 eligible scope (0 excluded), 2 candidate deliveries, 2 ads, 4 confirmed outcome groups, 2 confirmed secondary groups, 0 ad limits, 2 creative assets, 1 peer ad (4 deliveries), 18 source references.
3. **`case_54` (`marketing_requests.csv`, `max_confirmed_outcomes`)** — `campaign_09` (Samsung), `$160.00`, `as_of=2026-03-26`, `deadline=2026-03-29`, secondary `eligible_fold8_return_rate <= 10.0%`.
   - Retrieved: 1 eligible scope (1 excluded), 2 candidate deliveries, 2 ads, 4 outcome groups (`confirmed`: 3, `signed`: 1), 2 confirmed secondary groups, 2 active ad limits, 2 creative assets, 1 peer ad (4 deliveries), 23 source references.
4. **`case_01` (`sample_marketing_requests.csv`, pending secondary + A/B test + video + peer)** — `campaign_03` (Starbucks), `$180.00`, `as_of=2026-06-05`, `deadline=2026-06-07`, secondary `seven_day_uninstall_rate <= 10.0%`.
   - Retrieved: 2 eligible scopes, 4 candidate deliveries, 2 ads, 8 confirmed outcome groups, 4 secondary groups (`confirmed`: 3, `pending`: 1 — `delivery_04` `SECONDARY_NOT_SETTLED`), 1 active ad limit, 1 completed A/B test (`ab-test_01`), 1 video delivery (4 segments), 1 peer ad (4 deliveries), 34 source references.
5. **`case_02` (`sample_marketing_requests.csv`, excluded scopes + pending secondaries)** — `campaign_01` (IKEA), `$171.00`, `as_of=2026-01-17`, `deadline=2026-01-20`, secondary `kit_request_rejection_rate <= 8.0%`.
   - Retrieved: 2 eligible scopes (2 excluded), 10 candidate deliveries, 5 ads, 20 confirmed outcome groups, 10 secondary groups (`confirmed`: 8, `pending`: 2 — `delivery_07` and `delivery_17` `SECONDARY_NOT_SETTLED`), 5 creative assets, 51 source references.

---

## 4. Ambiguous Business Semantics Documented for Phase 3

1. **Multiple `outcome_reports` with `stage='outcome'` and distinct `event` names**: Some campaigns have multiple `event` values; Phase 3 must match against `request.success_event` when computing primary metrics.
2. **Ad-limit vs. Scope-limit interaction**: Both `case_scopes.max_spend_usd` and `ad_limits.max_spend_usd` (and `remaining_capacity`) can constrain spend; Phase 3 must apply `min(scope_cap, ad_limit_cap, remaining_budget)` and convert `remaining_capacity` (units) where applicable.
3. **59 deliveries without `secondary_reports` rows**: In Phase 3, if a candidate delivery lacks a secondary report, its secondary metric status must be reported as `unavailable` (`null`, `meets_limit: null`), not `0`.
4. **Peer benchmark comparability**: `peer_benchmarks` are retrieved by `ads.campaign_id`; Phase 3 must still check whether each peer delivery's goal, audience, and measurement window are comparable before citing it.
