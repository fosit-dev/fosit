"""Household tests: a random holdout and ghost bidding (METHODOLOGY.md §20).

Both tests split households at random into two groups. The test group can get the ads; the control group cannot.
Because chance made the split, the two groups are alike, and their purchase rates are compared directly: no twin and
no history are needed.

- **Household holdout:** compare every household in the test group with every household in the control group.
- **Ghost bidding:** when the vendor would show an ad to a control household, it shows nothing and writes a "ghost"
  line in its log. Then only households with an ad opportunity are compared: real ads in the test group, ghost ads in
  the control group. Households that the ads never reach add only noise, and this view leaves them out (§20.3).

The data can come at three levels of detail (SCHEMA.md §8):

1. `summary`: one row per group with counts (households, buyers, and for ghost bidding the households with an ad
   opportunity and the buyers among them).
2. `households`: one row per household.
3. `logs`: the exposure log (one row per impression or ghost impression) and the purchase log, with an optional
   assignment file. FOSIT adds them up on the user's machine.

Every level gives the same estimate. More detail gives more checks, a range for revenue, and segments.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass, field
from statistics import NormalDist

import pandas as pd

from . import evidence
from .panel import Issue, read_kpi_csv

DESIGNS = ("household_holdout", "ghost_bidding")
VIEWS = ("all", "reached")
TEST_NAMES = {"test", "ads", "ad", "treatment", "treated", "exposed", "on"}
CONTROL_NAMES = {"control", "holdout", "ghost", "no_ads", "noads", "off", "placebo"}
EVERYONE = ""                   # the segment key for all households together

MIN_BUYERS = 10                 # §20.5: below this many buyers in a group, the result is only noise
FEW_BUYERS = 30                 # below this, a warning: ranges from so few purchases are rough
SPLIT_P = 0.001                 # §20.5: a split this unlikely under the planned shares is a broken split
BALANCE_FAIL = 0.05             # ghost bidding: the two groups' shares of households with an ad opportunity differ by more than 5%
BALANCE_WARN = 0.02
CONTAMINATION_WARN = 0.01       # share of control households that got a real ad
LATE_DAYS_OK = 2                # as §11.1
SIZING_SHARES = (0.10, 0.20, 0.30, 0.50)

_N = NormalDist()


def z_for(level: float) -> float:
    """Two-sided normal quantile for a range at `level`."""
    return _N.inv_cdf(0.5 + level / 2)


# ---------------------------------------------------------------- data

@dataclass
class Arm:
    """One group in one comparison: how many households, how many of them bought, and their revenue."""

    households: float = 0.0
    buyers: float = 0.0
    revenue: float | None = None        # total revenue, when the data has it
    revenue_sq: float | None = None     # sum of squared revenue per household: only household-level data has it

    @property
    def rate(self) -> float:
        return self.buyers / self.households if self.households > 0 else math.nan

    def add(self, other: "Arm") -> "Arm":
        both = lambda a, b: None if a is None or b is None else a + b
        return Arm(self.households + other.households, self.buyers + other.buyers, both(self.revenue, other.revenue),
                   both(self.revenue_sq, other.revenue_sq))

    def to_dict(self) -> dict:
        return {"households": self.households, "buyers": self.buyers, "rate": self.rate, "revenue": self.revenue}


@dataclass
class Counts:
    """Everything a read needs: arms[(view, segment)] = {"test": Arm, "control": Arm}."""

    arms: dict = field(default_factory=dict)
    level: str = "summary"
    contaminated: float | None = None       # control households that got a real ad
    crossed: float | None = None            # households the log puts in both groups (left out)
    unmatched_purchases: float | None = None
    purchases: float | None = None
    first_date: str | None = None
    last_date: str | None = None

    def segments(self, view: str) -> list[str]:
        return sorted(s for (v, s) in self.arms if v == view and s != EVERYONE)

    def has(self, view: str) -> bool:
        pair = self.arms.get((view, EVERYONE))
        return bool(pair and pair["test"].households > 0 and pair["control"].households > 0)


def _group(series: pd.Series) -> pd.Series:
    s = series.astype(str).str.strip().str.lower().str.replace(" ", "_").str.replace("-", "_")
    return s.map(lambda x: "test" if x in TEST_NAMES else "control" if x in CONTROL_NAMES else None)


def _num(df: pd.DataFrame, col: str, issues: list[Issue], what: str, required: bool = True) -> pd.Series | None:
    if col not in df.columns:
        return None
    raw = df[col].astype(str).str.strip().str.replace(",", "", regex=False)
    v = pd.to_numeric(raw.where(raw != "", None), errors="coerce")
    bad = (v.isna() if required else (v.isna() & (raw != ""))) | (v < 0)
    if bad.any():
        issues.append(Issue("error", f"audience_bad_{col}", f"{int(bad.sum())} rows of the {what} have a missing or negative {col}.",
                            int(bad.sum()), (df.index[bad] + 2).tolist()))
    return v.fillna(0.0)


def _flag(series: pd.Series) -> pd.Series:
    return series.astype(str).str.strip().str.lower().isin({"1", "true", "yes", "y", "t"})


def _errors(issues: list[Issue]) -> bool:
    return any(i.severity == "error" for i in issues)


def _put(arms: dict, view: str, segment: str, group: str, arm: Arm) -> None:
    pair = arms.setdefault((view, segment), {"test": Arm(), "control": Arm()})
    pair[group] = pair[group].add(arm) if pair[group].households else arm


def load_summary(text: str) -> tuple[Counts | None, list[Issue]]:
    """Level 1 (SCHEMA.md §8.1): one row per group, or per group and segment.

    Columns: group, households, buyers; optional segment, revenue, reached_households, reached_buyers,
    reached_revenue, saw_real_ads (control households that got a real ad)."""
    df = read_kpi_csv(text)
    issues: list[Issue] = []
    missing = [c for c in ("group", "households", "buyers") if c not in df.columns]
    if missing:
        return None, [Issue("error", "audience_missing_columns", f"The summary file needs these columns: {', '.join(missing)}.")]
    g = _group(df["group"])
    if g.isna().any():
        bad = sorted(df.loc[g.isna(), "group"].astype(str).unique().tolist())
        issues.append(Issue("error", "audience_unknown_group",
                            f"{int(g.isna().sum())} rows have a group that FOSIT does not know: {', '.join(bad[:5])}. "
                            "Use 'test' and 'control'.", int(g.isna().sum()), bad))
    cols = {c: _num(df, c, issues, "summary file", required=c in ("households", "buyers"))
            for c in ("households", "buyers", "revenue", "reached_households", "reached_buyers", "reached_revenue", "saw_real_ads")}
    if _errors(issues):
        return None, issues
    seg = df["segment"].astype(str).str.strip() if "segment" in df.columns else pd.Series([EVERYONE] * len(df), index=df.index)
    if set(g) != {"test", "control"}:
        return None, issues + [Issue("error", "audience_one_group", "The summary file needs rows for both groups: 'test' and 'control'.")]
    if df.assign(_g=g, _s=seg).duplicated(["_g", "_s"]).any():
        return None, issues + [Issue("error", "audience_duplicates", "The summary file repeats a group (and segment). Use one row for each.")]
    for name, (n, b) in {"all": ("households", "buyers"), "reached": ("reached_households", "reached_buyers")}.items():
        if cols[n] is not None and cols[b] is not None and (cols[b] > cols[n]).any():
            issues.append(Issue("error", "audience_more_buyers", f"In {int((cols[b] > cols[n]).sum())} rows, {b} is larger than {n}. "
                                "Count each household one time: a household that bought two times is one buyer."))
    if cols["reached_households"] is not None and (cols["reached_households"] > cols["households"]).any():
        issues.append(Issue("error", "audience_reached_too_many", "reached_households is larger than households in at least one row."))
    if cols["reached_buyers"] is not None and cols["buyers"] is not None and (cols["reached_buyers"] > cols["buyers"]).any():
        issues.append(Issue("error", "audience_reached_too_many", "reached_buyers is larger than buyers in at least one row. "
                            "Households with an ad opportunity are a part of the group, so their buyers are a part of its buyers."))
    if _errors(issues):
        return None, issues
    out = Counts(level="summary")
    has_reached = cols["reached_households"] is not None and cols["reached_buyers"] is not None
    for i in df.index:
        rev = lambda c: float(cols[c][i]) if cols[c] is not None else None
        for s in {seg[i], EVERYONE}:
            _put(out.arms, "all", s, g[i], Arm(float(cols["households"][i]), float(cols["buyers"][i]), rev("revenue")))
            if has_reached:
                _put(out.arms, "reached", s, g[i], Arm(float(cols["reached_households"][i]), float(cols["reached_buyers"][i]),
                                                       rev("reached_revenue")))
    if cols["saw_real_ads"] is not None:
        out.contaminated = float(cols["saw_real_ads"][g == "control"].sum())
    return out, issues


def _household_arms(hh: pd.DataFrame, level: str) -> Counts:
    """hh: one row per household with group, segment, reached (bool), buyer / reached_buyer (bool), revenue,
    reached_revenue (None when the data has no revenue), in_all (False when only reached households are known)."""
    out = Counts(level=level)
    has_rev = hh["revenue"].notna().any() if "revenue" in hh else False

    def arm(rows: pd.DataFrame, buyer: str, rev: str) -> Arm:
        r = rows[rev].fillna(0.0) if has_rev else None
        return Arm(float(len(rows)), float(rows[buyer].sum()), float(r.sum()) if has_rev else None,
                   float((r ** 2).sum()) if has_rev else None)

    segs = [EVERYONE] + (sorted(x for x in hh["segment"].unique() if x != EVERYONE) if "segment" in hh else [])
    for s in segs:
        part = hh if s == EVERYONE else hh[hh["segment"] == s]
        for g in ("test", "control"):
            rows = part[part["group"] == g]
            if hh["in_all"].all():
                _put(out.arms, "all", s, g, arm(rows, "buyer", "revenue"))
            if "reached" in hh and hh["reached"].any():
                _put(out.arms, "reached", s, g, arm(rows[rows["reached"]], "reached_buyer", "reached_revenue"))
    return out


def load_households(text: str) -> tuple[Counts | None, list[Issue]]:
    """Level 2 (SCHEMA.md §8.2): one row per household.

    Columns: household_id, group; and `orders` or `buyer`; optional revenue, segment, reached (did the household have
    an ad opportunity: a real ad in the test group, a ghost ad in the control group), saw_ad (a real ad was shown)."""
    df = read_kpi_csv(text)
    issues: list[Issue] = []
    missing = [c for c in ("household_id", "group") if c not in df.columns]
    if "orders" not in df.columns and "buyer" not in df.columns and "revenue" not in df.columns:
        missing.append("orders (or buyer, or revenue)")
    if missing:
        return None, [Issue("error", "audience_missing_columns", f"The household file needs these columns: {', '.join(missing)}.")]
    g = _group(df["group"])
    if g.isna().any():
        bad = sorted(df.loc[g.isna(), "group"].astype(str).unique().tolist())
        issues.append(Issue("error", "audience_unknown_group", f"{int(g.isna().sum())} rows have a group that FOSIT does not know: "
                            f"{', '.join(bad[:5])}. Use 'test' and 'control'.", int(g.isna().sum()), bad))
    dup = df["household_id"].duplicated(keep=False)
    if dup.any():
        issues.append(Issue("error", "audience_duplicates", f"{int(dup.sum())} rows repeat a household_id. Use one row for each household.",
                            int(dup.sum()), (df.index[dup] + 2).tolist()))
    orders = _num(df, "orders", issues, "household file", required=False)
    revenue = _num(df, "revenue", issues, "household file", required=False)
    if _errors(issues):
        return None, issues
    buyer = _flag(df["buyer"]) if "buyer" in df.columns else (orders > 0) if orders is not None else (revenue > 0)
    reached = _flag(df["reached"]) if "reached" in df.columns else pd.Series(False, index=df.index)
    hh = pd.DataFrame({"group": g, "segment": df["segment"].astype(str).str.strip() if "segment" in df.columns else EVERYONE,
                       "reached": reached, "buyer": buyer, "reached_buyer": buyer & reached,
                       "revenue": revenue if revenue is not None else None,
                       "reached_revenue": revenue.where(reached, 0.0) if revenue is not None else None, "in_all": True})
    out = _household_arms(hh, "households")
    if "saw_ad" in df.columns:
        out.contaminated = float((_flag(df["saw_ad"]) & (g == "control")).sum())
    return out, issues


def _dates(df: pd.DataFrame, what: str, issues: list[Issue]) -> pd.Series:
    col = "date" if "date" in df.columns else "timestamp"
    d = pd.to_datetime(df[col].astype(str).str.strip().str.slice(0, 10), format="%Y-%m-%d", errors="coerce")
    if d.isna().any():
        issues.append(Issue("error", "audience_bad_date", f"{int(d.isna().sum())} rows of the {what} have a date that does not "
                            "start with YYYY-MM-DD.", int(d.isna().sum()), (df.index[d.isna()] + 2).tolist()))
    return d


def load_logs(exposures: str, purchases: str, assignment: str | None = None, start: str | None = None,
              end: str | None = None, ads_end: str | None = None) -> tuple[Counts | None, list[Issue]]:
    """Level 3 (SCHEMA.md §8.3): the exposure log and the purchase log, added up here.

    exposures: household_id, date (or timestamp), and `type` (ad | ghost) or `group`. One row per impression, or per
    household and day. purchases: household_id, date, optional revenue. assignment (optional): household_id, group,
    optional segment, for every household in the test: with it FOSIT also compares the whole groups.

    start / ads_end: exposures count from start to ads_end. end: purchases count from start to end (the cooldown's
    end). Without them, the first and last dates in the logs are used. In the comparison of households with an ad
    opportunity, a purchase counts from the day of the household's first opportunity (§20.3)."""
    ex, pu = read_kpi_csv(exposures), read_kpi_csv(purchases)
    issues: list[Issue] = []
    for df, what, need in ((ex, "exposure log", ("household_id",)), (pu, "purchase log", ("household_id",))):
        missing = [c for c in need if c not in df.columns] + ([] if {"date", "timestamp"} & set(df.columns) else ["date"])
        if missing:
            issues.append(Issue("error", "audience_missing_columns", f"The {what} needs these columns: {', '.join(missing)}."))
    asg = read_kpi_csv(assignment) if assignment else None
    if asg is not None and not {"household_id", "group"} <= set(asg.columns):
        issues.append(Issue("error", "audience_missing_columns", "The assignment file needs these columns: household_id, group."))
    if asg is None and not {"type", "group"} & set(ex.columns):
        issues.append(Issue("error", "audience_missing_columns",
                            "The exposure log needs a `type` column (ad or ghost) or a `group` column, or add an assignment file."))
    if _errors(issues):
        return None, issues
    ex_date, pu_date = _dates(ex, "exposure log", issues), _dates(pu, "purchase log", issues)
    rev = _num(pu, "revenue", issues, "purchase log", required=False)
    if _errors(issues):
        return None, issues
    ex = pd.DataFrame({"household_id": ex["household_id"].astype(str).str.strip(), "date": ex_date,
                       "type": ex["type"].astype(str).str.strip().str.lower() if "type" in ex.columns else None,
                       "group": _group(ex["group"]) if "group" in ex.columns else None})
    pu = pd.DataFrame({"household_id": pu["household_id"].astype(str).str.strip(), "date": pu_date,
                       "revenue": rev if rev is not None else None})
    t0 = pd.Timestamp(start) if start else min(ex["date"].min(), pu["date"].min())
    t1 = pd.Timestamp(end) if end else max(ex["date"].max(), pu["date"].max())
    ex = ex[ex["date"].between(t0, pd.Timestamp(ads_end) if ads_end else t1)]
    pu = pu[pu["date"].between(t0, t1)]

    is_real = ex["type"].isin({"ad", "real", "impression", "shown"}) if ex["type"].notna().any() else None
    first = ex.groupby("household_id")["date"].min()
    if asg is not None:
        g = _group(asg["group"])
        if g.isna().any():
            return None, issues + [Issue("error", "audience_unknown_group", f"{int(g.isna().sum())} rows of the assignment file have a "
                                         "group that FOSIT does not know. Use 'test' and 'control'.", int(g.isna().sum()))]
        ids = asg["household_id"].astype(str).str.strip()
        if ids.duplicated().any():
            return None, issues + [Issue("error", "audience_duplicates", f"{int(ids.duplicated().sum())} household_ids are in the "
                                         "assignment file more than one time.", int(ids.duplicated().sum()))]
        hh = pd.DataFrame({"group": g.values, "segment": asg["segment"].astype(str).str.strip().values if "segment" in asg.columns
                           else EVERYONE, "in_all": True}, index=ids.values)
        crossed = 0.0
    else:
        if ex["group"].notna().any():
            by = ex.groupby("household_id")["group"].agg(lambda s: s.iloc[0] if s.nunique() == 1 else "both")
        else:
            by = (ex.assign(_g=is_real.map({True: "test", False: "control"})).groupby("household_id")["_g"]
                  .agg(lambda s: s.iloc[0] if s.nunique() == 1 else "both"))
        crossed = float((by == "both").sum())
        by = by[by != "both"]
        hh = pd.DataFrame({"group": by, "segment": EVERYONE, "in_all": False})
    hh["first"] = first.reindex(hh.index)
    hh["reached"] = hh["first"].notna()
    out_extra = {}
    if is_real is not None:
        real_hh = set(ex.loc[is_real, "household_id"])
        out_extra["contaminated"] = float(hh.index[hh["group"] == "control"].isin(real_hh).sum())
    known = pu["household_id"].isin(hh.index)
    unmatched, total_purchases = float((~known).sum()), float(len(pu))
    pu = pu[known].copy()
    pu["after"] = pu["date"] >= pu["household_id"].map(hh["first"])
    has_rev = pu["revenue"].notna().any()
    agg = pu.groupby("household_id").agg(n=("date", "size"), n_after=("after", "sum"))
    hh["buyer"] = agg["n"].reindex(hh.index).fillna(0) > 0
    hh["reached_buyer"] = hh["reached"] & (agg["n_after"].reindex(hh.index).fillna(0) > 0)
    if has_rev:
        hh["revenue"] = pu.groupby("household_id")["revenue"].sum().reindex(hh.index).fillna(0.0)
        hh["reached_revenue"] = pu[pu["after"]].groupby("household_id")["revenue"].sum().reindex(hh.index).fillna(0.0)
    else:
        hh["revenue"], hh["reached_revenue"] = None, None
    out = _household_arms(hh, "logs")
    out.contaminated, out.crossed = out_extra.get("contaminated"), crossed
    out.unmatched_purchases, out.purchases = unmatched, total_purchases
    out.first_date, out.last_date = t0.strftime("%Y-%m-%d"), t1.strftime("%Y-%m-%d")
    if crossed:
        issues.append(Issue("warning", "audience_crossed", f"{crossed:,.0f} households have both real ads and ghost ads in the log. "
                            "FOSIT cannot put them in one group, so it leaves them out.", int(crossed)))
    if not out.has("reached") and not out.has("all"):
        return None, issues + [Issue("error", "audience_one_group", "The logs must have households in both groups.")]
    return out, issues


# ---------------------------------------------------------------- statistics

def wilson(x: float, n: float, z: float) -> tuple[float, float]:
    """Wilson score range for one share."""
    if n <= 0:
        return math.nan, math.nan
    p = x / n
    den = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, mid - half), min(1.0, mid + half)


def diff_interval(xt: float, nt: float, xc: float, nc: float, level: float) -> tuple[float, float]:
    """Range for the difference of two shares: Newcombe's hybrid score method (§20.2). It stays honest with few
    purchases and low rates, where the simple "plus or minus two standard errors" range is too narrow."""
    z = z_for(level)
    pt, pc = xt / nt, xc / nc
    lt, ut = wilson(xt, nt, z)
    lc, uc = wilson(xc, nc, z)
    d = pt - pc
    return d - math.sqrt((pt - lt) ** 2 + (uc - pc) ** 2), d + math.sqrt((ut - pt) ** 2 + (pc - lc) ** 2)


def p_value(xt: float, nt: float, xc: float, nc: float) -> float:
    """Two-sided p-value of "the two purchase rates are the same" (pooled z test)."""
    pooled = (xt + xc) / (nt + nc)
    se = math.sqrt(pooled * (1 - pooled) * (1 / nt + 1 / nc))
    if se <= 0:
        return 1.0
    return 2 * (1 - _N.cdf(abs(xt / nt - xc / nc) / se))


def compare(test: Arm, control: Arm, levels) -> dict:
    """One comparison of two groups (§20.2). Everything is scaled to the test group: `expected` is what the test
    group would have bought at the control group's rate, and `incremental` is the buyers above that."""
    nt, nc = test.households, control.households
    pt, pc = test.rate, control.rate
    expected = pc * nt
    inc = (pt - pc) * nt
    out = {"test": test.to_dict(), "control": control.to_dict(), "expected": expected, "incremental": inc,
           "lift": (inc / expected) if expected > 0 else None, "p_value": p_value(test.buyers, nt, control.buyers, nc),
           "intervals": {}}
    for lv in levels:
        lo, hi = diff_interval(test.buyers, nt, control.buyers, nc, lv)
        out["intervals"][str(lv)] = {"rate_diff": [lo, hi], "incremental": [lo * nt, hi * nt],
                                     # the control group's rate is treated as fixed, as §6 does for a twin
                                     "lift": [lo * nt / expected, hi * nt / expected] if expected > 0 else [None, None]}
    out["revenue"] = _revenue(test, control, out, levels)
    return out


def _revenue(test: Arm, control: Arm, cmp: dict, levels) -> dict | None:
    """Extra revenue in the test group. With revenue for each household: a difference of two averages with its own
    range. With totals only: extra buyers times the average order of the test group's buyers, and the report says so."""
    if test.revenue is None or control.revenue is None:
        return None
    nt, nc = test.households, control.households
    if test.revenue_sq is not None and control.revenue_sq is not None and nt > 1 and nc > 1:
        mt, mc = test.revenue / nt, control.revenue / nc
        vt = max(0.0, (test.revenue_sq - nt * mt * mt) / (nt - 1))
        vc = max(0.0, (control.revenue_sq - nc * mc * mc) / (nc - 1))
        se = math.sqrt(vt / nt + vc / nc)
        d = mt - mc
        return {"basis": "per_household", "incremental": d * nt, "expected": mc * nt,
                "intervals": {str(lv): [(d - z_for(lv) * se) * nt, (d + z_for(lv) * se) * nt] for lv in levels}}
    if test.buyers <= 0:
        return None
    aov = test.revenue / test.buyers
    return {"basis": "buyers_x_average_order", "average_order": aov, "incremental": cmp["incremental"] * aov,
            "expected": control.revenue / nc * nt,
            "intervals": {lv: [iv["incremental"][0] * aov, iv["incremental"][1] * aov] for lv, iv in cmp["intervals"].items()}}


# ---------------------------------------------------------------- planning

def size(households: float, control_share: float, baseline_rate: float, reach: float | None = None,
         reached_rate: float | None = None, alpha: float = 0.10, power: float = 0.80) -> dict:
    """The smallest lift a household test can see (§20.4), before any data exists.

    households: all households in the test. control_share: the share that gets no ads. baseline_rate: the share of
    households that buy during the test without the ads. reach: the share of households that the ads would reach.
    reached_rate: the purchase rate of those households without the ads, if it differs.

    Returns the lift the whole-group comparison (holdout) can see, and with `reach` the lift the comparison of reached
    households (ghost bidding) can see. `holdout_needs_on_reached` is the lift among reached households that the
    whole-group comparison needs: it shows what the households that never see an ad cost in sensitivity."""
    if not (0 < control_share < 1) or not (0 < baseline_rate < 1) or households <= 0:
        raise ValueError("households must be positive, and control_share and baseline_rate between 0 and 1.")
    za, zb, zd = z_for(1 - alpha), _N.inv_cdf(power), z_for(evidence.DIRECTIONAL_LEVEL)
    nt, nc = households * (1 - control_share), households * control_share

    def mde(n_t: float, n_c: float, p: float, zq: float) -> float:
        return (zq + zb) * math.sqrt(p * (1 - p) * (1 / n_t + 1 / n_c)) / p

    out = {"households": households, "control_share": control_share, "baseline_rate": baseline_rate, "alpha": alpha,
           "power": power, "test_households": nt, "control_households": nc,
           "expected_buyers": {"test": nt * baseline_rate, "control": nc * baseline_rate},
           "all": {"mde": mde(nt, nc, baseline_rate, za), "mde_directional": mde(nt, nc, baseline_rate, zd)},
           "reached": None, "too_few_buyers": nc * baseline_rate < FEW_BUYERS}
    if reach:
        if not (0 < reach <= 1):
            raise ValueError("reach must be between 0 and 1.")
        pr = reached_rate or baseline_rate
        out["reach"] = reach
        out["reached"] = {"mde": mde(nt * reach, nc * reach, pr, za), "mde_directional": mde(nt * reach, nc * reach, pr, zd),
                          "rate": pr}
        # a lift L among reached households moves the whole group's rate by L * reach * pr
        out["all"]["holdout_needs_on_reached"] = out["all"]["mde"] * baseline_rate / (reach * pr)
        out["too_few_buyers"] = nc * reach * pr < FEW_BUYERS
    return out


def sizing_table(households: float, baseline_rate: float, reach: float | None = None, reached_rate: float | None = None,
                 alpha: float = 0.10, power: float = 0.80, shares=SIZING_SHARES) -> list[dict]:
    """size() for the usual control shares, to choose one."""
    return [size(households, s, baseline_rate, reach, reached_rate, alpha, power) for s in shares]


def window_rate(weekly_rate: float, weeks: float) -> float:
    """Share of households that buy at least one time in `weeks`, from the share that buys in one week."""
    return 1 - (1 - weekly_rate) ** weeks


def commitment(cfg: dict, tool: dict, created_at: str) -> dict:
    """The part of a household-test plan that is locked and fingerprinted (docs/PREREGISTRATION.md, §20.6).

    cfg: design, test_name, advertiser_label, currency, test_start, test_end, cooldown_end, control_share, segments
    (names defined before the test), alpha, basis ("min_lift" | "target_icpa" | "planned_mde"), min_lift, target_icpa,
    households, baseline_rate, reach, blocking_confirmed. The sizing is locked with the plan, so "the lift the test
    was built to see" cannot be redefined after the results are in."""
    if cfg["design"] not in DESIGNS:
        raise ValueError(f"design must be one of {DESIGNS}")
    if not cfg.get("blocking_confirmed"):
        raise ValueError("The vendor must confirm that it can keep the control households without the ads.")
    alpha = float(cfg.get("alpha", 0.10))
    share = _plan_num(cfg["control_share"], 4)
    if not 0 < share < 1:
        raise ValueError("control_share must be between 0 and 1.")
    view = "reached" if cfg["design"] == "ghost_bidding" else "all"
    decision = {"meaningful_effect_basis": cfg.get("basis") or "planned_mde"}
    sizing = None
    if cfg.get("households") and cfg.get("baseline_rate"):
        sizing = {"households": _plan_num(cfg["households"], 0), "baseline_rate": _plan_num(cfg["baseline_rate"], 6)}
        if cfg.get("reach"):
            sizing["reach"] = _plan_num(cfg["reach"], 4)
        s = size(sizing["households"], share, sizing["baseline_rate"], sizing.get("reach"), None, alpha)
        planned = (s["reached"] or s["all"])["mde"] if view == "reached" else s["all"]["mde"]
        decision["planned_mde_lift"] = _plan_num(planned, 4)
    if decision["meaningful_effect_basis"] == "min_lift":
        if not cfg.get("min_lift"):
            raise ValueError("Set the smallest lift that matters (min_lift).")
        decision["min_lift"] = _plan_num(cfg["min_lift"], 4)
    elif decision["meaningful_effect_basis"] == "target_icpa":
        if not cfg.get("target_icpa"):
            raise ValueError("Set the target cost per extra buyer (target_icpa).")
        decision["target_icpa"] = _plan_num(cfg["target_icpa"], 2)
    elif "planned_mde_lift" not in decision:
        raise ValueError("Give households and baseline_rate to size the test, or set a smallest lift that matters (min_lift).")
    out = {"tool": tool, "created_at": created_at, "test_name": cfg["test_name"], "currency": cfg.get("currency", "USD"),
           "design": {"type": cfg["design"], "unit": "household", "assignment": "random", "control_share": share,
                      "primary_view": view},
           "kpi": {"primary": "buyers", "secondary": ["revenue"]},
           "dates": {"test_start": cfg["test_start"], "test_end": cfg["test_end"], "cooldown_end": cfg["cooldown_end"]},
           "segments": sorted(set(cfg.get("segments") or [])),
           "method": {"estimator": "two_group_rates", "interval": "newcombe_wilson", "alpha": _plan_num(alpha, 4),
                      "report_levels": sorted({0.9, 0.95, _plan_num(1 - alpha, 4)})},
           "decision": decision, "vendor_blocking_confirmed": True}
    if cfg.get("advertiser_label"):
        out["advertiser_label"] = cfg["advertiser_label"]
    if sizing:
        out["sizing"] = sizing
    return out


def _plan_num(x, digits: int):
    """A number that is safe in a fingerprinted plan (docs/PREREGISTRATION.md): an integer, or a decimal that Python
    and JavaScript write the same way (|x| from 0.0001), so the fingerprint is the same in the app and in the CLI."""
    r = round(float(x), digits)
    if r == int(r):
        return int(r)
    if abs(r) < 1e-4:
        raise ValueError(f"{x} is too small for a plan: use a value of 0.0001 or more.")
    return r


# ---------------------------------------------------------------- read

def _threshold(decision: dict, expected: float, spend: float | None) -> tuple[float | None, str, str | None]:
    """§8, §20.6: the smallest number of extra buyers worth having, in words, and the basis used."""
    basis = decision.get("meaningful_effect_basis")
    if basis == "min_lift" and decision.get("min_lift"):
        return float(decision["min_lift"]) * expected, f"the smallest lift that matters to the business ({float(decision['min_lift']):.1%})", "min_lift"
    if basis == "target_icpa":
        if decision.get("target_icpa") and spend:
            return spend / float(decision["target_icpa"]), f"buyers needed to reach the target cost of {decision['target_icpa']}", "target_icpa"
        return None, "", None
    if decision.get("planned_mde_lift"):
        return float(decision["planned_mde_lift"]) * expected, f"the lift the test was built to see ({float(decision['planned_mde_lift']):.1%})", "planned_mde"
    return None, "", None


def verdict(lo: float, hi: float, level: float, meaningful: float | None, needs_spend: bool = False) -> tuple[str, str]:
    """§8 for a household test: the same four answers, on the range of extra buyers."""
    pct = f"{level:.0%}"
    if lo > 0:
        return "positive", f"The {pct} range of extra buyers is entirely above zero."
    if hi < 0:
        return "negative", (f"The {pct} range is entirely below zero. That is unusual for advertising: check that the "
                            "groups were split at random and that purchases are counted the same way in both.")
    if meaningful is None and needs_spend:
        return "inconclusive", f"The {pct} range includes zero. The plan's target needs the cost of the ads to be applied."
    if meaningful is None:
        return "inconclusive", f"The {pct} range includes zero, and there is no threshold for a worthwhile effect."
    if hi < meaningful:
        return "no_detectable_lift", (f"The {pct} range includes zero, and even its top ({hi:,.0f}) is below the {meaningful:,.0f} "
                                      "set as a worthwhile effect, so the test rules out an effect of that size.")
    return "inconclusive", (f"The {pct} range includes zero but also effects up to {hi:,.0f}, above the {meaningful:,.0f} set as a "
                            "worthwhile effect. The test cannot tell either way.")


def _split_check(test_n: float, control_n: float, share: float | None, what: str) -> dict:
    """§20.5: did the split come out as planned? A random split of this size almost never misses by this much."""
    title = "Group sizes"
    total = test_n + control_n
    got = control_n / total if total else math.nan
    if not share:
        return {"id": "split", "title": title, "status": "warn", "blocking": False, "ok": None,
                "detail": (f"The control group has {got:.1%} of {what}. FOSIT has no planned share to compare it with, "
                           "so it cannot check that the split came out as planned.")}
    exp_c, exp_t = total * share, total * (1 - share)
    chi = (control_n - exp_c) ** 2 / exp_c + (test_n - exp_t) ** 2 / exp_t
    p = 2 * (1 - _N.cdf(math.sqrt(chi)))
    ok = p >= SPLIT_P
    return {"id": "split", "title": title, "status": "pass" if ok else "warn", "blocking": not ok, "ok": ok,
            "detail": (f"The control group has {got:.1%} of {what}, as planned ({share:.0%})." if ok else
                       f"The control group has {got:.1%} of {what}, and the plan says {share:.0%}. A random split of this size "
                       "does not miss by this much. Households were lost or moved between the groups, so the two groups "
                       "may not be alike.")}


def _checks(data: Counts, design: str, primary: str, share: float | None, views: dict, interim: bool, planned_end: str | None,
            has_plan: bool) -> tuple[list[dict], list[str], bool]:
    """§20.5. Returns the check rows, the reasons that cap the result at "a direction", and whether it is usable."""
    out, ceiling, usable = [], [], True
    whole = data.arms.get(("all", EVERYONE))
    reached = data.arms.get(("reached", EVERYONE))
    if data.has("all"):
        row = _split_check(whole["test"].households, whole["control"].households, share, "all households")
        out.append(row)
        if row["ok"] is False:
            ceiling.append("the two groups are not the sizes that the plan set, so they may not be alike.")
    if data.has("reached"):
        if data.has("all"):
            rt = reached["test"].households / whole["test"].households
            rc = reached["control"].households / whole["control"].households
            gap = abs(rt / rc - 1) if rc > 0 else math.inf
            status = "pass" if gap <= BALANCE_WARN else "warn"
            bad = gap > BALANCE_FAIL
            out.append({"id": "opportunity_balance", "title": "Ad opportunities match", "status": status, "blocking": bad,
                        "detail": (f"{rt:.1%} of the test group got an ad and {rc:.1%} of the control group got a ghost ad. "
                                   + ("These shares match, so the two sets of households are alike." if gap <= BALANCE_WARN else
                                      "These shares differ a little. Look at the whole-group comparison too." if not bad else
                                      "These shares differ by more than 5%, so the ghost log does not show the same households "
                                      "that real ads reach. FOSIT uses the comparison of the whole groups."))})
            if bad and design == "ghost_bidding":
                primary = "all"
        else:
            row = _split_check(reached["test"].households, reached["control"].households, share, "households with an ad opportunity")
            row["id"], row["title"] = "opportunity_balance", "Ad opportunities match"
            out.append(row)
            if row["ok"] is not True:
                ceiling.append("FOSIT cannot check that the ghost log shows the same households that real ads reach."
                               if row["ok"] is None else
                               "the ghost log does not show as many households as the plan's split gives, so the two sets may not be alike.")
    elif design == "ghost_bidding":
        out.append({"id": "opportunity_balance", "title": "Ad opportunities match", "status": "warn", "blocking": False,
                    "detail": "The data has no households with an ad opportunity, so FOSIT compares the whole groups, "
                              "as in a holdout test. Add the ghost log to compare only the households that the ads reach."})
    if data.contaminated is not None:
        base = (whole or reached)["control"].households
        sh = data.contaminated / base if base else 0.0
        out.append({"id": "contamination", "title": "Control group stayed dark", "status": "warn" if sh > CONTAMINATION_WARN else "pass",
                    "blocking": False,
                    "detail": (f"{sh:.1%} of control households got a real ad. That pushes the measured effect toward zero, "
                               "so the true effect is likely larger than shown." if sh > CONTAMINATION_WARN else
                               f"At most {CONTAMINATION_WARN:.0%} of control households got a real ad.")})
    else:
        out.append({"id": "contamination", "title": "Control group stayed dark", "status": "warn", "blocking": False,
                    "detail": "The data does not show if control households got real ads. Ask the vendor to confirm it."})
    v = views[primary]
    fewest = min(v["test"]["buyers"], v["control"]["buyers"])
    if fewest < MIN_BUYERS:
        usable = False
    out.append({"id": "volume", "title": "Enough purchases", "status": "pass" if fewest >= FEW_BUYERS else "warn",
                "blocking": fewest < MIN_BUYERS,
                "detail": (f"Each group has at least {FEW_BUYERS} buyers." if fewest >= FEW_BUYERS else
                           f"One group has only {fewest:,.0f} buyers. With so few, the range is rough." if fewest >= MIN_BUYERS else
                           f"One group has only {fewest:,.0f} buyers. That is too few to tell an effect from chance. "
                           "Run the test longer or with more households.")})
    if data.purchases:
        sh = (data.unmatched_purchases or 0.0) / data.purchases
        out.append({"id": "match", "title": "Purchases matched", "status": "warn" if sh > 0.2 else "pass", "blocking": False,
                    "detail": f"{1 - sh:.0%} of purchases in the window belong to a household in the test. "
                              + ("The others cannot be counted. If matching works better in one group, the result is wrong."
                                 if sh > 0.2 else "The others are from households outside the test.")})
    if data.has("all") and data.has("reached"):
        lo, hi = views["all"]["intervals"]["0.95"]["incremental"]
        est = views["reached"]["incremental"]
        agree = lo <= est <= hi
        out.append({"id": "views_agree", "title": "Two comparisons agree", "status": "pass" if agree else "warn", "blocking": False,
                    "detail": ("The comparison of households with an ad opportunity gives a number inside the range of the "
                               "whole-group comparison." if agree else
                               "The comparison of households with an ad opportunity gives a number outside the range of the "
                               "whole-group comparison. The ghost log may miss opportunities. Trust the whole-group comparison more.")})
    if planned_end:
        out.append({"id": "timing", "title": "Timing", "status": "warn" if interim else "pass", "blocking": interim,
                    "detail": (f"This is an early read. The plan ends on {planned_end}. The numbers can change, so FOSIT gives no "
                               f"verdict yet. Read again after {planned_end}." if interim else "The read is after the plan's end.")})
    if not has_plan:
        ceiling.append("there is no plan that was locked before the test, so nobody can check that the groups, the dates and "
                       "the measure were set first.")
    return out, ceiling, usable


def _money(v: dict, spend: float | None, attributed: float | None, levels) -> dict:
    """§20.7: the cost per extra buyer, the return, the margin at which the ads pay, and how much of the vendor's
    attributed count the test confirms. `spend` is what the advertiser paid for the ads to the test group: media cost,
    or commission when the vendor is paid that way."""
    inc = v["incremental"]
    rev = v.get("revenue")
    out = {"spend": spend, "attributed": attributed, "intervals": {}}
    if spend and spend > 0:
        out["icpa"] = spend / inc if inc > 0 else None
        if rev:
            out["iroas"] = rev["incremental"] / spend
            out["break_even_margin"] = spend / rev["incremental"] if rev["incremental"] > 0 else None
    if attributed and attributed > 0:
        out["incremental_share"] = inc / attributed
    for lv in levels:
        lo, hi = v["intervals"][str(lv)]["incremental"]
        row = {}
        if spend and spend > 0:
            row["icpa"] = [spend / hi if hi > 0 else None, spend / lo if lo > 0 else None]
            if rev:
                rlo, rhi = rev["intervals"][str(lv)]
                row["iroas"] = [rlo / spend, rhi / spend]
                row["break_even_margin"] = [spend / rhi if rhi > 0 else None, spend / rlo if rlo > 0 else None]
        if attributed and attributed > 0:
            row["incremental_share"] = [lo / attributed, hi / attributed]
        out["intervals"][str(lv)] = row
    return out


def read(data: Counts, plan: dict | None = None, *, design: str | None = None, control_share: float | None = None,
         spend: float | None = None, attributed: float | None = None, today: str | None = None,
         plan_ok: bool | None = None) -> dict:
    """Read a household test (§20). plan: the locked commitment, or None for a read with no plan (then the result is a
    direction at most, §19). design and control_share are used only without a plan. plan_ok: False when the plan's
    fingerprint does not match the one sent before the test."""
    c = plan or {}
    design = c.get("design", {}).get("type") or design or ("ghost_bidding" if data.has("reached") else "household_holdout")
    if design not in DESIGNS:
        return {"ok": False, "errors": [f"This plan is not a household test (design: {design})."]}
    share = c.get("design", {}).get("control_share", control_share)
    alpha = float(c.get("method", {}).get("alpha", 0.10))
    decision_level = round(1 - alpha, 12)
    levels = sorted(set(float(x) for x in c.get("method", {}).get("report_levels", [0.9, 0.95])) | {decision_level, 0.95})
    all_levels = sorted(set(levels) | {evidence.DIRECTIONAL_LEVEL})
    if not data.has("all") and not data.has("reached"):
        return {"ok": False, "errors": ["The data needs households in both groups."]}
    views = {v: compare(data.arms[(v, EVERYONE)]["test"], data.arms[(v, EVERYONE)]["control"], all_levels)
             for v in VIEWS if data.has(v)}
    primary = "reached" if design == "ghost_bidding" and "reached" in views else "all" if "all" in views else "reached"
    planned_end = c.get("dates", {}).get("cooldown_end")
    interim = False
    if planned_end and today:
        seen = min(pd.Timestamp(today), pd.Timestamp(data.last_date)) if data.last_date else pd.Timestamp(today)
        interim = (pd.Timestamp(planned_end) - seen).days > LATE_DAYS_OK
    checks, ceiling, usable = _checks(data, design, primary, share, views, interim, planned_end, bool(plan))
    if design == "ghost_bidding" and any(ch["id"] == "opportunity_balance" and ch["blocking"] for ch in checks) and "all" in views:
        primary = "all"
    if plan is not None and plan_ok is False:
        ceiling.append("the plan file does not match the fingerprint that was sent before the test.")
    v = views[primary]
    key = str(decision_level)
    lo, hi = v["intervals"][key]["incremental"]
    dec = c.get("decision", {})
    meaningful, basis, basis_kind = _threshold(dec, v["expected"], spend)
    needs_spend = dec.get("meaningful_effect_basis") == "target_icpa" and basis_kind != "target_icpa"
    if not usable:
        verd, why = "inconclusive", "One group has too few buyers to tell an effect from chance."
    else:
        verd, why = verdict(lo, hi, decision_level, meaningful, needs_spend)
    extra = {}
    if interim:
        extra = {"provisional_verdict": verd, "provisional_reason": why}
        verd, why = "inconclusive", (f"This is an early read: the plan ends on {planned_end}. FOSIT gives a verdict when the "
                                     "data covers the plan. A look before the end finds an effect by chance more often.")
    ev = evidence.grade(verd, v["intervals"][str(evidence.DIRECTIONAL_LEVEL)]["incremental"], usable=usable, interim=interim,
                        ceiling_reasons=ceiling)
    planned = set(c.get("segments") or [])
    segments = []
    for s in data.segments(primary):
        pair = data.arms[(primary, s)]
        if pair["test"].households <= 0 or pair["control"].households <= 0:
            continue
        sv = compare(pair["test"], pair["control"], all_levels)
        slo, shi = sv["intervals"][key]["incremental"]
        few = min(pair["test"].buyers, pair["control"].buyers) < MIN_BUYERS
        sverd = "inconclusive" if few or interim else "positive" if slo > 0 else "negative" if shi < 0 else "inconclusive"
        sev = evidence.grade(sverd, sv["intervals"][str(evidence.DIRECTIONAL_LEVEL)]["incremental"], usable=not few, interim=interim,
                             ceiling_reasons=ceiling + ([] if s in planned else
                                                        ["this segment was not named in the plan before the test."]))
        segments.append({"segment": s, "planned": s in planned, "verdict": sverd, "evidence": sev,
                         "per_10000": 10000 * (pair["test"].rate - pair["control"].rate), **_public(sv, levels)})
    result = {
        "ok": True, "kind": "audience", "design": design, "data_level": data.level, "primary_view": primary,
        "interim": interim, "read_on": today, "alpha": alpha, "decision_level": decision_level, "levels": levels,
        "control_share": share, "views": {k: _public(x, levels) for k, x in views.items()},
        "lean_interval": v["intervals"][str(evidence.DIRECTIONAL_LEVEL)]["incremental"],
        "verdict": verd, "verdict_reason": why, "meaningful_effect": meaningful, "meaningful_basis": basis,
        "meaningful_basis_kind": basis_kind, "evidence": ev, "segments": segments,
        "segments_note": _segments_note(segments, decision_level),
        "money": _money(v, spend, attributed, levels), "checks": checks,
        "window": {"start": c.get("dates", {}).get("test_start") or data.first_date,
                   "end": planned_end or data.last_date}, "pre_registered": bool(plan) and plan_ok is not False, **extra,
    }
    result["csv"] = results_csv(result)
    return _clean(result)


def _public(v: dict, levels) -> dict:
    """A comparison without the working levels (the 80% range lives in `evidence`)."""
    keep = {str(lv) for lv in levels}
    out = {**v, "intervals": {k: x for k, x in v["intervals"].items() if k in keep}}
    if out.get("revenue"):
        out["revenue"] = {**out["revenue"], "intervals": {k: x for k, x in out["revenue"]["intervals"].items() if k in keep}}
    return out


def _segments_note(segments: list[dict], level: float) -> str | None:
    """§20.8: many segments give luck many chances. FOSIT states it and does not adjust, as §8 does for many cells."""
    n = len(segments)
    if n < 2:
        return None
    one = (1 - level) / 2
    return (f"This read has {n} segments. By luck alone, each has about a {one:.0%} chance to read positive, so the chance "
            f"that at least one does is up to {min(1.0, n * one):.0%}. FOSIT does not adjust the ranges for this. "
            "Compare segments by extra buyers for each 10,000 households, not by the purchase rate.")


def results_csv(result: dict) -> str:
    """Long-format results (the columns of schema/results.table.json that apply to a household test)."""
    rows = []

    def add(scope, name, metric, est, ivs=None, verdict="", note=""):
        i90 = (ivs or {}).get("0.9") or [None, None]
        i95 = (ivs or {}).get("0.95") or [None, None]
        rows.append({"scope": scope, "group": name, "metric": metric, "estimate": est, "ci90_low": i90[0], "ci90_high": i90[1],
                     "ci95_low": i95[0], "ci95_high": i95[1], "verdict": verdict, "note": note,
                     "method_ref": "#20-household-tests-random-holdout-and-ghost-bidding"})

    pick = lambda v, key: {lv: x.get(key) for lv, x in v["intervals"].items()}
    for name, v in result["views"].items():
        primary = name == result["primary_view"]
        scope = "all_households" if name == "all" else "households_with_ad_opportunity"
        for g in ("test", "control"):
            add(scope, g, "households", v[g]["households"])
            add(scope, g, "buyers", v[g]["buyers"])
            add(scope, g, "purchase_rate", v[g]["rate"])
        add(scope, "test", "expected_buyers_without_ads", v["expected"])
        add(scope, "test", "extra_buyers", v["incremental"], pick(v, "incremental"), verdict=result["verdict"] if primary else "",
            note=f"evidence: {result['evidence']['grade']}" if primary else "")
        add(scope, "test", "lift_pct", v["lift"], pick(v, "lift"))
        add(scope, "test", "p_value", v["p_value"])
        if v.get("revenue"):
            add(scope, "test", "extra_revenue", v["revenue"]["incremental"], v["revenue"]["intervals"], note=v["revenue"]["basis"])
    for s in result["segments"]:
        add("segment", s["segment"], "extra_buyers", s["incremental"], pick(s, "incremental"), verdict=s["verdict"],
            note="named in the plan" if s["planned"] else "not named in the plan: exploratory")
        add("segment", s["segment"], "lift_pct", s["lift"], pick(s, "lift"))
    m = result["money"]
    for name in ("icpa", "iroas", "break_even_margin", "incremental_share"):
        if m.get(name) is not None:
            add("money", "test", name, m[name], {lv: x.get(name) for lv, x in m["intervals"].items()})
    buf = io.StringIO()
    pd.DataFrame(rows).to_csv(buf, index=False, lineterminator="\n")
    return buf.getvalue()


def _clean(obj):
    if isinstance(obj, dict):
        return {str(k): _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, bool) or obj is None or isinstance(obj, (str, int)):
        return obj
    try:
        f = float(obj)
    except (TypeError, ValueError):
        return obj
    return f if math.isfinite(f) else None
