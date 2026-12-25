# Does sa-rates-toolkit hold up on 500 real US Treasury par yield curves (2024–2025), semi-annual bond pricing, and multi-tenor key-rate hedging? The plan, written before anything was run

Date: 26 December 2026.

## 1. Real market yield-curve data (US Department of the Treasury)

**Data.** Official daily US Treasury par yield curve CSVs (`1 Yr`, `2 Yr`, `3 Yr`, `5 Yr`, `7 Yr`, `10 Yr`, `20 Yr`, `30 Yr`) published by the U.S. Department of the Treasury:
- *Building split:* Full calendar year **2024** (`https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/2024/all?type=daily_treasury_yield_curve&field_tdr_date_value=2024&page&_format=csv`, ~250 trading days covering deep front-end inversion, the September 2024 50bp cut, and the Q4 bear steepener).
- *Held-back split (not downloaded or inspected until the code is frozen and committed):* Full calendar year **2025** (`.../daily-treasury-rates.csv/2025/all?...`, ~250 unseen trading days).

## 2. Suspected faults & gaps (found by reading `rates.py`, `analytics.py`, `us_markets.py`, `run.py` at `7d5ce9c`)

1. **Annual integer-tenor limitation:** `bootstrap()`, `bond_price()`, `yield_to_maturity()`, `modified_duration()`, `convexity()`, `par_swap_rate()`, and `swap_value()` only handle annual (`freq=1`) integer tenors `1..N`, so real semi-annual South African and US Treasury curves (`[1, 2, 3, 5, 7, 10, 20, 30]`, `freq=2`) cannot be bootstrapped or priced accurately.
2. **Single-tenor hedge leaves ~R0.4–0.6m of curve risk:** As noted in the README, hedging a 3y/7y/10y bond portfolio with a single 7y swap leaves large residual P&L on steepeners, flatteners, and twists; the toolkit has neither `key_rate_dv01` nor a multi-tenor `key_rate_hedge` solver.
3. **4-parameter Nelson-Siegel struggles on real 30-year humped/inverted curves & single-start `tau` can hit local minima:** Adding multi-start `fit_nelson_siegel` and 6-parameter **Nelson-Siegel-Svensson (`fit_nss`)** improves fit on real 1y–30y Treasury curves.
4. **No arbitrage / negative-forward diagnostic:** Real curves or noisy inputs can imply negative forward rates (`DF(t2) > DF(t1)`), which are never checked or reported.
5. **Incomplete CTD analytics & missing analytical cross-checks:** `cheapest_to_deliver()` computes gross basis only (no implied repo rate), and `dv01` / `key_rate_dv01` are never checked against sum-of-KRDs identity or YTM round-trip accuracy across real curves.

## 3. Marks (held-back full-year 2025 US Treasury daily curves, scored once after code freeze)

1. **Exact semi-annual bootstrap repricing across every 2025 trading day:** Bootstrapping every 2025 daily US Treasury par curve (`[1, 2, 3, 5, 7, 10, 20, 30]`, `freq=2`) reprices **100%** of all 8 par bonds per day back to `100.000000` within **`1e-8`**, with **0** crashes or NaNs, and exact YTM round-trip (`bond_price -> yield_to_maturity -> bond_price`) within **`1e-8`**.
2. **Key-rate DV01 identity & multi-tenor hedge risk reduction:** Across all 2025 trading days:
   - The sum of key-rate DV01s across `[3, 7, 10]` (covering all portfolio cash-flow buckets) matches parallel `dv01()` within **`1e-6`** (relative error `< 1e-4`).
   - Replacing the single 7y swap hedge with the 3-tenor `[3, 7, 10]` `key_rate_hedge` reduces worst-case non-parallel scenario residual (steepener, flattener, twist) by at least **90%** on **100%** of 2025 trading days.
3. **Nelson-Siegel-Svensson vs Nelson-Siegel fit on real 1y–30y 2025 curves:** On the held-back 2025 1y–30y curves, `fit_nss` achieves median RMSE **< 2.0 bp** and beats 4-parameter `fit_nelson_siegel` on at least **95%** of trading days (while multi-start `fit_nelson_siegel` never degrades baseline RMSE).
4. **No-arbitrage forward check & implied repo CTD:** `check_no_arbitrage()` reports **0** false alarms on clean positive-forward curves and catches **100%** of planted negative-forward inversions; `implied_repo_rate()` agrees with independent hand formula to `1e-10`.
5. **Speed & code hygiene:** Bootstrapping + pricing + key-rate hedging all ~250 held-back 2025 daily curves finishes in under **2.0s**; all 10 existing tests pass unmodified; `ruff check .` and `mypy .` (strict untyped-defs check matching `.github/workflows/tests.yml`) pass with **0 errors**.

## 4. Canaries (must fail if broken)

- Semi-annual 10y par bond at 9.50% bootstrapped at `freq=2` MUST price at `100.00000000` (not `100.0` only at `freq=1`).
- A curve with `DF(5) > DF(4)` (implied negative 4y–5y forward) MUST be flagged by `check_no_arbitrage()`.
- A key-rate `[3, 7, 10]` hedge MUST cut the README's bear-steepener / twist residual from `~R0.44–0.60m` to `< R0.03m`.
- `yield_to_maturity(price <= 0, ...)` MUST raise a clear `ValueError`.

## 5. What this plan will not test

- Day-count conventions (ACT/365 vs ACT/ACT) and ex-dividend coupon drop dates (covered by `rsa-bond-calculator`).
- Dual-curve OIS discounting vs IBOR basis spreads (this toolkit stays single-curve ZARONIA/SOFR by design).
