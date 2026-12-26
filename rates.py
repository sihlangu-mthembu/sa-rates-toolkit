"""Core rates maths with NumPy: zero-curve bootstrap, discounting, bond and swap pricing, DV01, and key-rate hedging.

Supports both annual (freq=1) and semi-annual (freq=2, South African and US government bond convention)
bootstrapping on uniform or irregular published par-yield tenors, plus Ho (1992) triangular key-rate DV01s,
multi-tenor key-rate swap hedging, and negative-forward arbitrage checks.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np


class ZeroCurve:
    def __init__(self, tenors: np.ndarray, zero_rates: np.ndarray, freq: int = 1) -> None:
        t = np.asarray(tenors, dtype=float)
        z = np.asarray(zero_rates, dtype=float)
        if freq not in (1, 2, 4):
            raise ValueError(f"freq must be 1, 2, or 4, got {freq}")
        if t.ndim != 1 or z.ndim != 1 or len(t) == 0 or len(t) != len(z):
            raise ValueError("tenors and zero_rates must be non-empty 1D arrays of equal length")
        if not (np.all(np.isfinite(t)) and np.all(np.isfinite(z))):
            raise ValueError("tenors and zero_rates must be finite")
        if np.any(t <= 0):
            raise ValueError("tenors must be strictly positive")
        if len(np.unique(t)) != len(t):
            raise ValueError("tenors must be unique")
        if np.any(z <= -float(freq)):
            raise ValueError(f"zero_rates must be > {-float(freq)}")
        order = np.argsort(t)
        self.tenors: np.ndarray = t[order]
        self.zeros: np.ndarray = z[order]
        self.freq: int = freq

    def zero(self, t: np.ndarray | float) -> np.ndarray | float:
        """Linearly interpolated zero rate; flat beyond the ends. Accepts scalars or arrays."""
        return np.interp(t, self.tenors, self.zeros)

    def df(self, t: np.ndarray | float | int) -> np.ndarray | float:
        t_arr = np.asarray(t, dtype=float)
        if np.any(t_arr < 0):
            raise ValueError("discount factor tenor t must be non-negative")
        return (1.0 + self.zero(t_arr) / self.freq) ** (-self.freq * t_arr)

    def forward(self, t1: float, t2: float) -> float:
        """Implied annualised forward rate between t1 and t2 (t2 > t1 >= 0) in the curve's compounding convention."""
        if t1 < 0 or t2 <= t1:
            raise ValueError(f"forward requires 0 <= t1 < t2, got t1={t1}, t2={t2}")
        df1 = 1.0 if t1 == 0 else float(self.df(t1))
        df2 = float(self.df(t2))
        return float(self.freq * ((df1 / df2) ** (1.0 / (self.freq * (t2 - t1))) - 1.0))

    def shifted(self, shift_fn: Callable[[np.ndarray], np.ndarray]) -> ZeroCurve:
        """New curve with zero rates moved by shift_fn(tenors) in decimal (0.01 = 100bp)."""
        new_z = self.zeros + shift_fn(self.tenors)
        if not np.all(np.isfinite(new_z)) or np.any(new_z <= -float(self.freq)):
            raise ValueError(f"shifted zero_rates must be finite and > {-float(self.freq)}")
        c = ZeroCurve.__new__(ZeroCurve)
        c.tenors = self.tenors
        c.zeros = new_z
        c.freq = self.freq
        return c


def bootstrap(
    par_yields: Sequence[float] | np.ndarray,
    tenors: Sequence[float] | np.ndarray | None = None,
    freq: int = 1,
) -> ZeroCurve:
    """Par yields -> ZeroCurve (supports freq=1 annual or freq=2 semi-annual, uniform or irregular tenors).

    A par bond with coupon c paid freq times/year prices at 1:
    (c / freq) * sum(DF_1..DF_n) + DF_n = 1  =>  DF_n = (1 - (c / freq) * sum(DF_1..DF_{n-1})) / (1 + c / freq).
    """
    if freq not in (1, 2, 4):
        raise ValueError(f"freq must be 1, 2, or 4, got {freq}")
    c = np.asarray(par_yields, dtype=float)
    if c.ndim != 1 or len(c) == 0:
        raise ValueError("par_yields must be a non-empty 1D sequence")
    if not np.all(np.isfinite(c)) or np.any(c <= -float(freq)):
        raise ValueError(f"par_yields must be finite and > {-float(freq)}")

    if tenors is None:
        t_in = np.arange(1, len(c) + 1, dtype=float)
    else:
        t_in = np.asarray(tenors, dtype=float)
        if t_in.ndim != 1 or len(t_in) != len(c):
            raise ValueError("tenors must be a 1D sequence with the same length as par_yields")
        if not np.all(np.isfinite(t_in)) or np.any(t_in <= 0):
            raise ValueError("tenors must be finite and strictly positive")
        if len(np.unique(t_in)) != len(t_in):
            raise ValueError("tenors must be unique")
        order = np.argsort(t_in)
        t_in = t_in[order]
        c = c[order]

    max_periods = int(round(float(t_in[-1]) * freq))
    if max_periods < 1:
        raise ValueError("maximum tenor must cover at least one coupon period")
    grid = np.arange(1, max_periods + 1, dtype=float) / freq
    c_grid = c if (tenors is None and freq == 1) else np.interp(grid, t_in, c)

    dfs = np.empty(max_periods, dtype=float)
    cum_df = 0.0
    for i in range(max_periods):
        cpn = float(c_grid[i]) / freq
        df_i = (1.0 - cpn * cum_df) / (1.0 + cpn)
        if df_i <= 0:
            raise ValueError(f"non-positive discount factor {df_i:.6g} at tenor {grid[i]:g}")
        dfs[i] = df_i
        cum_df += df_i

    zeros = freq * (dfs ** (-1.0 / (freq * grid)) - 1.0)
    return ZeroCurve(grid, zeros, freq=freq)


def check_no_arbitrage(curve: ZeroCurve) -> list[tuple[float, float, float]]:
    """Return every adjacent tenor interval (t1, t2, fwd) with a negative implied forward rate."""
    violations: list[tuple[float, float, float]] = []
    prev_t = 0.0
    for t in curve.tenors:
        t_f = float(t)
        fwd = curve.forward(prev_t, t_f)
        if fwd < -1e-12:
            violations.append((prev_t, t_f, fwd))
        prev_t = t_f
    return violations


def cash_flows(
    coupon: float,
    maturity: float,
    face: float = 100.0,
    first: float | None = None,
    freq: int = 1,
) -> tuple[np.ndarray, np.ndarray]:
    """Times and amounts of a fixed-coupon bond's remaining cash flows."""
    if freq not in (1, 2, 4):
        raise ValueError(f"freq must be 1, 2, or 4, got {freq}")
    step = 1.0 / freq
    first_t = step if first is None else float(first)
    if maturity < first_t - 1e-9 or maturity <= 0 or first_t <= 0:
        raise ValueError(f"invalid maturity={maturity} / first={first_t}")
    if face <= 0 or not np.isfinite(coupon) or not np.isfinite(face):
        raise ValueError("face must be positive and finite; coupon must be finite")
    times = np.arange(first_t, maturity + 1e-9, step)
    amounts = np.full(times.shape, face * coupon / freq)
    amounts[-1] += face
    return times, amounts


def bond_price(
    curve: ZeroCurve,
    coupon: float,
    maturity: float,
    face: float = 100.0,
    freq: int | None = None,
) -> float:
    f = curve.freq if freq is None else freq
    times, amounts = cash_flows(coupon, maturity, face, freq=f)
    return float(np.sum(amounts * curve.df(times)))


def annuity(curve: ZeroCurve, maturity: float, freq: int | None = None) -> float:
    f = curve.freq if freq is None else freq
    periods = int(round(maturity * f))
    if periods < 1:
        raise ValueError(f"maturity must be >= {1 / f}, got {maturity}")
    times = np.arange(1, periods + 1, dtype=float) / f
    return float(np.sum(curve.df(times)) / f)


def par_swap_rate(curve: ZeroCurve, maturity: float, freq: int | None = None) -> float:
    f = curve.freq if freq is None else freq
    return (1.0 - float(curve.df(maturity))) / annuity(curve, maturity, freq=f)


def swap_value(
    curve: ZeroCurve,
    fixed_rate: float,
    maturity: float,
    notional: float,
    pay_fixed: bool = True,
    freq: int | None = None,
) -> float:
    """Value of a fixed vs compounded-overnight swap. A payer swap gains when rates rise."""
    f = curve.freq if freq is None else freq
    value = ((1.0 - float(curve.df(maturity))) - fixed_rate * annuity(curve, maturity, freq=f)) * notional
    return value if pay_fixed else -value


def dv01(value_fn: Callable[[ZeroCurve], float], curve: ZeroCurve) -> float:
    """Value change for a +1bp parallel move (central difference). Gains are positive."""
    up = value_fn(curve.shifted(lambda t: np.full_like(t, 0.0001)))
    down = value_fn(curve.shifted(lambda t: np.full_like(t, -0.0001)))
    return (up - down) / 2.0


def _tent_shift(tenors: np.ndarray, keys: np.ndarray, idx: int, bump: float) -> np.ndarray:
    """Ho (1992) triangular tent shift of size `bump` centred at keys[idx]; tents sum identically to `bump`."""
    n = len(keys)
    if n == 1:
        return np.full_like(tenors, bump)
    w = np.zeros_like(tenors, dtype=float)
    k = keys[idx]
    if idx == 0:
        k_next = keys[1]
        w = np.where(tenors <= k, 1.0, np.where(tenors < k_next, (k_next - tenors) / (k_next - k), 0.0))
    elif idx == n - 1:
        k_prev = keys[n - 2]
        w = np.where(tenors >= k, 1.0, np.where(tenors > k_prev, (tenors - k_prev) / (k - k_prev), 0.0))
    else:
        k_prev, k_next = keys[idx - 1], keys[idx + 1]
        left = np.where((tenors > k_prev) & (tenors <= k), (tenors - k_prev) / (k - k_prev), 0.0)
        right = np.where((tenors > k) & (tenors < k_next), (k_next - tenors) / (k_next - k), 0.0)
        w = left + right
    return w * bump


def key_rate_dv01(
    value_fn: Callable[[ZeroCurve], float],
    curve: ZeroCurve,
    key_tenors: Sequence[float],
) -> dict[float, float]:
    """Key-rate DV01 at each key tenor via +/- 1bp triangular tent bumps. Sum equals parallel DV01."""
    keys = np.asarray(sorted(float(k) for k in key_tenors), dtype=float)
    if len(keys) == 0 or len(np.unique(keys)) != len(keys) or np.any(keys <= 0):
        raise ValueError("key_tenors must be non-empty unique positive tenors")
    out: dict[float, float] = {}
    for idx, k in enumerate(keys):
        def _up(t: np.ndarray, i: int = idx) -> np.ndarray:
            return _tent_shift(t, keys, i, 0.0001)

        def _dn(t: np.ndarray, i: int = idx) -> np.ndarray:
            return _tent_shift(t, keys, i, -0.0001)

        up = value_fn(curve.shifted(_up))
        down = value_fn(curve.shifted(_dn))
        out[float(k)] = (up - down) / 2.0
    return out


def key_rate_hedge(
    portfolio_fn: Callable[[ZeroCurve], float],
    curve: ZeroCurve,
    hedge_tenors: Sequence[float],
    freq: int | None = None,
) -> dict[float, float]:
    """Solve for payer-swap notionals at each hedge tenor so net key-rate DV01 is zero at every tenor."""
    f = curve.freq if freq is None else freq
    keys = sorted(float(k) for k in hedge_tenors)
    port_krd = key_rate_dv01(portfolio_fn, curve, keys)
    b = np.array([port_krd[k] for k in keys], dtype=float)
    n = len(keys)
    jac = np.empty((n, n), dtype=float)
    for j, tenor in enumerate(keys):
        rate = par_swap_rate(curve, tenor, freq=f)

        def _unit_swap(c: ZeroCurve, r: float = rate, m: float = tenor) -> float:
            return swap_value(c, r, m, 1.0, pay_fixed=True, freq=f)

        swap_krd = key_rate_dv01(_unit_swap, curve, keys)
        for i, k in enumerate(keys):
            jac[i, j] = swap_krd[k]
    notionals = np.linalg.solve(jac, -b)
    return {k: float(notionals[i]) for i, k in enumerate(keys)}


def modified_duration(curve: ZeroCurve, coupon: float, maturity: float, freq: int | None = None) -> float:
    f = curve.freq if freq is None else freq
    price = bond_price(curve, coupon, maturity, freq=f)
    if price <= 0:
        raise ValueError(f"bond price must be positive, got {price}")
    return -dv01(lambda c: bond_price(c, coupon, maturity, freq=f), curve) / price / 0.0001


def convexity(
    curve: ZeroCurve,
    coupon: float,
    maturity: float,
    face: float = 100.0,
    freq: int | None = None,
) -> float:
    """Effective convexity via +/- 1bp parallel curve bumps."""
    f = curve.freq if freq is None else freq
    p0 = bond_price(curve, coupon, maturity, face, freq=f)
    if p0 <= 0:
        raise ValueError(f"bond price must be positive, got {p0}")
    dy = 0.0001
    p_up = bond_price(curve.shifted(lambda t: np.full_like(t, dy)), coupon, maturity, face, freq=f)
    p_dn = bond_price(curve.shifted(lambda t: np.full_like(t, -dy)), coupon, maturity, face, freq=f)
    return float((p_up + p_dn - 2.0 * p0) / (p0 * dy * dy))
