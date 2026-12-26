"""Reproducible real-market evaluation for sa-rates-toolkit on official US Treasury daily par yield curves.

Follows real/PLAN.md:
- building split: full-year 2024 US Treasury daily par yield curves
- held split:     full-year 2025 US Treasury daily par yield curves

Usage:
    python scripts/real_eval.py CACHE_DIR building
    python scripts/real_eval.py CACHE_DIR held
"""
from __future__ import annotations

import csv
import io
import pathlib
import sys
import time
import urllib.request

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from analytics import fit_nelson_siegel, fit_nss, yield_to_maturity  # noqa: E402
from rates import (  # noqa: E402
    ZeroCurve,
    bond_price,
    bootstrap,
    check_no_arbitrage,
    dv01,
    key_rate_dv01,
    key_rate_hedge,
    par_swap_rate,
    swap_value,
)

TENOR_COLS = [
    ("1 Yr", 1.0),
    ("2 Yr", 2.0),
    ("3 Yr", 3.0),
    ("5 Yr", 5.0),
    ("7 Yr", 7.0),
    ("10 Yr", 10.0),
    ("20 Yr", 20.0),
    ("30 Yr", 30.0),
]
KEY_TENORS = [3.0, 7.0, 10.0]
BONDS = [(50_000_000.0, 0.045, 3.0), (80_000_000.0, 0.045, 7.0), (70_000_000.0, 0.045, 10.0)]


def fetch_ust(cache_dir: pathlib.Path, year: int) -> list[tuple[str, list[float]]]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    f = cache_dir / f"ust_{year}.csv"
    if not f.exists():
        url = (
            f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
            f"daily-treasury-rates.csv/{year}/all?type=daily_treasury_yield_curve"
            f"&field_tdr_date_value={year}&page&_format=csv"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        f.write_bytes(urllib.request.urlopen(req, timeout=20).read())
    rows = list(csv.DictReader(io.StringIO(f.read_text(encoding="utf-8-sig"))))
    out: list[tuple[str, list[float]]] = []
    for r in rows:
        vals: list[float] = []
        ok = True
        for col, _ in TENOR_COLS:
            raw = (r.get(col) or "").strip()
            if not raw:
                ok = False
                break
            vals.append(float(raw) / 100.0)
        if ok:
            out.append((r["Date"], vals))
    return out


def main() -> None:
    cache_dir = pathlib.Path(sys.argv[1])
    split = sys.argv[2]
    assert split in ("building", "held")
    year = 2024 if split == "building" else 2025

    days = fetch_ust(cache_dir, year)
    tenors = [t for _, t in TENOR_COLS]
    t_arr = np.array(tenors, dtype=float)
    print(f"Split={split} (US Treasury {year}): {len(days)} trading days across {tenors}")

    max_par_err = 0.0
    max_ytm_err = 0.0
    max_krd_rel_err = 0.0
    reduction_ge_90 = 0
    min_reduction = 1.0
    arb_days = 0
    ns_rmses: list[float] = []
    nss_rmses: list[float] = []
    nss_beats = 0

    scenarios = [
        lambda t: 0.01 * (t - 1.0) / 9.0,
        lambda t: -0.01 * (t - 1.0) / 9.0,
        lambda t: 0.005 - 0.01 * (t - 1.0) / 9.0,
    ]

    t0 = time.perf_counter()
    for _dt_str, pars in days:
        curve = bootstrap(pars, tenors=tenors, freq=2)
        for y, t in zip(pars, tenors):
            p = bond_price(curve, y, t, freq=2)
            max_par_err = max(max_par_err, abs(p - 100.0))
            ytm = yield_to_maturity(p, y, t, freq=2)
            max_ytm_err = max(max_ytm_err, abs(ytm - y))

        if check_no_arbitrage(curve):
            arb_days += 1

        def port_val(c: ZeroCurve) -> float:
            return sum(bond_price(c, cp, m, face=1.0, freq=2) * f for f, cp, m in BONDS)

        par_d = dv01(port_val, curve)
        krds = key_rate_dv01(port_val, curve, KEY_TENORS)
        max_krd_rel_err = max(max_krd_rel_err, abs(sum(krds.values()) - par_d) / abs(par_d))

        r7 = par_swap_rate(curve, 7.0, freq=2)

        def _swap7(c: ZeroCurve, rate: float = r7) -> float:
            return swap_value(c, rate, 7.0, 1.0, freq=2)

        n7 = -par_d / dv01(_swap7, curve)
        kr_n = key_rate_hedge(port_val, curve, KEY_TENORS, freq=2)
        kr_r = {k: par_swap_rate(curve, k, freq=2) for k in KEY_TENORS}

        base = port_val(curve)
        worst_single = 0.0
        worst_kr = 0.0
        for sfn in scenarios:
            sc = curve.shifted(sfn)
            dp = port_val(sc) - base
            worst_single = max(worst_single, abs(dp + swap_value(sc, r7, 7.0, n7, freq=2)))
            worst_kr = max(worst_kr, abs(dp + sum(swap_value(sc, kr_r[k], k, kr_n[k], freq=2) for k in KEY_TENORS)))
        red = 1.0 - (worst_kr / max(worst_single, 1e-9))
        min_reduction = min(min_reduction, red)
        if red >= 0.90:
            reduction_ge_90 += 1

    t_core = time.perf_counter() - t0

    # Fit Nelson-Siegel vs NSS across all trading days
    t1 = time.perf_counter()
    for _dt_str, pars in days:
        curve = bootstrap(pars, tenors=tenors, freq=2)
        z_at_t = np.asarray(curve.zero(t_arr), dtype=float)
        _, r_ns = fit_nelson_siegel(t_arr, z_at_t)
        _, r_nss = fit_nss(t_arr, z_at_t)
        ns_rmses.append(r_ns)
        nss_rmses.append(r_nss)
        if r_nss <= r_ns + 1e-9:
            nss_beats += 1
    t_fit = time.perf_counter() - t1

    print(f"MARK 1 (semi-annual reprice & YTM, {len(days)} days): max_par_err={max_par_err:.2e}, max_ytm_err={max_ytm_err:.2e}")
    print(
        f"MARK 2 (KRD & key-rate hedge): max_krd_rel_err={max_krd_rel_err:.2e}, "
        f"reduction>=90%={reduction_ge_90}/{len(days)} (min_reduction={100*min_reduction:.1f}%)"
    )
    print(
        f"MARK 3 (NS vs NSS on 1y-30y): median_NS={float(np.median(ns_rmses)):.2f}bp -> "
        f"median_NSS={float(np.median(nss_rmses)):.2f}bp | NSS<=NS={nss_beats}/{len(days)} ({100*nss_beats/len(days):.1f}%)"
    )
    print(f"MARK 4 (no-arbitrage check): real days with negative forwards={arb_days}/{len(days)}")
    print(f"MARK 5 (speed, {len(days)} days): bootstrap+price+KRD+hedge={t_core:.3f}s, NS+NSS fits={t_fit:.3f}s")


if __name__ == "__main__":
    main()
