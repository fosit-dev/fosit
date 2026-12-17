"""The simple check: difference-in-differences on totals (METHODOLOGY.md §21.4).

The oldest way to read a test with markets, and the one most people can do in a spreadsheet: "the control markets grew
10%, so the test markets should have grown 10% too; what they sold above that is the effect". FOSIT's estimate comes
from a twin (§4), which follows the test markets more closely than a plain average of the control markets does. This
number is shown next to it for one reason: a reader can check it by hand, and when the two disagree, the result
depends on the method and deserves a second look. It has no range of its own, and it never decides a verdict.
"""

from __future__ import annotations

import numpy as np


def simple_did(cell: np.ndarray, control: np.ndarray, n_pre: int) -> dict | None:
    """cell, control: total daily sales of the test markets and of the control markets, history first, then the test
    window. The history is cut to whole weeks, counted back from its end, so every weekday counts the same."""
    cell, control = np.asarray(cell, dtype=float), np.asarray(control, dtype=float)
    n_post = len(cell) - n_pre
    whole = (n_pre // 7) * 7 or n_pre
    if n_post <= 0 or whole <= 0:
        return None
    cell_before, control_before = cell[n_pre - whole:n_pre].mean(), control[n_pre - whole:n_pre].mean()
    control_during = control[n_pre:].mean()
    if cell_before <= 0 or control_before <= 0:
        return None
    growth = control_during / control_before
    expected = cell_before * growth * n_post
    observed = float(cell[n_pre:].sum())
    return {"control_growth": float(growth - 1), "expected": float(expected), "observed": observed,
            "incremental": float(observed - expected), "lift": float((observed - expected) / expected) if expected > 0 else None,
            "history_days": int(whole)}
