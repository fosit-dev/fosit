"""Per-cell estimation: fit, inference and incremental totals.

METHODOLOGY.md §4 (estimator), §5 (inference), §6 (business metrics, the parts
that don't need spend). The Read module and the power simulation both call
`cell_series`, so planning and reading use exactly the same estimator.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import ascm, conformal
from .panel import Panel

DONOR_MIN_NONZERO_SHARE = 0.5


def fit_error(residuals: np.ndarray, level: float, period: int = 1) -> float:
    """Twin fit error (§4.5): RMSE of the twin's misses, as a share of the typical level.

    period=7 judges the misses on weekly totals (§9.3): residuals are summed over 7-day blocks that end on the last
    day (a partial block at the start is dropped) and compared with 7x the daily level. Day-to-day noise that cancels
    within a week (counting noise for small advertisers, weekday quirks) no longer counts; a twin that drifts does.
    """
    r = np.asarray(residuals, dtype=float)
    if period > 1:
        n = (len(r) // period) * period
        if n == 0:
            return float("inf")
        r = r[len(r) - n:].reshape(-1, period).sum(axis=1)
        level = level * period
    return float(np.sqrt(np.mean(r ** 2)) / level) if level > 0 else float("inf")


@dataclass
class CellSeries:
    """Inputs to the estimator for one cell and one KPI."""

    y1: np.ndarray            # (T,) average across the cell's geos
    Y0: np.ndarray            # (J, T) donor geos
    donors: list[str]
    dropped_donors: list[str]
    n_geos: int
    n_pre: int
    n_post: int
    dates: pd.DatetimeIndex


def screen_donors(panel: Panel, kpi: str, donor_geos, pre_cols: np.ndarray,
                  min_nonzero_share: float = DONOR_MIN_NONZERO_SHARE) -> tuple[list[str], list[str]]:
    """Drop donors with zero KPI on more than half the pre-period days (§3 step 5)."""
    rows = panel.rows(donor_geos)
    nonzero = (panel.kpis[kpi][np.ix_(rows, pre_cols)] != 0).mean(axis=1)
    keep = [g for g, s in zip(donor_geos, nonzero) if s >= min_nonzero_share]
    drop = [g for g, s in zip(donor_geos, nonzero) if s < min_nonzero_share]
    return keep, drop


def at_cell_level(y1: np.ndarray, Y0: np.ndarray, n_pre: int) -> np.ndarray:
    """Donors at the cell's level (§4.6): each donor times the one constant that puts its average over the first n_pre
    days at the cell's. Only those days set the constant, so nothing from the test window enters it. A donor with no
    sales in those days is left as it is, and so is every donor when the cell has none: there is no level to match."""
    m1 = float(y1[:n_pre].mean())
    if m1 <= 0:
        return Y0
    m0 = Y0[:, :n_pre].mean(axis=1, keepdims=True)
    return Y0 * np.where(m0 > 0, m1 / np.where(m0 > 0, m0, 1.0), 1.0)


def cell_series(panel: Panel, kpi: str, cell_geos, donor_geos, pre_cols: np.ndarray, post_cols: np.ndarray,
                min_nonzero_share: float = DONOR_MIN_NONZERO_SHARE, scale_donors: bool = False) -> CellSeries:
    """Assemble y1 / Y0 for the given pre-period and measurement-window column indices.

    scale_donors (§4.6, a plan's method.donor_scale = "cell_level"): each donor is multiplied by a constant that puts
    its pre-period average at the cell's. The twin then follows the donors' relative movement, so a rise or fall in
    every market's sales during the test moves the twin as much as the cell. Without it, the fixed effect takes out
    the gap between the cell's level and its twin's as a constant, and such a rise leaves that gap's share of it in
    the estimate (§5.7)."""
    cols = np.concatenate([pre_cols, post_cols])
    donors, dropped = screen_donors(panel, kpi, sorted(donor_geos), pre_cols, min_nonzero_share)
    if not donors:
        raise ValueError("No usable control geos: every donor was screened out.")
    mat = panel.kpis[kpi]
    y1 = mat[np.ix_(panel.rows(cell_geos), cols)].mean(axis=0)
    Y0 = mat[np.ix_(panel.rows(donors), cols)]
    if scale_donors:
        Y0 = at_cell_level(y1, Y0, len(pre_cols))
    return CellSeries(y1, Y0, donors, dropped, len(cell_geos), len(pre_cols), len(post_cols), panel.dates[cols])


@dataclass
class CellEstimate:
    kpi: str
    n_geos: int
    n_pre: int
    n_post: int
    lam: float
    att: float                          # average daily effect on the average treated geo
    p_value: float
    intervals: dict                     # level -> (low, high) for att
    pre_fit_nrmse: float
    observed: np.ndarray                # (T,) average treated series
    counterfactual: np.ndarray          # (T,)
    weights: dict                       # donor geo -> augmented weight
    dropped_donors: list
    dates: pd.DatetimeIndex
    evaluated: list = field(default_factory=list)

    # §6 totals: multiply per-geo daily quantities by n_geos x n_post
    @property
    def scale(self) -> float:
        return float(self.n_geos * self.n_post)

    @property
    def incremental(self) -> float:
        return self.att * self.scale

    def incremental_interval(self, level: float) -> tuple[float, float]:
        lo, hi = self.intervals[level]
        return lo * self.scale, hi * self.scale

    @property
    def counterfactual_total(self) -> float:
        return float(self.counterfactual[self.n_pre:].sum() * self.n_geos)

    @property
    def observed_total(self) -> float:
        return float(self.observed[self.n_pre:].sum() * self.n_geos)

    @property
    def lift(self) -> float:
        return self.incremental / self.counterfactual_total

    def lift_interval(self, level: float) -> tuple[float, float]:
        lo, hi = self.incremental_interval(level)
        return lo / self.counterfactual_total, hi / self.counterfactual_total

    def pre_fit(self, period: int = 1) -> float:
        """Pre-period fit error, judged per day (1) or on weekly totals (7), §9.3."""
        r = (self.observed - self.counterfactual)[: self.n_pre]
        return fit_error(r, float(np.mean(self.observed[: self.n_pre])), period)

    def test_counterfactual(self, test_days: int) -> float:
        """Twin's total over the ads-on days, for the meaningful effect (§8)."""
        return float(self.counterfactual[self.n_pre:self.n_pre + test_days].sum() * self.n_geos)

    def chart(self) -> dict:
        return {"observed": (self.observed * self.n_geos).round(2).tolist(),
                "counterfactual": (self.counterfactual * self.n_geos).round(2).tolist(), "role": "cell"}


def estimate(series: CellSeries, statistic: str = "abs_sum", levels=(0.90, 0.95),
             fixed_effects: bool = True, lam: float | None = None, kpi: str = "",
             perms: conformal.Permutations = conformal.BLOCK) -> CellEstimate:
    """Point estimate, p-value and intervals for one cell (§4-§5)."""
    s = series
    if lam is None:
        lam, _ = ascm.select_lambda(s.y1[: s.n_pre], s.Y0[:, : s.n_pre], s.n_pre, fixed_effects)
    pre = ascm.fit(s.y1, s.Y0, s.n_pre, lam=lam, fixed_effects=fixed_effects)
    resid = pre.residuals(s.y1)
    att = float(resid[s.n_pre:].mean())
    p0 = conformal.p_value(s.y1, s.Y0, s.n_post, 0.0, lam, statistic, fixed_effects, perms)
    scale = float(np.std(resid[: s.n_pre])) / np.sqrt(s.n_post)
    intervals, evaluated = conformal.invert_test(s.y1, s.Y0, s.n_post, lam, att, scale, levels, statistic,
                                                fixed_effects, perms)
    return CellEstimate(
        kpi=kpi, n_geos=s.n_geos, n_pre=s.n_pre, n_post=s.n_post, lam=lam, att=att, p_value=p0,
        intervals={lv: (iv.low, iv.high) for lv, iv in intervals.items()},
        pre_fit_nrmse=pre.fit_nrmse(s.y1), observed=s.y1, counterfactual=pre.counterfactual,
        weights=dict(zip(s.donors, pre.weights.tolist())), dropped_donors=s.dropped_donors, dates=s.dates,
        evaluated=evaluated,
    )
