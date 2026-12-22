"""Core rates maths with NumPy: zero-curve bootstrap, discounting, bond and swap pricing, DV01.

Simplifications (stated so they can be discussed, not hidden):
- annual coupons and annual swap payments (SA government bonds actually pay semi-annually);
- one curve for discounting and forecasting (single-curve), with the floating leg modelled as
  compounded overnight ZARONIA, so a floating leg is worth 1 - DF(T) per unit notional;
- linear interpolation of zero rates, annual compounding.
"""

from collections.abc import Callable

import numpy as np


class ZeroCurve:
    def __init__(self, tenors: np.ndarray, zero_rates: np.ndarray) -> None:
        t = np.asarray(tenors, dtype=float)
        z = np.asarray(zero_rates, dtype=float)
        if t.ndim != 1 or z.ndim != 1 or len(t) == 0 or len(t) != len(z):
            raise ValueError("tenors and zero_rates must be non-empty 1D arrays of equal length")
        if not (np.all(np.isfinite(t)) and np.all(np.isfinite(z))):
            raise ValueError("tenors and zero_rates must be finite")
        if np.any(t <= 0):
            raise ValueError("tenors must be strictly positive")
        if len(np.unique(t)) != len(t):
            raise ValueError("tenors must be unique")
        if np.any(z <= -1.0):
            raise ValueError("zero_rates must be > -1.0")
        order = np.argsort(t)
        self.tenors = t[order]
        self.zeros = z[order]

    def zero(self, t: np.ndarray | float) -> np.ndarray | float:
        """Linearly interpolated zero rate; flat beyond the ends. Accepts scalars or arrays."""
        return np.interp(t, self.tenors, self.zeros)

    def df(self, t: np.ndarray | float | int) -> np.ndarray | float:
        t = np.asarray(t, dtype=float)
        if np.any(t < 0):
            raise ValueError("discount factor tenor t must be non-negative")
        return (1 + self.zero(t)) ** -t

    def forward(self, t1: float, t2: float) -> float:
        """Implied annualised forward rate between t1 and t2 (t2 > t1 >= 0)."""
        if t1 < 0 or t2 <= t1:
            raise ValueError(f"forward requires 0 <= t1 < t2, got t1={t1}, t2={t2}")
        df1 = 1.0 if t1 == 0 else float(self.df(t1))
        df2 = float(self.df(t2))
        return float((df1 / df2) ** (1.0 / (t2 - t1)) - 1.0)

    def shifted(self, shift_fn: Callable) -> "ZeroCurve":
        """New curve with zero rates moved by shift_fn(tenors) in decimal (0.01 = 100bp)."""
        return ZeroCurve(self.tenors, self.zeros + shift_fn(self.tenors))


def bootstrap(par_yields: list[float]) -> ZeroCurve:
    """Annual par yields at tenors 1..N (array-like) -> ZeroCurve.

    A par bond prices at 1: c * sum(DF_1..DF_n) + DF_n = 1, so
    DF_n = (1 - c * sum(DF_1..DF_{n-1})) / (1 + c).
    """
    c = np.asarray(par_yields, dtype=float)
    if c.ndim != 1 or len(c) == 0:
        raise ValueError("par_yields must be a non-empty 1D sequence")
    if not np.all(np.isfinite(c)) or np.any(c <= -1.0):
        raise ValueError("par_yields must be finite and > -1.0")
    dfs = np.empty_like(c)
    for i, ci in enumerate(c):
        dfs[i] = (1 - ci * dfs[:i].sum()) / (1 + ci)
        if dfs[i] <= 0:
            raise ValueError(f"non-positive discount factor {dfs[i]:.6g} at tenor {i + 1}")
    tenors = np.arange(1, len(c) + 1, dtype=float)
    return ZeroCurve(tenors, dfs ** (-1 / tenors) - 1)


def cash_flows(coupon: float, maturity: float, face: float = 100.0, first: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """Times and amounts of an annual-coupon bond's remaining cash flows."""
    if maturity < first or maturity <= 0 or first <= 0:
        raise ValueError(f"invalid maturity={maturity} / first={first}")
    if face <= 0 or not np.isfinite(coupon) or not np.isfinite(face):
        raise ValueError("face must be positive and finite; coupon must be finite")
    times = np.arange(first, maturity + 1e-9, 1.0)
    amounts = np.full(times.shape, face * coupon)
    amounts[-1] += face
    return times, amounts


def bond_price(curve: ZeroCurve, coupon: float, maturity: float, face: float = 100.0) -> float:
    times, amounts = cash_flows(coupon, maturity, face)
    return float(np.sum(amounts * curve.df(times)))


def annuity(curve: ZeroCurve, maturity: int) -> float:
    if maturity < 1:
        raise ValueError(f"maturity must be >= 1, got {maturity}")
    return float(np.sum(curve.df(np.arange(1, maturity + 1))))


def par_swap_rate(curve: ZeroCurve, maturity: int) -> float:
    return (1 - float(curve.df(maturity))) / annuity(curve, maturity)


def swap_value(curve: ZeroCurve, fixed_rate: float, maturity: int, notional: float, pay_fixed: bool = True) -> float:
    """Value of a fixed vs compounded-overnight swap. A payer swap gains when rates rise."""
    value = ((1 - float(curve.df(maturity))) - fixed_rate * annuity(curve, maturity)) * notional
    return value if pay_fixed else -value


def dv01(value_fn: Callable, curve: ZeroCurve) -> float:
    """Value change for a +1bp parallel move (central difference). Gains are positive."""
    up = value_fn(curve.shifted(lambda t: np.full_like(t, 0.0001)))
    down = value_fn(curve.shifted(lambda t: np.full_like(t, -0.0001)))
    return (up - down) / 2


def modified_duration(curve: ZeroCurve, coupon: float, maturity: int) -> float:
    price = bond_price(curve, coupon, maturity)
    if price <= 0:
        raise ValueError(f"bond price must be positive, got {price}")
    return -dv01(lambda c: bond_price(c, coupon, maturity), curve) / price / 0.0001


def convexity(curve: ZeroCurve, coupon: float, maturity: int, face: float = 100.0) -> float:
    """Effective convexity via +/- 1bp parallel curve bumps."""
    p0 = bond_price(curve, coupon, maturity, face)
    if p0 <= 0:
        raise ValueError(f"bond price must be positive, got {p0}")
    dy = 0.0001
    p_up = bond_price(curve.shifted(lambda t: np.full_like(t, dy)), coupon, maturity, face)
    p_dn = bond_price(curve.shifted(lambda t: np.full_like(t, -dy)), coupon, maturity, face)
    return float((p_up + p_dn - 2.0 * p0) / (p0 * dy * dy))
