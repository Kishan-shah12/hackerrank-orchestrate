# Phase 4 — Financial Budget Allocation Engine Validation Report

## 1. Live Gemini Gate Status

- **Blocker**: `GEMINI_API_KEY` is not configured in the local environment or `.env`, so **0 live Gemini API calls** have been executed.
- All Phase 4 validation runs below were executed in deterministic `--no-ai` diagnostic mode (plus mocked AI unit tests). Full end-to-end AI + allocation runs require setting `GEMINI_API_KEY`.

---

## 2. Implemented Modules (`code/campaign_pilot/allocation/`)

- [`metrics.py`](campaign_pilot/allocation/metrics.py) — Aggregates `DeliveryEvidence`, resolved `OutcomeEvidence` (`stage == 'outcome'`, `event == request.success_event`), and resolved `SecondaryEvidence` (`metric == request.secondary_metric`) at the `(ad_id, scope_id)` grain.
- [`objective.py`](campaign_pilot/allocation/objective.py) — Separate evaluators for `cost_per_outcome`, `net_value`, and `max_confirmed_outcomes`.
- [`constraints.py`](campaign_pilot/allocation/constraints.py) — Hard checks on `case_scopes.eligible == 1`, `ads.ad_source != 'peer'`, `case_scopes.max_spend_usd`, active `ad_limits` (`effective_on <= as_of`, `reported_on <= as_of`, `remaining_capacity`, `has_conflict`), and secondary metric compliance (`meets_limit is True` required; `pending` and `unavailable` fail closed).
- [`risk.py`](campaign_pilot/allocation/risk.py) — 95% Wilson score confidence intervals (`z = 1.96`) for binomial secondary rates `numerator / denominator`, small-sample (`n < 20`) warnings, and boundary-crossing checks.
- [`candidate_scorer.py`](campaign_pilot/allocation/candidate_scorer.py) — Combines metrics, objective, constraints, and risk into `ScoredCandidate`.
- [`optimizer.py`](campaign_pilot/allocation/optimizer.py) — Deterministic constrained greedy marginal-efficiency allocator respecting request budget, shared per-scope `max_spend_usd`, and per-`(scope_id, ad_id)` `ad_limits`, leaving unsupported/capped remainder unallocated. Integrates `proposed_tests` without double-counting test spend into rollout allocations.
- [`validation.py`](campaign_pilot/allocation/validation.py) — Fail-closed independent validator (`validate_decision`).
- [`decision_engine.py`](campaign_pilot/allocation/decision_engine.py) — `AllocationDecision`, `decide_case()`, and `serialize_to_output_row()` matching `dataset/output_json.md`.
- [`scripts/decide_case.py`](scripts/decide_case.py) — CLI (`PYTHONPATH=code python3 -m scripts.decide_case --case-id CASE_ID [--no-ai]`).

---

## 3. Exact Financial Formulas & Source Fields

Let $S$ = `sum(delivery_report.spend_usd)`, $O$ = `sum(authoritative outcome_reports.count)` (for `stage='outcome'` and `event=request.success_event` with confirmed/signed/reconciled status), $V$ = `marketing_requests.outcome_value_usd`, $C_{\text{inc}}$ = `marketing_requests.incentive_cost_usd` (default `0.0` when `None`), $N_{\text{sec}}$ = `sum(secondary_reports.numerator)`, $D_{\text{sec}}$ = `sum(secondary_reports.denominator)`:

1. **Cost per Qualifying Outcome** (`cost_per_outcome`, when $O > 0$):
   $$\text{CPA} = \frac{S}{O}, \quad \text{efficiency\_score} = \frac{1}{\text{CPA}}$$
2. **Net Economic Value** (`net_value`, verified against `sample_output.csv` `case_12`, when $V$ is present):
   $$\text{NetValue} = O \times (V - C_{\text{inc}}) - S, \quad \text{efficiency\_score} = \frac{\text{NetValue}}{S}$$
   If $V$ is `None`, `net_value` is `unavailable` and forward allocation is blocked.
3. **Confirmed Outcome Maximization** (`max_confirmed_outcomes`, when $O > 0$):
   $$\text{OutcomesPerDollar} = \frac{O}{S}, \quad \text{efficiency\_score} = \frac{O}{S}$$
4. **Secondary Rate**:
   $$\text{SecondaryRatePct} = 100 \times \frac{N_{\text{sec}}}{D_{\text{sec}}}$$
5. **95% Wilson Score Confidence Interval** ($z = 1.96$, $p = N_{\text{sec}}/D_{\text{sec}}$, $n = D_{\text{sec}} > 0$):
   $$\text{CI}_{95\%} = 100 \times \frac{p + \frac{z^2}{2n} \pm z\sqrt{\frac{p(1-p)}{n} + \frac{z^2}{4n^2}}}{1 + \frac{z^2}{n}}$$

---

## 4. Pytest Results

```bash
PYTHONPATH=code python3 -m pytest code/tests/ -v
```
Result: **34 passed in 0.68s** (14 Phase 2 retrieval tests + 10 Phase 3 mocked AI tests + 10 Phase 4 allocation tests).

---

## 5. Six Real Case Decisions (`--no-ai` Diagnostic Mode)

1. **`case_01` (`cost_per_outcome`, budget `$180.00`, Starbucks)**:
   - Allocated: `ad_13` in `scope_29` (`$110.00`) + `ad_12` in `scope_110` (`$55.00`) = `$165.00`; **unallocated: `$15.00`** (matches `sample_output.csv` exactly). `ad_12/scope_29` excluded (pending secondary), `ad_13/scope_110` excluded (12% > 10% limit).
2. **`case_02` (`cost_per_outcome`, budget `$171.00`, IKEA)**:
   - Allocated: `ad_05` in `scope_54` (`$77.00`) + `ad_04` in `scope_40` (`$77.00`) = `$154.00`; **unallocated: `$17.00`** (matches `sample_output.csv` exactly).
3. **`case_12` (`net_value`, budget `$125.00`, Barnes & Noble)**:
   - Allocated: `ad_53` in `scope_101` (`$75.00`, highest net value/dollar `$5.39`) + `ad_53` in `scope_46` (`$50.00`) = `$125.00`; **unallocated: `$0.00`**. `ad_51` excluded (return rate > 13%), `ad_52` excluded (pending).
4. **`case_36` (`net_value`, budget `$125.00`, Target — deliberate 100% unallocated)**:
   - Allocated: `[]`; **unallocated: `$125.00`**. Both candidates (`ad_09`, `ad_11` in `scope_1379`) are blocked because `outcome_value_usd` is `None` in `marketing_requests.csv` and the engine refuses to invent economic value.
5. **`case_37` (`cost_per_outcome`, budget `$130.00`, PUMA)**:
   - Allocated: `ad_98` in `scope_655` (`$65.00`) + `ad_98` in `scope_656` (`$35.00`) = `$100.00`; **unallocated: `$30.00`** (capped by scope/ad limits).
6. **`case_54` (`max_confirmed_outcomes`, budget `$160.00`, Samsung)**:
   - Allocated: `ad_42` in `scope_336` (`$71.00`) + `ad_41` in `scope_336` (`$89.00`) = `$160.00`; **unallocated: `$0.00`**.

---

## 6. Known Limitations & Unresolved Financial Assumptions

1. **Constant-Marginal-Efficiency Approximation**: Historical average CPA / net-value-per-dollar is used to rank eligible placements; true diminishing-returns curves are not observable from single-point historical deliveries, so spend is strictly bounded by observed `scope.max_spend_usd` and `ad_limits.max_spend_usd`.
2. **Missing `outcome_value_usd` in `marketing_requests.csv`**: Some `net_value` requests (e.g., `case_36`) have `outcome_value_usd` blank in the CSV; if the unit value is stated only in `question` prose, deterministic CSV parsing leaves it `None` and withholds spend rather than guessing.
3. **Live Gemini Integration**: Remains unverified until `GEMINI_API_KEY` is provided.
