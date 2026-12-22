"""Adversarial curve-bootstrap, maturity-bounds, and convexity canary tests for sa-rates-toolkit."""

from __future__ import annotations

import unittest

import numpy as np

from rates import ZeroCurve, bond_price, bootstrap, cash_flows, convexity, modified_duration


class MessyScaleCanaries(unittest.TestCase):
    def test_curve_and_bootstrap_reject_corrupt_inputs(self) -> None:
        with self.assertRaisesRegex(ValueError, "non-empty"):
            bootstrap([])
        with self.assertRaisesRegex(ValueError, "finite"):
            bootstrap([0.08, float("nan")])
        with self.assertRaisesRegex(ValueError, "non-positive discount factor"):
            bootstrap([0.05, 1.20])

        with self.assertRaisesRegex(ValueError, "unique"):
            ZeroCurve(np.array([1.0, 1.0]), np.array([0.08, 0.09]))
        with self.assertRaisesRegex(ValueError, "> -1.0"):
            ZeroCurve(np.array([1.0, 2.0]), np.array([-1.0, 0.08]))

        with self.assertRaisesRegex(ValueError, "maturity"):
            cash_flows(0.08, maturity=0.0)

    def test_unsorted_tenors_sorted_and_forward_and_convexity_consistent(self) -> None:
        c = ZeroCurve(np.array([5.0, 1.0, 2.0]), np.array([0.10, 0.08, 0.09]))
        self.assertEqual(list(c.tenors), [1.0, 2.0, 5.0])
        fwd = c.forward(1.0, 2.0)
        self.assertAlmostEqual(fwd, (1.09 ** 2 / 1.08) - 1.0, places=6)

        flat = bootstrap([0.09] * 10)
        dur = modified_duration(flat, 0.09, 10)
        conv = convexity(flat, 0.09, 10)
        self.assertGreater(dur, 5.0)
        self.assertGreater(conv, 30.0)
        self.assertAlmostEqual(bond_price(flat, 0.09, 10), 100.0, places=9)


if __name__ == "__main__":
    unittest.main()
