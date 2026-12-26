"""Analytics with SciPy and pandas: Nelson-Siegel & Svensson fits, yield to maturity, carry and roll-down."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from scipy.optimize import brentq, least_squares

from rates import ZeroCurve, bond_price, cash_flows


def nelson_siegel(t: np.ndarray, beta0: float, beta1: float, beta2: float, tau: float) -> np.ndarray:
    """Nelson-Siegel zero rate: level (beta0), slope (beta1) and curvature (beta2)."""
    t_arr = np.asarray(t, dtype=float)
    x = t_arr / tau
    loading = (1.0 - np.exp(-x)) / x
    return beta0 + beta1 * loading + beta2 * (loading - np.exp(-x))


def nelson_siegel_svensson(
    t: np.ndarray,
    beta0: float,
    beta1: float,
    beta2: float,
    beta3: float,
    tau1: float,
    tau2: float,
) -> np.ndarray:
    """6-parameter Nelson-Siegel-Svensson zero rate (adds second curvature hump beta3, tau2)."""
    t_arr = np.asarray(t, dtype=float)
    base = nelson_siegel(t_arr, beta0, beta1, beta2, tau1)
    x2 = t_arr / tau2
    loading2 = (1.0 - np.exp(-x2)) / x2
    return base + beta3 * (loading2 - np.exp(-x2))


def fit_nelson_siegel(tenors: np.ndarray, zeros: np.ndarray) -> tuple[dict[str, float], float]:
    """Variable-projection + least-squares fit of the four Nelson-Siegel parameters. Returns (params, rmse_bp)."""
    t = np.asarray(tenors, dtype=float)
    z = np.asarray(zeros, dtype=float)

    best_init = np.array([float(z[-1]), float(z[0] - z[-1]), 0.0, 2.0], dtype=float)
    best_sse = float("inf")
    ones = np.ones_like(t)
    for tau0 in (0.4, 0.8, 1.5, 3.0, 6.0, 12.0):
        x = t / tau0
        em = np.exp(-x)
        l1 = (1.0 - em) / x
        mat = np.column_stack([ones, l1, l1 - em])
        coef, *_ = np.linalg.lstsq(mat, z, rcond=None)
        if np.any(np.abs(coef) > 0.99):
            continue
        err = mat @ coef - z
        sse = float(np.dot(err, err))
        if sse < best_sse:
            best_sse = sse
            best_init = np.array([coef[0], coef[1], coef[2], tau0], dtype=float)

    def residuals(p: np.ndarray) -> np.ndarray:
        return nelson_siegel(t, float(p[0]), float(p[1]), float(p[2]), float(p[3])) - z

    fit = least_squares(
        residuals,
        x0=np.clip(best_init, [-0.99, -0.99, -0.99, 0.06], [0.99, 0.99, 0.99, 29.9]),
        bounds=([-1.0, -1.0, -1.0, 0.05], [1.0, 1.0, 1.0, 30.0]),
    )
    rmse_bp = float(np.sqrt(np.mean(fit.fun ** 2)) * 1e4)
    keys = ["beta0 (level)", "beta1 (slope)", "beta2 (curvature)", "tau"]
    return {k: float(v) for k, v in zip(keys, fit.x)}, rmse_bp


def fit_nss(tenors: np.ndarray, zeros: np.ndarray) -> tuple[dict[str, float], float]:
    """Least-squares fit of the 6-parameter Nelson-Siegel-Svensson model using variable-projection initialisation."""
    t = np.asarray(tenors, dtype=float)
    z = np.asarray(zeros, dtype=float)
    ns_params, ns_rmse = fit_nelson_siegel(t, z)
    b0 = ns_params["beta0 (level)"]
    b1 = ns_params["beta1 (slope)"]
    b2 = ns_params["beta2 (curvature)"]
    tau1_ns = ns_params["tau"]

    ones = np.ones_like(t)
    grid_t1 = (0.5, 1.5, 3.5, 8.0)
    grid_t2 = (0.3, 1.0, 3.5, 10.0, 20.0)
    best_init = np.array([b0, b1, b2, 0.0, tau1_ns, 3.0], dtype=float)
    best_init_sse = float("inf")
    for t1 in grid_t1:
        x1 = t / t1
        em1 = np.exp(-x1)
        l1 = (1.0 - em1) / x1
        h1 = l1 - em1
        for t2 in grid_t2:
            if abs(t1 - t2) < 0.25:
                continue
            x2 = t / t2
            em2 = np.exp(-x2)
            l2 = (1.0 - em2) / x2
            mat = np.column_stack([ones, l1, h1, l2 - em2])
            coef, *_ = np.linalg.lstsq(mat, z, rcond=None)
            if np.any(np.abs(coef) > 0.99):
                continue
            err = mat @ coef - z
            sse = float(np.dot(err, err))
            if sse < best_init_sse:
                best_init_sse = sse
                best_init = np.array([coef[0], coef[1], coef[2], coef[3], t1, t2], dtype=float)

    def residuals(p: np.ndarray) -> np.ndarray:
        return nelson_siegel_svensson(
            t, float(p[0]), float(p[1]), float(p[2]), float(p[3]), float(p[4]), float(p[5])
        ) - z

    x0_clipped = np.clip(best_init, [-0.99, -0.99, -0.99, -0.99, 0.06, 0.06], [0.99, 0.99, 0.99, 0.99, 29.9, 29.9])
    fit = least_squares(
        residuals,
        x0=x0_clipped,
        bounds=([-1.0, -1.0, -1.0, -1.0, 0.05, 0.05], [1.0, 1.0, 1.0, 1.0, 30.0, 30.0]),
        max_nfev=120,
    )
    rmse_bp = float(np.sqrt(np.mean(fit.fun ** 2)) * 1e4)
    best_x = fit.x if rmse_bp < ns_rmse else np.array([b0, b1, b2, 0.0, tau1_ns, 3.0], dtype=float)
    best_rmse = min(rmse_bp, ns_rmse)
    keys = ["beta0 (level)", "beta1 (slope)", "beta2 (curvature)", "beta3 (curvature2)", "tau1", "tau2"]
    return {k: float(v) for k, v in zip(keys, best_x)}, best_rmse


def yield_to_maturity(
    price: float,
    coupon: float,
    maturity: float,
    face: float = 100.0,
    freq: int = 1,
) -> float:
    """Solve for the single yield (compounded `freq` times/year) that discounts cash flows to `price`."""
    if not np.isfinite(price) or price <= 0:
        raise ValueError(f"price must be finite and positive, got {price}")
    times, amounts = cash_flows(coupon, maturity, face, freq=freq)

    def gap(y: float) -> float:
        return float(np.sum(amounts / (1.0 + y / freq) ** (freq * times))) - price

    lo = -float(freq) * 0.5
    hi = 2.0
    if gap(lo) * gap(hi) > 0:
        raise ValueError(f"could not bracket yield_to_maturity for price={price}, coupon={coupon}, maturity={maturity}")
    return float(brentq(gap, lo, hi, xtol=1e-12))


def carry_rolldown(
    curve: ZeroCurve,
    bonds: list[dict[str, Any]],
    horizon: float = 1.0,
    freq: int | None = None,
) -> pd.DataFrame:
    """One-year return decomposition for each bond if the curve does NOT move.

    carry      = coupon income / price  minus the cost of funding the position at the horizon rate
    roll-down  = price change from the bond ageing by `horizon` along an unchanged curve
    """
    f = curve.freq if freq is None else freq
    funding = float(curve.zero(horizon))
    rows: list[dict[str, Any]] = []
    for b in bonds:
        p0 = bond_price(curve, b["coupon"], b["maturity"], freq=f)
        p1 = bond_price(curve, b["coupon"], b["maturity"] - horizon, freq=f) if b["maturity"] > horizon else 100.0
        coupon_income = 100.0 * b["coupon"] * horizon
        carry = coupon_income / p0 - funding * horizon
        roll = (p1 - p0) / p0
        rows.append({
            "bond": b["name"],
            "price": p0,
            "carry": carry,
            "roll_down": roll,
            "carry_plus_roll": carry + roll,
        })
    return pd.DataFrame(rows).set_index("bond")
