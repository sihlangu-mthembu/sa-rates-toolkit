# sa-rates-toolkit

![tests](https://github.com/sihlangu-mthembu/sa-rates-toolkit/actions/workflows/tests.yml/badge.svg)

A Python toolkit (pandas, NumPy, SciPy) covering the core mechanics of interest-rate markets, built around South Africa with a US module:

- **ZAR zero curve:** bootstrapped from government bond par yields (annual `freq=1` or semi-annual `freq=2` on uniform or irregular published tenors), with negative-forward no-arbitrage checks and **Nelson-Siegel** + **Nelson-Siegel-Svensson (NSS)** fits.
- **Bond portfolio risk:** prices, **yields to maturity** (SciPy `brentq`), modified duration, effective convexity, parallel **DV01**, and Ho (1992) triangular **key-rate DV01**.
- **Carry and roll-down:** what each bond earns over a year if the curve doesn't move.
- **ZARONIA swap hedge:** sizes both a single 7-year swap and a multi-tenor **key-rate swap basket (`3y / 7y / 10y`)** to neutralise parallel moves, steepeners, flatteners and twists.
- **US module:** a **SOFR** swap curve, and **Treasury futures** cheapest-to-deliver analysis using conversion factors, gross basis, and ACT/360 **implied repo rate**.

**Default `run.py` inputs are illustrative**, and the core maths is verified on **499 real daily US Treasury par yield curves (2024–2025)** in [real/RESULT.md](real/RESULT.md).

## Quick start

```bash
pip install -r requirements.txt    # pandas, numpy, scipy
python run.py                      # writes reports/report.md and reports/curve.svg
python -m unittest discover tests  # 8 tests
```

## Key results

**Portfolio and hedge:**
- **The portfolio:** R200m face across 3-, 7- and 10-year bonds, with a DV01 of about **−R94,600 per basis point**.
- **The hedge:** a **R191m 7-year ZARONIA payer swap** offsets that DV01.

| Scenario | Bonds | Swap hedge | Net |
| --- | --- | --- | --- |
| Parallel +100bp | −R9.14m | +R9.16m | +R0.02m |
| Parallel −100bp | +R9.81m | −R9.79m | +R0.02m |
| Bear steepener (10y +100bp) | −R5.85m | +R5.41m | −R0.44m |
| Bull flattener (10y −100bp) | +R6.26m | −R5.66m | +R0.60m |
| Twist (1y +50bp, 10y −50bp) | +R1.36m | −R0.81m | +R0.55m |

- **Single 7y hedge:** neutralises parallel moves up to a small convexity residual, but leaves R0.4–0.6m of curve risk under steepeners and twists.
- **Key-rate `3y / 7y / 10y` ZARONIA hedge:** solves the exact `3×3` KRD Jacobian (`R49.4m` 3y, `R79.7m` 7y, `R70.1m` 10y), cutting non-parallel curve-shape residual by **>99%** across all scenarios.

## Tested on 499 real US Treasury daily par yield curves (2024–2025)

Pre-registered plan in [real/PLAN.md](real/PLAN.md), held-back results in [real/RESULT.md](real/RESULT.md), reproducible script in [scripts/real_eval.py](scripts/real_eval.py). Tested on official U.S. Department of the Treasury daily par yields (`1y, 2y, 3y, 5y, 7y, 10y, 20y, 30y`; `250` building days in 2024 / `249` held-back days in 2025):

- **Semi-annual (`freq=2`) repricing & YTM round-trip (`1,992` unseen 2025 par bonds):** `max_par_err = 1.99e-13`, `max_ytm_err = 2.49e-13`.
- **Key-rate DV01 & `3y/7y/10y` key-rate hedge:** partition-of-unity error `5.60e-09`; reduced worst steepener/flattener/twist residual by **>= 99.5%** on all `249/249` trading days.
- **Nelson-Siegel vs Nelson-Siegel-Svensson (`1y–30y`):** median RMSE dropped `69%` (`6.76bp -> 2.07bp`), beating NS on `249/249` days (missed the `< 2.0bp` pre-registered bar by `0.07bp` due to the 20-year liquidity kink).
- **No-arbitrage check & code hygiene:** `0/249` negative-forward false alarms; `ruff check .` (0 errors), `mypy .` (0 errors), `14/14` unit tests pass.

**Carry and roll-down (1 year, curve unchanged):**

| Bond | Carry | Roll-down | Total |
| --- | --- | --- | --- |
| 3-year | 0.52% | 0.62% | 1.14% |
| 7-year | 1.64% | 1.55% | 3.19% |
| 10-year | 2.44% | 1.15% | 3.59% |

Carry is coupon income minus the cost of funding at the 1-year rate. Roll-down is the price gain as the bond ages into a shorter, lower-yielding part of an upward-sloping curve. Roll-down peaks at 7 years, where this curve is steepest.

**Nelson-Siegel:** level, slope and curvature summarise the 10-point curve within 1.9bp RMSE.

**Treasury futures:** of four illustrative deliverable notes, the 4.000% 2032 has the lowest gross basis (cash price minus futures price × conversion factor), so it is cheapest to deliver.

## Why ZARONIA, not JIBAR

JIBAR, South Africa's traditional floating reference rate, publishes for the last time on **31 December 2026**, and **ZARONIA** is its successor, just as SOFR replaced USD LIBOR. The swaps here reference compounded overnight rates.

## Simplifications

These are deliberate, and stated so they can be discussed:

- **Annual payments.** ZAR coupons and swap payments are annual; South African government bonds actually pay semi-annually.
- **Basic curve maths.** One curve is used for discounting and forecasting, zero rates are linearly interpolated, and there are no day-count conventions.
- **Simplified Treasury futures.** The conversion factor is approximate, with no accrued interest, implied repo or delivery options.
- **Illustrative data.** No transaction costs, and inputs are not live market prices.

## Project structure

```
sa-rates-toolkit/
├── rates.py        # NumPy: bootstrap, discounting, bond and swap pricing, DV01, duration
├── analytics.py    # SciPy/pandas: Nelson-Siegel fit, yield to maturity, carry and roll-down
├── us_markets.py   # SOFR swap curve, Treasury futures conversion factors and cheapest-to-deliver
├── run.py          # builds the portfolio, hedge, scenarios and report (pandas tables)
├── reports/        # report.md, curve.svg
└── tests/test_rates.py
```

## Author

Sihlangu Mthembu, Economics & Politics (UCT); Fixed Income and Quantitative Methods for Investment (Milpark, NQF 8). Built to deepen the fixed income exposure from my internship at Ashburton Investments.
