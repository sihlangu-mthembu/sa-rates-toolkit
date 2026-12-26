"""Production-grade tests for semi-annual SA/US bootstrapping, key-rate hedging, NSS fit, arbitrage checks, and implied repo."""

from __future__ import annotations

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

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
from us_markets import cheapest_to_deliver, implied_repo_rate  # noqa: E402


class ProductionUpgradesTests(unittest.TestCase):
    def test_semiannual_irregular_tenors_reprice_exact_par_and_ytm_roundtrip(self) -> None:
        tenors = [1.0, 2.0, 3.0, 5.0, 7.0, 10.0, 20.0, 30.0]
        pars = [0.048, 0.045, 0.043, 0.042, 0.043, 0.044, 0.047, 0.046]
        curve = bootstrap(pars, tenors=tenors, freq=2)
        self.assertEqual(curve.freq, 2)
        for t, y in zip(tenors, pars):
            p = bond_price(curve, y, t, freq=2)
            self.assertAlmostEqual(p, 100.0, places=9)
            ytm = yield_to_maturity(p, y, t, freq=2)
            self.assertAlmostEqual(ytm, y, places=9)

        # Off-par 6.5y semi-annual bond round-trip
        p_off = bond_price(curve, 0.055, 6.5, freq=2)
        y_off = yield_to_maturity(p_off, 0.055, 6.5, freq=2)
        # Reprice using flat semi-annual curve at y_off
        flat = ZeroCurve(np.array([1.0, 10.0]), np.array([y_off, y_off]), freq=2)
        self.assertAlmostEqual(bond_price(flat, 0.055, 6.5, freq=2), p_off, places=9)

        with self.assertRaisesRegex(ValueError, "positive"):
            yield_to_maturity(-10.0, 0.05, 5.0, freq=2)

    def test_key_rate_dv01_sums_to_parallel_and_cuts_curve_risk_over_90_percent(self) -> None:
        pars = [0.075, 0.078, 0.081, 0.084, 0.087, 0.090, 0.093, 0.095, 0.097, 0.099]
        curve = bootstrap(pars, freq=2)
        bonds = [(50_000_000.0, 0.08, 3.0), (80_000_000.0, 0.09, 7.0), (70_000_000.0, 0.10, 10.0)]

        def port_val(c: ZeroCurve) -> float:
            return sum(bond_price(c, cp, m, face=1.0) * f for f, cp, m in bonds)

        keys = [3.0, 7.0, 10.0]
        par_d = dv01(port_val, curve)
        krds = key_rate_dv01(port_val, curve, keys)
        self.assertAlmostEqual(sum(krds.values()), par_d, delta=abs(par_d) * 1e-4)

        # Single 7y hedge vs 3y/7y/10y key-rate hedge on bear steepener & twist
        r7 = par_swap_rate(curve, 7.0)
        n7 = -par_d / dv01(lambda c: swap_value(c, r7, 7.0, 1.0), curve)
        kr_n = key_rate_hedge(port_val, curve, keys)
        kr_r = {k: par_swap_rate(curve, k) for k in keys}

        base = port_val(curve)
        for shift in (lambda t: 0.01 * (t - 1.0) / 9.0, lambda t: 0.005 - 0.01 * (t - 1.0) / 9.0):
            shifted = curve.shifted(shift)
            dp = port_val(shifted) - base
            res_single = abs(dp + swap_value(shifted, r7, 7.0, n7))
            res_kr = abs(dp + sum(swap_value(shifted, kr_r[k], k, kr_n[k]) for k in keys))
            self.assertLess(res_kr, 30_000.0)
            self.assertLess(res_kr, res_single * 0.10)

    def test_nss_beats_ns_on_humped_curve_and_negative_forward_caught(self) -> None:
        tenors = np.array([1.0, 2.0, 3.0, 5.0, 7.0, 10.0, 20.0, 30.0])
        # Realistic inverted front + 20y hump curve
        zeros = np.array([0.049, 0.044, 0.042, 0.041, 0.042, 0.043, 0.0465, 0.0445])
        _, rmse_ns = fit_nelson_siegel(tenors, zeros)
        _, rmse_nss = fit_nss(tenors, zeros)
        self.assertLess(rmse_nss, rmse_ns * 0.6)
        self.assertLess(rmse_nss, 3.0)

        clean = bootstrap([0.04, 0.045, 0.05, 0.055], freq=2)
        self.assertEqual(check_no_arbitrage(clean), [])

        # Plant a sharp drop so DF(5) > DF(4) (negative implied forward between 4y and 5y)
        bad = ZeroCurve(np.array([1.0, 2.0, 3.0, 4.0, 5.0]), np.array([0.08, 0.08, 0.08, 0.08, 0.05]))
        viols = check_no_arbitrage(bad)
        self.assertEqual(len(viols), 1)
        self.assertEqual((viols[0][0], viols[0][1]), (4.0, 5.0))
        self.assertLess(viols[0][2], 0.0)

    def test_implied_repo_rate_exact_and_ctd_column(self) -> None:
        irr = implied_repo_rate(100.10, 110.50, 0.8920, days_to_delivery=90)
        expected = ((110.50 * 0.8920 / 100.10) - 1.0) * (360.0 / 90.0)
        self.assertAlmostEqual(irr, expected, places=12)
        df = cheapest_to_deliver(days_to_delivery=90)
        self.assertIn("implied_repo", df.columns)
        with self.assertRaisesRegex(ValueError, "positive"):
            implied_repo_rate(100.0, 110.0, 0.9, days_to_delivery=0)


if __name__ == "__main__":
    unittest.main()
