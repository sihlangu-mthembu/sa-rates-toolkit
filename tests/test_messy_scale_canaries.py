"""Adversarial curve-bootstrap, maturity-bounds, and convexity canary tests for sa-rates-toolkit."""

from __future__ import annotations

import numpy as np
import pytest

from rates import ZeroCurve, bond_price, bootstrap, cash_flows, convexity, modified_duration


def test_curve_and_bootstrap_reject_corrupt_inputs():
    with pytest.raises(ValueError, match="non-empty"):
        bootstrap([])
    with pytest.raises(ValueError, match="finite"):
        bootstrap([0.08, float("nan")])
    with pytest.raises(ValueError, match="non-positive discount factor"):
        bootstrap([0.05, 1.20])

    with pytest.raises(ValueError, match="unique"):
        ZeroCurve(np.array([1.0, 1.0]), np.array([0.08, 0.09]))
    with pytest.raises(ValueError, match="> -1.0"):
        ZeroCurve(np.array([1.0, 2.0]), np.array([-1.0, 0.08]))

    with pytest.raises(ValueError, match="maturity"):
        cash_flows(0.08, maturity=0.0)


def test_unsorted_tenors_sorted_and_forward_and_convexity_consistent():
    c = ZeroCurve(np.array([5.0, 1.0, 2.0]), np.array([0.10, 0.08, 0.09]))
    assert list(c.tenors) == [1.0, 2.0, 5.0]
    fwd = c.forward(1.0, 2.0)
    # (1.09^2 / 1.08) - 1 = 0.10009259...
    assert fwd == pytest.approx((1.09 ** 2 / 1.08) - 1.0, rel=1e-6)

    flat = bootstrap([0.09] * 10)
    dur = modified_duration(flat, 0.09, 10)
    conv = convexity(flat, 0.09, 10)
    assert dur > 5.0
    assert conv > 30.0
    assert bond_price(flat, 0.09, 10) == pytest.approx(100.0, abs=1e-9)
