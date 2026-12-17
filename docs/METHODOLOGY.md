# FOSIT Methodology

**Status:** describes the code in this repository (FOSIT 0.2.0, pre-release). Implemented and tested on synthetic data with a known truth. **One independent review so far** (December 2026, on synthetic data; [REVIEW.md](REVIEW.md)); the changes made after it have not been reviewed again. Every number FOSIT shows links back to a section of this file, and §15 lists the known limitations.

**Who this is for:** each section opens with a short **In plain English** summary for marketers and finance teams, followed by the exact method for analysts and reviewers. You never need the second part to run a test. It's there so anyone can check our work.

---

## Contents

1. [The question FOSIT answers](#1-the-question-fosit-answers)
2. [Design: cells, markets, and dates](#2-design-cells-markets-and-dates)
3. [Data preparation](#3-data-preparation)
4. [The estimator: augmented synthetic control](#4-the-estimator-augmented-synthetic-control)
5. [Uncertainty: conformal inference](#5-uncertainty-conformal-inference)
6. [Business metrics: incremental orders, revenue, iCPA, iROAS](#6-business-metrics)
7. [Head-to-head: is the difference between cells real?](#7-head-to-head)
8. [Verdicts: positive, no detectable lift, inconclusive](#8-verdicts)
9. [Market selection (Plan)](#9-market-selection-plan)
10. [Power simulation (Plan)](#10-power-simulation-plan)
11. [Honesty checks (Read)](#11-honesty-checks-read)
12. [Validation against GeoLift](#12-validation-against-geolift)
13. [National holdout: the campaign runs everywhere except a few markets](#13-national-holdout)
14. [Geo crossover for small advertisers: halves take turns](#14-geo-crossover-for-small-advertisers)
15. [Known limitations](#15-known-limitations)
16. [Defaults reference](#16-defaults-reference)
17. [References](#17-references)
18. [Exploration: find the test that fits](#18-exploration-find-the-test-that-fits)
19. [Evidence grades: firm, a direction only, or only noise](#19-evidence-grades-firm-a-direction-only-or-only-noise)
20. [Household tests: random holdout and ghost bidding](#20-household-tests-random-holdout-and-ghost-bidding)
21. [Tests that change the spend: more, less, a pause, a new approach](#21-tests-that-change-the-spend-more-less-a-pause-a-new-approach)
22. [Look back: markets that already differed](#22-look-back-markets-that-already-differed)

Sections 18 to 22 were added after the first review. The numbers of sections 1 to 17 did not change.

---

## 1. The question FOSIT answers

> **In plain English:** If you hadn't run these ads, how many of these orders would have happened anyway? The orders that wouldn't have happened are *incremental*. They're the only ones worth paying for.

Attribution (last click, view-through, platform-reported conversions) counts customers who *touched* an ad. Incrementality counts customers the ad *created*. The two can differ a lot:

- A platform can get credit for customers who were already on their way in. Think of a flyer vendor paid per customer holding a flyer, who hands flyers out at your front door.
- CTV and other media with no click (TV, audio, out-of-home) get *under*-credited by click-based attribution, so they get cut even when they work.

FOSIT estimates incrementality with a **geo experiment**. Ads run in some markets (treatment) and not in others (control). We then compare what happened in the treatment markets with a statistical "twin" of those markets built from the control markets.

**The causal quantity.** For treatment cell $k$ and measurement window $\mathcal{W}$ (test period plus cooldown):

$$\Delta_k = \sum_{t \in \mathcal{W}} \sum_{i \in T_k} \big( Y_{it}(1) - Y_{it}(0) \big)$$

where $Y_{it}(1)$ is the KPI in geo $i$ on day $t$ with the cell's ads running and $Y_{it}(0)$ is the KPI without them. We observe $Y_{it}(1)$ and estimate $Y_{it}(0)$.

---

## 2. Design: cells, markets, and dates

> **In plain English:** You split the country into groups of markets. Each vendor gets its own group. One shared group sees no test ads at all. That group is the yardstick.

- **Cell:** a set of treatment geos that receives one media treatment (for example, one vendor's CTV campaign). Cells have user-chosen labels. FOSIT never knows or assumes what a cell is. Every cell goes through exactly the same code path.
- **Control pool $C$:** geos that receive none of the tested media. All cells share it.
- **Excluded geos:** removed from the analysis entirely (for example, a market with a local promotion, or a market a vendor can't target).
- **Disjointness:** treatment sets are pairwise disjoint. The **treatment geos of any cell are never donors for another cell.** Each cell's synthetic control comes only from $C$.
- **Dates (locked in the plan):**
  - Pre-period `[pre_start, pre_end]`: history used to build the synthetic control. Warn below 8 weeks, recommend 12+.
  - Test period `[test_start, test_end]`: ads run.
  - Cooldown `(test_end, cooldown_end]`: ads are off and we keep measuring to capture delayed purchases. Default: 7 days.
  - Measurement window $\mathcal{W}$ = test period + cooldown.

**Other designs.** A **national holdout** turns this around: the campaign runs in almost every market and a few markets go without ([§13](#13-national-holdout)). Household holdouts are on the roadmap (see README).

---

## 3. Data preparation

> **In plain English:** We turn your sales data into one tidy table: one number per market per day. We tell you everything we had to fix.

1. **Validation** against [SCHEMA.md](SCHEMA.md). Hard errors stop the run. Warnings are shown and carried into the report.
2. **Order-level exports** (`order_date, shipping_zip, revenue`) are aggregated in the browser to `date × geo_id` using the ZIP→geo crosswalk ([§3.1](#31-geography)). Unmapped ZIPs are counted and reported, never silently dropped.
3. **Zero-filling:** if a geo appears anywhere in the file, missing `(date, geo)` rows inside the file's date range are filled with 0. The count of filled rows is reported because some exports omit zero days. A date missing for *every* geo is a hard error (data gap), not a zero.
4. **Aggregation level:** daily by default. If the median treated-geo daily KPI is very low (default: < 5 orders/day per cell), FOSIT suggests weekly aggregation. The choice is locked in the plan. With weekly data, conformal p-values have coarse resolution ([§5.4](#54-resolution-of-p-values)) and the UI says so.
5. **Donor screening:** control geos with zero KPI on more than 50% of pre-period days are dropped from donor pools (listed in the report). They still count as control geos, meaning nobody should target them.

### 3.1 Geography

- **Default unit: US Census CBSAs** (Core-Based Statistical Areas, OMB delineation, public domain). ZIPs outside any CBSA roll up to a `"{STATE}-NONCBSA"` unit per state. These units are eligible as controls but not as treatment by default, because vendors rarely target them cleanly.
- **Fallback:** US states (50 + DC).
- **Crosswalk shipped in repo** (`core/fosit/geo_data/`, rebuilt by `core/tools/build_geo_data.py`): the Census 2020 ZCTA→county relationship file plus the OMB July 2023 county→CBSA delineation (Bulletin 23-01). A ZCTA spanning several counties is assigned to the county with the largest land-area share. Connecticut's 2022 switch from counties to planning regions is handled with Census's 2022 town-to-ZCTA relationship file. Populations come from Census county estimates (Vintage 2025), summed to CBSAs and to each state's non-CBSA remainder. Puerto Rico and the territories are out of scope. ZIP and ZCTA are not identical, so PO-box-only ZIPs may be unmapped, and they're reported. Source URLs, vintages and SHA-256s are in `geo_data/SOURCES.json`. The mapping file's hash goes into every locked plan.
- **User-supplied mapping:** any `zip → geo_id` file (for example, an advertiser's own DMA mapping). FOSIT does **not** bundle Nielsen DMA definitions, because they are proprietary. The mapping file's SHA-256 is locked in the plan.
- **Targetability:** before locking, the user must confirm that **every cell's vendor can target exactly the chosen geo lists.** This is recorded in the plan.

---

## 4. The estimator: augmented synthetic control

> **In plain English:** For each cell we build a "twin" from a weighted mix of control markets. The twin is chosen so that, before the test, it moved exactly like the cell's markets. During the test, the twin shows what would have happened without the ads. A second step (ridge augmentation) corrects for any leftover mismatch in the twin.

We implement **ridge-augmented synthetic control (ASCM)** from Ben-Michael, Feller & Rothstein (2021), with unit fixed effects. This is the method Meta's GeoLift uses by default. We wrote it from the papers and did not port any code ([§12](#12-validation-against-geolift)). One step is FOSIT's own: a new geo-cells plan first brings each control market to the cell's level ([§4.6](#46-control-markets-at-the-cells-level)). GeoLift has no such step.

### 4.1 Setup (one cell, one KPI)

- $T_0$ pre-period days, $T_1$ measurement-window days, $T = T_0 + T_1$.
- Treated series: the **average** across the cell's $n_k$ geos, $Y_{1t} = \frac{1}{n_k} \sum_{i \in T_k} Y_{it}$. We average rather than sum so the treated unit can sit inside the range spanned by individual donors. Totals are recovered by multiplying by $n_k$.
- Donors: $Y_{jt}$ for $j \in C$ (after screening, [§3](#3-data-preparation)), $J$ donors.
- **Fixed effects (demeaning):** each series has its pre-period mean subtracted, $\tilde Y_{jt} = Y_{jt} - \bar Y_{j,\text{pre}}$. This lets a small market serve as a twin for a large one if their *shapes* match. It matches GeoLift's default `fixed_effects = TRUE`. A shape here is a movement in orders, not in percent; §4.6 is what makes a small market follow a large one in percent.

Let $X_1 \in \mathbb{R}^{T_0}$ be the treated pre-period (demeaned) and $X_0 \in \mathbb{R}^{J \times T_0}$ the donors' pre-periods.

### 4.2 Synthetic control weights

$$\hat w^{\text{scm}} = \arg\min_{w \in \Delta^J} \; \lVert X_1 - X_0^\top w \rVert_2^2, \qquad \Delta^J = \{ w \ge 0, \textstyle\sum_j w_j = 1 \}$$

Solved as non-negative least squares (Lawson–Hanson active set, `scipy.optimize.nnls`), with the sum-to-one constraint enforced by one heavily weighted extra row. The data are rescaled first so the constraint dominates whatever the KPI's units. Unit tests check the result against an independent SLSQP solve. It takes about 4 ms for 600 donors. Implementation: `core/fosit/ascm.py::scm_weights`.

### 4.3 Ridge augmentation

A ridge regression of the measurement-window outcomes on pre-period outcomes, fitted across donors, estimates and removes the bias left by imperfect pre-period fit. With ridge regularization this gives closed-form **augmented weights**:

$$\hat w^{\text{aug}} = \hat w^{\text{scm}} + X_0 \left( X_0^\top X_0 + \lambda I_{T_0} \right)^{-1} \left( X_1 - X_0^\top \hat w^{\text{scm}} \right)$$

(with $X_0$ centered across donors). Augmented weights may be negative. That's the price of reducing bias, and the report shows how far they extrapolate (`sum of negative weights`).

**Choosing $\lambda$:** time-series cross-validation inside the pre-period. The grid has 20 values, geometric from the largest squared singular value of the centered donor matrix down to $10^{-8}$ of it (as in `augsynth`). The last 5 blocks of 7 pre-period days are held out one at a time. Each block is forecast from weights fitted on every earlier pre-period day (at least 28). We take the mean held-out squared error per $\lambda$, then apply the **one-standard-error rule**: the largest $\lambda$ within one SE of the minimum. $\lambda$ is selected once on the pre-period and held fixed for inference ([§5](#5-uncertainty-conformal-inference)). Implementation: `core/fosit/ascm.py::select_lambda`. A unit test confirms that the augmented-weights formula above equals the outcome-model form in Ben-Michael et al. (2021).

### 4.4 Counterfactual and effect

For every $t$:

$$\hat Y_{1t}(0) = \bar Y_{1,\text{pre}} + \sum_j \hat w^{\text{aug}}_j \tilde Y_{jt}$$

Effect on the average treated geo on day $t$: $\hat\tau_t = Y_{1t} - \hat Y_{1t}(0)$. Average effect over the window: $\hat\tau = \frac{1}{T_1}\sum_{t \in \mathcal W} \hat\tau_t$.

Orders and revenue are fitted **separately** (each KPI gets its own weights), because the best twin for order counts may differ from the best twin for revenue.

### 4.5 Pre-period fit

> **In plain English:** How closely did the twin track the real markets before the test? If it couldn't track them before, we can't trust it during.

$$\text{fit error (nRMSE)} = \frac{\sqrt{\frac{1}{T_0}\sum_{t \le T_0} (Y_{1t} - \hat Y_{1t}(0))^2}}{\bar Y_{1,\text{pre}}}$$

Reported per cell and per KPI, and checked against the plan's threshold ([§11](#11-honesty-checks-read)). We also report the **holdout** version used at planning time ([§9](#9-market-selection-plan)), which is a more honest measure because it isn't fitted on the days it scores.

### 4.6 Control markets at the cell's level

> **In plain English:** The twin copies the control markets' ups and downs in orders, and one fixed number corrects for the cell being larger or smaller than its twin. When sales rise everywhere during the test, a fixed number is not enough: the cell rises by a share of its own size, and the twin by the same share of a smaller size. So FOSIT first brings every control market to the cell's size, and the twin follows moves in percent. Every new geo-cells plan works this way, from the market search to the read. A plan locked before 2026-12-04 is read as it was locked.

**What it does.** Before the demeaning of §4.1, each donor is multiplied by one constant that puts its pre-period average at the cell's:

$$Y^{s}_{jt} = \frac{\bar Y_{1,\text{pre}}}{\bar Y_{j,\text{pre}}} \, Y_{jt}$$

A control market whose pre-period average is zero or negative is left as it is, and nothing is scaled if the cell's own average is not positive. Everything after that is unchanged (§4.1 to §4.5, §5, §6). The synthetic-control weights sum to one and the ridge adjustment sums to zero, so the twin's level is now the cell's. A change that multiplies every market's sales by $1+g$ during the test then moves the twin by $g\,\bar Y_{1,\text{pre}}$, as it moves the cell. Without the scaling the twin moves by $g \sum_j \hat w_j \bar Y_{j,\text{pre}}$, and the estimate keeps $g$ times the gap between the two levels (§5.7). It is the national holdout's indexing (§13.3) in the cell's own units: orders stay orders, so the business metrics of §6 need no translation.

**One twin from the search to the read.** A geo-cells plan uses the scaled twin in every step, so that it is chosen, sized and read the same way:

1. *Market search (§9.3).* The fit that a design is screened, scored and gated on is the fit of the scaled twin. The constant comes from the days the twin is fitted on, never from the days it is scored on. The in-sample fit behind the plan's limit for the Read check is the scaled twin's too, and the planner's chart draws that twin.
2. *Power simulation (§10)* and its placebo cells: every past window scales the donors on its own pre-period.
3. *The read* and its placebo cells (§5.6): the constant comes from the plan's pre-period. Nothing from the test window enters it.

The app, the skill and the validation studies ask the planner for this twin (`donor_scale: "cell_level"`, the value of `api.DONOR_SCALE`). The planner answers with the twin it used (`find_designs` returns `donor_scale`), and the lock step in the app and in the skill copies that answer into the plan as `method.donor_scale = "cell_level"`. A caller that does not ask gets control markets as they are: a page or a script from before this change cannot lock the field, and its plan must still be sized on the twin it will be read with. The app stops with an error if it asked and the answer does not confirm the twin, and its lock step refuses a search result whose settings have changed since the search. The plan page, the plan PDF, the report and the Read page say how the control markets were used. The step is for geo cells only: a national holdout and a vendor split index their series (§13.3), and the crossover has no twin.

**Plans locked before.** A plan without the field is read on the control markets as they are, exactly as it was planned, and its report says so. The shipped geo-cells examples are such plans. `find_designs` makes one when the step is not asked for, and each validation study takes `--donor-scale none`. One run was compared with the code before this change: `calibration_study.py --design cells --unit state --seeds 200 --donor-scale none` prints the same figures, digit for digit.

**Evidence under a season** (`validation/stress_study.py`: the 200 metro panels of §5.7, searched, sized and read with the twin above). Difference from the unchanged panel on the same seed, mean ± standard error; in brackets, the same figure on control markets as they are (§5.7):

| Test period | No effect: estimate, as a share of the cell's sales | True lift 10%: error of the estimate | True lift 25% | True lift = planned MDE |
|---|---|---|---|---|
| surge | **−0.06 ± 0.11** (+1.33 ± 0.16) | −1.2 ± 1.6 (+12.3 ± 2.1) | −0.5 ± 0.6 (+5.0 ± 0.8) | −1.1 ± 1.0 (+8.9 ± 1.6) |
| decline | **−0.01 ± 0.09** (−1.32 ± 0.13) | +0.6 ± 1.2 (−12.5 ± 1.8) | +0.2 ± 0.5 (−5.0 ± 0.7) | +0.8 ± 0.8 (−8.8 ± 1.4) |
| level steps | −0.04 ± 0.25 (−0.38 ± 0.25) | +1.6 ± 3.7 (−3.9 ± 3.5) | +0.7 ± 1.5 (−1.5 ± 1.4) | −0.8 ± 2.7 (+0.3 ± 3.3) |

On the unchanged panel the estimate is +0.14% ± 0.18 of sales with no effect (+0.29 ± 0.18 on control markets as they are), and its error is −1.6% ± 2.6 at a 10% lift (+3.4 ± 2.5), −0.7% ± 1.0 at 25% (+1.3 ± 1.0) and +0.5% ± 1.8 at the planned MDE (+1.0 ± 2.2).

With the ranges calibrated as a locked plan's are (the same panels, ± one standard error; in brackets, control markets as they are, where §5.7 has the figure):

| Test period | No effect: "positive" (nominal 5%) | Lift 10%: range covers the truth / "positive" | Lift 25% | Lift = planned MDE (plan aims at 80%) |
|---|---|---|---|---|
| unchanged | 3.8% ± 1.0 (5.2%) | 95.5% / 68.5% (94.0% / 70.5%) | 99.0% / 98.5% (98.5% / 98.5%) | 97.7% / 91.9% (95.9% / 89.8%) |
| surge | 2.2% ± 0.7 (4.5%) | 96.5% / 56.5% (97.0% / 68.5%) | 98.0% / 97.5% (98.5% / 96.5%) | 96.5% / 86.0% (98.0% / 87.8%) |
| decline | 6.5% ± 1.2 | 93.5% / 63.5% | 98.5% / 97.5% | 95.9% / 89.5% |
| level steps | 3.8% ± 1.0 | 94.5% / 71.0% | 98.5% / 98.5% | 97.6% / 92.1% |

What this shows:

- **The season's error is gone, as far as 200 panels can tell.** The surge moves the estimate by −0.06% ± 0.11 of the cell's sales where it added 1.33%, and the decline by −0.01% ± 0.09 where it took 1.32%. A true 10% lift under the surge reads 1.2% ± 1.6 of the lift below the unchanged panel, where it read 12% above.
- **The honesty checks hold, with one figure to watch.** The ranges cover the truth 93.5% of the time or more, against a nominal 90%. "Positive" with no effect is 2.2% to 3.8% in three of the four test periods, and 6.5% ± 1.2 under the decline: a little over one standard error above the nominal 5%.
- **A small lift under a season is called less often.** A true 10% lift is "positive" in 56.5% of tests under the surge and 63.5% under the decline, against 68.5% on the unchanged panel (on the same panels: 12.0 ± 2.8 and 5.0 ± 2.7 points fewer). On control markets as they are the surge cost 2.0 ± 3.2 points. The likely reading: there the surge pushed the estimate up, which helped a small lift over the line, and that help was the error. What is left is the season's own noise, which the placebo cells meet too, so the ranges widen (§5.7). A lift equal to the planned MDE is still "positive" in 86.0% of tests under the surge and 89.5% under the decline, above the planned 80%.
- **Lasting level steps in a few markets: no measurable change.** That arm's differences are within one standard error of zero with this twin, and within one and a half on control markets as they are. Scaling answers a change in every market, not a change in some.
- **Sizing.** The planner could not size the first design in 28 of the 200 panels, against 53 (§10.1). The median planned MDE of the sized plans is 18.1%, against 17.5%; the two medians are over different sets of plans.

**Evidence with no season** (`validation/calibration_study.py --design cells`: the two-cell panels of §5.6 on 18 weeks of history, placebo calibration on; in brackets, the same panels on control markets as they are):

| Data | Plans with an MDE | Covers zero, no effect (90% nominal) | "Positive", no effect (5% nominal) | Planned MDE detected (80% planned) | Median planned MDE |
|---|---|---|---|---|---|
| 51 states (200 panels) | 179 (162) | 92.8% (94.2%) | 6.2% (3.8%) | 90.5% (80.2%) | 17.5% (15.9%) |
| the same, twin fit judged on daily sales (189 panels; 193) | 171 (153) | 92.9% (93.5%) | 4.0% (2.3%) | 81.3% (81.7%) | 16.2% (17.5%) |
| 250 metros (200 panels) | 172 (147) | 93.2% (92.0%) | 3.8% (5.2%) | 91.9% (89.8%) | 18.1% (17.5%) |

- **Coverage holds.** Every row is within a point and a half of the figure on control markets as they are (one standard error is about 1.3 points), and above the nominal 90%.
- **False positives are at the nominal rate overall, and the state row is the one to watch.** 6.2% ± 1.2 on states (3.8% before) and 3.8% ± 1.0 on metros (5.2% before); 5.0% over the 800 cells of the two rows. Panel by panel, the change from the old twin is +2.5 ± 1.5 points on states and −1.5 ± 1.4 on metros: neither is two standard errors, and they point opposite ways.
- **More short-history plans get an MDE** (179 of 200 against 162 on states, 172 against 147 on metros; §10.1), and a lift of that size is detected at least as often as planned.
- **The comparison of two cells still covers the true difference**: 99.0% with no effect on states and on metros, 99.4% with a lift in one cell (§7.2).

**On a long history the first design's planned MDE is further off** (`validation/selection_study.py`, §10.1). With 32 weeks of history, real tests detect a lift equal to the planned MDE of the design ranked first 65.8% ± 2.4 of the time, against 71.0% ± 2.3 on control markets as they are and the 80% the plan promises. The same design's estimate leans less (above the truth by 5.1% ± 2.3 of the lift, against 9.5% ± 2.2), and its false positives are at the nominal rate (4.5% and 5.0%, against 5.8% and 6.5%). So with this twin the estimate is nearer the truth, and an older weakness of the planner shows more plainly: it puts the smallest of five planned MDEs first. §10.1 has the table and what is open.

**What this rests on.**

- It is no longer the model that GeoLift fits by default. The gating comparison of §12 stays on control markets as they are and keeps checking the engine; this step rests on FOSIT's own simulations, as the national holdout does.
- The evidence is synthetic: two cells, one surge shape and its mirror image, level steps, sales histories of 18 and 32 weeks. Three or more cells and real seasons are not measured.
- `tests/test_donor_scale.py` holds the behaviour: what the planner answers, that the search's fit is the read's fit for the locked twin, that the app, the skill and the schema carry the field, and that a plan without it reads as before.

---

## 5. Uncertainty: conformal inference

> **In plain English:** To decide whether a lift is real, we ask: "If the ads had done nothing, how unusual would this gap be?" We answer by shuffling time. We slide the whole timeline around and check how often a gap this big shows up by chance. No bell-curve assumptions.

We use the conformal inference procedure of Chernozhukov, Wüthrich & Zhu (2021), as implemented for ASCM in `augsynth` and used by GeoLift.

### 5.1 Testing a hypothesized effect

To test $H_0: \tau_t = \tau_0$ for all $t \in \mathcal W$ (a constant daily effect $\tau_0$ on the average treated geo):

1. Subtract the hypothesized effect: $Y^{(\tau_0)}_{1t} = Y_{1t} - \tau_0 \cdot \mathbb 1[t \in \mathcal W]$.
2. Refit the ASCM weights on **all $T$ periods** (pre and window), treating the adjusted series as untreated, with $\lambda$ held fixed.
3. Compute residuals $\hat u_t = Y^{(\tau_0)}_{1t} - \hat Y_{1t}(0)$ for $t = 1..T$.
4. Test statistic (two-sided, average effect): $S(\hat u) = \left| \sum_{t \in \mathcal W} \hat u_t \right|$. A one-sided variant ($-\sum$ or $+\sum$) is available and must be chosen in the plan.

   *Note on GeoLift.* An earlier draft of this document said this statistic matched GeoLift's `stat_test = "Total"`. **It doesn't.** GeoLift's two-sided statistic is $\sum_{t \in \mathcal W} |\hat u_t|$, the $q=1$ statistic of Chernozhukov et al. It tests "no effect on any day", so day-to-day noise counts against detection and it has much less power against a steady lift. Its test-inversion intervals can even exclude the point estimate. FOSIT's question is "did the ads add orders on average over the window?", which $|\sum \hat u_t|$ answers directly, and its calibration is verified (§5.5). `sum_abs` is available as an option and is what the GeoLift comparison uses (§12).
5. **Moving-block permutations** (default): for each shift $j = 0..T-1$, circularly shift the residual series, $\hat u^{(j)}_t = \hat u_{(t+j) \bmod T}$, and recompute $S$. Circular shifts keep autocorrelation intact, which is why we shift instead of shuffling individual days. See [§5.5](#55-permutation-scheme-why-moving-block) for why this is the default.
6. $p(\tau_0) = \frac{1}{T}\sum_{j=0}^{T-1} \mathbb 1\left[S(\hat u^{(j)}) \ge S(\hat u)\right]$. A shift counts when its statistic is at least the observed one, with a $10^{-9}$ relative tolerance for floating-point ties. A p-value equal to α is rejected.

The **p-value reported for a cell** is $p(0)$: how surprising the observed gap is if the ads did nothing.

### 5.2 Confidence intervals by test inversion

The $(1-\alpha)$ interval is the set of $\tau_0$ values that are **not** rejected: $\{\tau_0 : p(\tau_0) > \alpha\}$. We search a grid centered on $\hat\tau$, widen it until both ends are rejected, then refine each endpoint by bisection to a tolerance of 0.5% of the interval width. We report **90% and 95%** intervals. The plan locks which one drives the verdict (default 90%, $\alpha = 0.10$, matching GeoLift's default).

### 5.3 Assumptions (stated, not hidden)

Validity needs (a) the ASCM model to be approximately correct, so residuals are stationary and weakly dependent, and (b) no anticipation and no spillover from treatment into control geos. (a) is probed by the pre-period fit check. (b) is probed by the leakage check and the user's external-shocks confirmation ([§11](#11-honesty-checks-read)).

### 5.4 Resolution of p-values

With $T$ periods the smallest possible p-value is $1/T$. Daily data with 84 pre + 35 window days gives $1/119 \approx 0.008$. Weekly data with 16 pre + 5 window weeks gives $1/21 \approx 0.048$. Weekly designs can still clear $\alpha = 0.10$ but not by much, and the UI warns about this.

### 5.5 Permutation scheme: why moving-block

> **In plain English:** There are two ways to shuffle time. One is more likely to call a real effect a win. The other is right about how sure it is. We default to the one that's right about how sure it is, and we show the evidence.

The alternative is **iid permutations**: shuffle individual days at random, with 1,000 seeded draws. That's GeoLift's default (`conformal_type = "iid"`). It assumes residuals are exchangeable across days, which daily sales data usually aren't, because a good or bad week spills over into the next.

We measured both on 500 simulated panels with known truth. Each panel had 100 geos, 10 treated, 84 pre-period days, a 28-day test and 7 days of cooldown. Half had no effect and half had a 10% lift. Daily sales followed a latent factor model with persistent shocks (`core/fosit/synthetic.py`):

| Scheme | 90% interval covers truth | 95% interval covers truth | False positives at α = 0.10 |
|---|---|---|---|
| **Moving-block (default)** | **92.2%** | **95.4%** | **8.0%** |
| iid (1,000 draws) | 87.4% | 92.0% | 12.8% |

iid detects more lifts, but it overstates its certainty: about 1 in 8 null tests come out "significant" instead of 1 in 10. FOSIT's whole purpose is to be the number a CFO can trust, so **moving-block is the default.** iid stays available as a locked plan option for analysts who want GeoLift's default, and every report states which scheme was used. `tests/test_recovery.py` re-runs this comparison on every change (200 panels) and nightly (500).

**The cost is power, and here's why.** Under each hypothesis the model is refit on all $T$ periods, which exactness requires. The refit absorbs part of a real effect. In one diagnostic case, about 70% of a 20% lift was absorbed before the permutation step. Circular shifts that overlap the real window then look almost as extreme as the observed one. **A longer pre-period is the main lever:** in a 40-panel simulation, power to detect a 20% lift rose from 75% with 12 weeks of history to 100% with 26 weeks. FOSIT therefore recommends using up to 26 weeks of pre-period when the history allows.

### 5.6 Placebo calibration

> **In plain English:** Before trusting a range, we test the method on fake cells: groups of markets that got no ads, over the very same dates. If the method finds "effects" in those fake cells more often than it should, we widen the real range until it doesn't. Ranges only ever get wider, never narrower.

**Why.** Conformal inference (§5.1) is exact when the gap between a cell and its twin behaves the same in every stretch of time. Real twins drift: a cell and its donors respond a little differently to slow-moving shocks, and when the donor pool is small the twin can't fully cancel that. A slowly wandering gap is largest at the ends of the series, and the test window *is* the end of the series. So the post-period looks more extreme than a typical stretch for reasons that have nothing to do with the ads. We found this when planning on synthetic data exactly as the app does (market search, then the design with the best sensitivity): nominal 90% ranges held zero with no effect only **83% to 86%** of the time on state-level panels and **88%** on metro-level ones, with false "positive" verdicts at **5.5% to 12.0%** against a nominal 5% (the "before" figures in the table below). More history, a different ridge penalty and per-market linear trends did not fix it (per-market trends over-corrected, tripling the range).

**Procedure** (`core/fosit/placebo.py`). For each cell and KPI:

1. Draw $P$ placebo cells (default 40, locked in the plan as `method.placebo_calibration`), each a random set of markets from the cell's donor pool (the control markets; for a national holdout, the campaign markets on indexed series, §13.3) of the same size as the real cell (at most half the pool). Draws are seeded from the plan's seed, cell and KPI, so the read is reproducible.
2. For each placebo, build its twin from the rest of the pool with exactly the estimator of §4 (λ by cross-validation), fitted on the plan's pre-period, and record its mean error over the plan's measurement window divided by its pre-period residual SD: $z_p = \bar{\hat u}_{p,\mathcal W} / \mathrm{sd}(\hat u_{p,\text{pre}})$.
3. For level $1-\alpha$, let $q$ be the $\lceil (P+1)(1-\alpha) \rceil$-th smallest $|z_p|$ (infinite if there are too few placebos). The placebo range for the real cell is $\hat\tau \pm q \cdot \mathrm{sd}(\hat u_{\text{pre}})$.
4. **Report the hull** of the conformal range (§5.2) and the placebo range. The reported p-value is the larger of the conformal p-value and the placebo p-value $\big(1 + \#\{p : |z_p| \ge |z|\}\big)/(P+1)$, so it agrees with the range.

The power simulation (§10) applies the same rule: a placebo window counts as "detected" only if it also clears the placebo range, with $q$ computed from placebos over the most recent placebo window. So the planned MDE already includes this check.

**What it costs and buys** (`validation/calibration_study.py`, plans made exactly as in the app; with no effect and with lift = the planned MDE):

| Data · design | Plans with an MDE | Covers zero, no effect: before → after (90% nominal) | "Positive", no effect: before → after (5% nominal) | Planned MDE detected, after (80% planned) | Median planned MDE, before → after |
|---|---|---|---|---|---|
| 51 states · two cells (200 panels, 400 cells) | 179 | 82.8% → **92.8%** | 12.0% → **6.2%** | 90.5% | 17.5% → 17.5% |
| the same, twin fit judged on daily sales (189 panels, 378 cells) | 171 | 85.7% → **92.9%** | 8.2% → **4.0%** | 81.3% | 16.2% → 16.2% |
| 51 states · national holdout (200 panels) | 137 | 83.0% → **93.0%** | 7.5% → **1.5%** | 81.8% | 13.8% → 13.8% |
| 250 metros · two cells (200 panels, 400 cells) | 172 | 88.0% → **93.2%** | 5.8% → **3.8%** | 91.9% | 17.5% → 18.1% |
| 250 metros · national holdout (200 panels) | 106 | 88.0% → **94.0%** | 5.5% → **3.0%** | 91.5% | 16.2% → 18.1% |

The two-cell rows are plans as the app makes them now: searched, sized and read with each control market at the cell's level (§4.6). With a panel as the unit, the standard error of a false-positive figure is about 1.0 to 1.2 points after calibration, and of a coverage figure about 1.3. So the two-cell false positives, 6.2% on states and 3.8% on metros, are each about one standard error from the nominal 5%, on opposite sides; over the 800 cells of the two rows they are 5.0%. The same plans on control markets as they are (plans locked before 2026-12-04) are in §4.6.

The planned sensitivity moves little (the metro holdout most, from 16.2% to 18.1%): the placebo range binds mostly in the null cases it was built for. The head-to-head (§7.2) was already conservative (its joint region covered the true difference 97% to 99% of the time on the state panels), so it is not recalibrated. Planning takes about twice as long (the placebo cells are extra fits).

**How to read the table.** All plans stand on 18 weeks of history. On so short a file the planner cannot size every design (§10.1): "plans with an MDE" counts the panels where it could, in the run with calibration. A plan with no MDE is read with no effect only, so it is in the first two result columns and not in the last two.

**This table was restated on 2026-12-04**, for four reasons:

1. *Plans with no MDE.* Until then the study counted such a plan as a 30% MDE and read it with a 30% lift. That put easy detections into "planned MDE detected" and 30% entries into the median. The last two columns printed before were 85.5% and 21.2% → 20.0% (states, two cells), 86.5% and 19.4% (states, holdout), 91.7% and 25.6% (metros, two cells), 90.0% and 20.6% → 30.0% (metros, holdout).
2. *The first row was older than the weekly fit gate* (§9.3, 2026-11-09). At this size (about 6,500 orders a day in two cells) the planner now judges the twin on weekly totals. Every panel then gets a design (193 of 200 before), and plain ranges are worse before calibration: 10.5% false positives against 7.3% (with control markets as they are; point 4). With calibration they held (3.8%). The second row is the same study with the fit judged on daily sales; on control markets as they are, its first two result columns were exactly the ones printed before (83.7% → 93.5%, 7.3% → 2.3%).
3. *The metro rows had 60 panels* and now have 200. They printed 85.8% → 92.5% and 8.3% → 5.8% (two cells), 85.0% → 88.3% and 6.7% → 5.0% (holdout).
4. *The two-cell rows follow the new default twin* (§4.6). With points 1 to 3 applied and control markets as they are, they read: states 162 plans with an MDE, 83.2% → 94.2%, 10.5% → 3.8%, 80.2%, 15.6% → 15.9%; the same with the fit judged on daily sales (193 panels) 153, 83.7% → 93.5%, 7.3% → 2.3%, 81.7%, 16.9% → 17.5%; metros 147, 86.8% → 92.0%, 8.0% → 5.2%, 89.8%, 17.5% → 17.5%. The holdout rows do not change: a holdout does not use this step.

Plans locked before this check existed (no `method.placebo_calibration`) are read exactly as locked, with plain conformal ranges, and the report says so.

### 5.7 When the test period is not like the history

> **In plain English:** FOSIT's own test panels have a future that looks like the past. A real test often runs into a season. We changed the test period on purpose and measured what the read does. False alarms stay rare and the ranges still cover the truth, but the best estimate moved: when sales everywhere rose during the test, a geo-cells read showed a little too much effect, and when they fell, a little too little. That is how a plan locked before 2026-12-04 reads. A new plan first brings every control market to the cell's size (§4.6), and on the same panels the error went away.

The calibration evidence above comes from `synthetic.make_panel`, a factor model whose test period is drawn the same way as its history. An independent review (docs/REVIEW.md) changed the panels and found estimates running high when a holiday-style surge fell in the test window. `validation/stress_study.py` repeats that with a paired design: a test is planned on the history only, so one plan serves the unchanged panel and every panel that differs only in the test window, and the difference is taken panel by panel.

**Which plans these tables describe.** The tables in this section are for control markets as they are: the twin of every plan locked before 2026-12-04, and of the studies with `--donor-scale none`. The same panels with the twin that new plans use are in §4.6.

Setup: 250 metro areas, two cells, planned as the app planned until 2026-12-04 (18 weeks of history, a 4-week test, a 1-week cooldown, 40 placebo cells), 200 panels. The surge starts on day 10 of the test, is full 10 days later, and has an amplitude of about N(0.4, 0.12) per market. The decline is its mirror image. The steps are lasting level changes of exp(N(0, 0.2)) in a tenth of the markets at a random date, which change the history too, so that arm is planned again. Mean ± standard error; in brackets, the difference from the unchanged panel on the same seed. In 53 of the 200 panels the planner could not size the top design (it cannot see a lift under 50%); those panels have no "planned MDE" entry, and the median planned MDE of the other 147 is 17.5%. (Until 2026-12-04 `calibration_study.py` put 30% in place of a missing MDE, which is why it reported a higher median on the same panels; its figures are restated in §5.6.)

| Test period | No effect: estimate, as a share of the cell's sales | True lift 10%: error of the estimate | True lift 25% | True lift = planned MDE |
|---|---|---|---|---|
| unchanged | +0.29% ± 0.18 | +3.4% ± 2.5 | +1.3% ± 1.0 | +1.0% ± 2.2 |
| surge | +1.62% ± 0.24 (**+1.33 ± 0.16**) | +15.7% ± 3.3 (**+12.3 ± 2.1**) | +6.3% ± 1.3 (**+5.0 ± 0.8**) | +9.9% ± 2.8 (**+8.9 ± 1.6**) |
| decline | −1.04% ± 0.22 (**−1.32 ± 0.13**) | −9.1% ± 3.0 (**−12.5 ± 1.8**) | −3.7% ± 1.2 (**−5.0 ± 0.7**) | −7.8% ± 2.6 (**−8.8 ± 1.4**) |
| level steps | −0.09% ± 0.19 (−0.38 ± 0.25) | −0.6% ± 2.7 (−3.9 ± 3.5) | −0.2% ± 1.1 (−1.5 ± 1.4) | +0.8% ± 2.5 (+0.3 ± 3.3) |

Orders stay whole numbers in every arm. A changed day's sales are rounded up or down at random, in proportion to the fraction, so each market keeps the full change on average. Until 2026-12-04 the study rounded to the nearest whole number, which took most of the rise away from a market that sells one order a day (1.4 rounds to 1); About a third of the 250 metro areas here sell under 3 a day. The figures above and below are from the corrected study. They moved little: the surge's paired difference was +1.32 and is +1.33.

With the ranges calibrated as a locked plan's are (the same 200 panels, unchanged and surge):

| Test period | No effect: "positive" (nominal 5%) | Lift 10%: range covers the truth / "positive" | Lift 25% | Lift = planned MDE (plan aims at 80%) |
|---|---|---|---|---|
| unchanged | 5.2% | 94.0% / 70.5% | 98.5% / 98.5% | 95.9% / 89.8% |
| surge | 4.5% | 97.0% / 68.5% | 98.5% / 96.5% | 98.0% / 87.8% |

What this shows:

- **The error is a fixed amount of sales, not a share of the effect.** The surge adds about 1.3% of the cell's sales to the estimate with or without a real effect, and the decline takes the same amount away. So it matters for small lifts (a true 10% reads as about 11%) and little for large ones.
- **Why.** The geo-cells estimator removes the level difference between a cell and its twin with an additive fixed effect on raw sales (`core/fosit/ascm.py::_demean`). Before the test the twin's weighted donors sat 5.2% below the cell's level on average. A rise in every market's sales scales the cell's whole level but only the twin's weighted part, so the twin misses the rise on the gap: gap × rise ≈ 5.2% × 23% (the surge's average over the read window) ≈ 1.2% of sales. Across panels the product (gap × rise) and the surge's error correlate at +0.61, and the mirror-image decline flips the sign.
- **The honesty checks hold.** False positives stay at the nominal rate and the calibrated ranges cover the truth at least as often as planned: placebo cells meet the same surge, so the ranges widen with it. Detection at the planned MDE is 88% to 90% against a planned 80%, so the planned MDE is not optimistic on these panels.
- **Lasting level steps in a few markets** move the estimate little; the differences are within about two standard errors.

What this means for a decision: a geo-cells result from a plan locked before 2026-12-04, from a test that ran into a season the history does not have (a holiday peak, a sale, a slump), carries an extra error of about one twentieth of the market-wide change in sales, in the direction of that change (§15). The national holdout and the vendor split work on indexed series (§13.3) and are not expected to have it; that is not yet measured. A new geo-cells plan brings each donor to the cell's level, and on the same panels the surge then moved the estimate by −0.06% ± 0.11 of sales where it added +1.33% (§4.6).

```
python validation/stress_study.py --seeds 200 --workers 6 --donor-scale none                      # point estimates, all four arms
python validation/stress_study.py --seeds 200 --workers 6 --donor-scale none --scenario surge --coverage --grid-scan
python validation/stress_study.py --seeds 200 --workers 6                                          # §4.6: the twin of new plans, point estimates
python validation/stress_study.py --seeds 200 --workers 6 --coverage --grid-scan                   # §4.6: the same, calibrated ranges
```

About 20 to 30 seconds a panel on one core for point estimates (10 to 12 minutes for 200 panels on 6 cores), and about twice that with calibrated ranges. The second and the fourth command also report the comparison scan quoted in §7.2. `.github/workflows/validation.yml` runs the study on manual dispatch.

---

## 6. Business metrics

> **In plain English:** We turn "the twin says sales would have been X" into money. How many extra orders and dollars, what each extra order cost (iCPA), and how many dollars came back per dollar spent (iROAS). Every number comes with a range, not just a single figure.

Per cell $k$ and KPI, with $\hat\tau$ and interval $[\tau_L, \tau_U]$ from §4–5:

| Metric | Estimate | Interval | Notes |
|---|---|---|---|
| Incremental orders / revenue | $\hat\Delta = n_k T_1 \hat\tau$ | $[n_k T_1 \tau_L,\ n_k T_1 \tau_U]$ | Totals over the measurement window |
| Counterfactual total | $\hat B = n_k \sum_{t\in\mathcal W} \hat Y_{1t}(0)$ | — | "What would have happened" |
| Lift % | $\hat\Delta / \hat B$ | $[\Delta_L/\hat B,\ \Delta_U/\hat B]$ | Counterfactual treated as fixed; documented simplification |
| Spend $S_k$ | Sum of the cell's spend in the spend file over $\mathcal W$ | — | Observed, no uncertainty. Includes spend that leaked outside the cell's geos, because it was still spent. |
| **iCPA** | $S_k / \hat\Delta_{\text{orders}}$ | $[S_k/\Delta_U,\ S_k/\Delta_L]$ if $\Delta_L > 0$ | If $\Delta_L \le 0$ the upper bound is **unbounded** and shown as "no upper limit: we can't rule out zero incremental orders." |
| **iROAS** | $\hat\Delta_{\text{revenue}} / S_k$ | $[\Delta_L/S_k,\ \Delta_U/S_k]$ | Can be negative |
| Incremental orders per $1,000 | $1000\,\hat\Delta_{\text{orders}}/S_k$ | linear in interval | Well-behaved even near zero. Used for head-to-head |

Mapping intervals through a monotone function (like $S/\Delta$) preserves coverage, so these intervals are exact consequences of the §5 intervals.

---

## 7. Head-to-head

> **In plain English:** Cell 1's iCPA was $42 and Cell 2's was $55. Is Cell 1 really cheaper, or could that gap be luck? We build a range for the *difference*. If the range includes zero, we say so plainly: on this evidence, you can't tell them apart.

### 7.1 What is compared

For every pair of cells $(a, b)$ and each KPI:

- **Δ iROAS** $= \text{iROAS}_a - \text{iROAS}_b$
- **Δ incremental orders per $1,000** (linear, always defined)
- **Δ iCPA** $= \text{iCPA}_a - \text{iCPA}_b$, plus the **iCPA ratio**. Reported with an interval when both cells' incremental-orders intervals exclude zero. Otherwise we show "not defined: at least one cell can't be distinguished from zero orders" and point to the orders-per-$1,000 comparison.

### 7.2 Method (our choice, and why)

**Choice: joint conformal confidence region, projected onto each comparison.**

The two cells share the same days, the same control pool, and the same national shocks, so their estimation errors are **correlated**. Treating them as independent would get the uncertainty of the difference wrong. Our approach keeps that correlation by permuting both cells **with the same time shift**:

1. For each cell, compute residual series $\hat u^{a}(\tau_a)$ and $\hat u^{b}(\tau_b)$ over a grid of hypothesized effects. Each grid point is one more refit of the kind §5.2 uses, with λ fixed. Each cell's refit depends only on its own hypothesis, because the donor pools are the shared control geos only.
2. For each pair $(\tau_a, \tau_b)$, compute the joint statistic
   $$S_{\text{joint}} = \max\left( \frac{|\sum_{\mathcal W} \hat u^a_t|}{\hat\sigma_a},\ \frac{|\sum_{\mathcal W} \hat u^b_t|}{\hat\sigma_b} \right)$$
   where $\hat\sigma$ is each series' full-sample residual SD (the same under every shift, so the scaling doesn't change the permutation logic).
3. Apply the **same** permutation (circular shift $j$, or the same iid draw if the plan locks iid) to both residual series, recompute $S_{\text{joint}}$, and get $p(\tau_a, \tau_b)$ as in §5.1.
4. Joint $(1-\alpha)$ region: $R = \{(\tau_a, \tau_b) : p > \alpha\}$.
5. Interval for any comparison $f$ (Δ iROAS, Δ iCPA, ratio): $[\min_R f,\ \max_R f]$. Each cell's grid starts with 41 hypothesized effects spanning its widest reported interval plus 25% on each side, so endpoints are accurate to about 1/40 of that span. **The region must close inside both grids.** The joint region is wider than each cell's own interval at the same level (on `examples/vendor_split`, 1.7 times as wide at 95%), so it can reach the grid's edge. When it does at the widest level, the grid grows on that side by 40 points at the same step, keeping its points, up to three times. A level whose region still reaches an edge, or a side where the cell's own interval has no end, gets **no interval** ("not defined") and no "distinguishable" call: a region cut off at the edge would print as a range that is narrower than the test supports. Δ iCPA and the iCPA ratio are reported only if every point in the region has positive incremental orders for both cells. Implementation: `core/fosit/read.py::head_to_head`, `core/fosit/conformal.py::extend_grid`.

   *Correction (2026-12, from an independent review).* Until this change the grid never grew, and a region that reached its edge was read as if it ended there. The error ran one way: a range too narrow, so a false "distinguishable". On `examples/vendor_split` the 95% range of the difference in orders per 1,000 spent printed as 3.6 to 110.1; it is −10.0 to 110.1. Plans locked by the app or the skill (α = 0.10, with 90% and 95% reported) decide on the 90% region, which closed inside the first grid in all three shipped examples, so their decisions did not change. A plan with α = 0.05, or with 90% as its only reported level, decided on a region that could be cut off: `examples/vendor_split` at α = 0.05 said "distinguishable" and now says "not distinguishable". `tests/test_head_to_head.py` holds these cases. On 200 synthetic two-cell panels planned as the app planned at the time (`validation/stress_study.py --donor-scale none --coverage --grid-scan`), the 90% region reached the first grid's edge in 27 panels with no effect in either cell and in 82 with a 25% lift in one cell. The decision changed in none of the first and in 5 of the second (67.5% "distinguishable" before, 65.0% now): the old call pointed the right way there, but the test did not support it at the stated level. With the twin that new plans use (§4.6; the same command without `--donor-scale none`) the region reached the edge in 35 and 91 panels, and the decision changed in none and in 4 (61.5% "distinguishable" on the first grid alone, 59.5% with the grid grown).

**Properties:** valid for all comparisons at once, preserves cross-cell correlation, and uses the same machinery as the per-cell results. Projection is **conservative**: intervals for the difference are somewhat wider than a test built for one specific difference. This is deliberate. FOSIT should be slow to declare a winner between two vendors.

**Considered and not chosen as primary:**

- *Placebo-in-time:* rerun the full analysis on fake test windows inside the pre-period and use the joint distribution of placebo "effects" as the error distribution. It's intuitive and keeps correlation, but a 12-week pre-period gives very few non-overlapping windows. It's shown under "Look under the hood" as a **sensitivity check** when there are at least 20 placebo windows.
- *Bootstrap over geos:* resampling geos breaks the synthetic-control structure (weights are fit to specific donors), and its validity for SCM isn't well established. Not used.

### 7.3 What a head-to-head difference does and does not mean

Cells run in **different markets.** A difference between cells is the difference of *(vendor × those markets)*, not of vendors alone. Market selection balances cells on volume, share of national sales, population, trend, and seasonality ([§9](#9-market-selection-plan)) to make this as fair as possible, but no design removes it fully. Every head-to-head report carries this sentence. A rotation design (swap markets in a second wave) is on the roadmap.

---

## 8. Verdicts

> **In plain English:** Every cell gets one of four labels. "No detectable lift" and "inconclusive" are different. The first means we can rule out an effect big enough to matter. The second means the test can't tell either way. Both are honest answers, and both are useful.

The decision level $\alpha$ (default 0.10) and the **meaningful effect** $\delta^*$ are locked in the plan. $\delta^*$ is the incremental-orders (or revenue) total that would hit the user's **target iCPA** (or **break-even iROAS**), computed from the cell's actual spend: $S_k / \text{target iCPA}$ orders, or $S_k \times$ break-even iROAS revenue. If the user gives neither, $\delta^*$ is the cell's **planned MDE** (`decision.planned_mde_lift`, locked in the plan so it can't be redefined after the results are in) times the twin's counterfactual over the ads-on days.

| Verdict | Rule (using the $(1-\alpha)$ interval $[\Delta_L, \Delta_U]$) |
|---|---|
| **Positive lift** | $\Delta_L > 0$ |
| **Negative lift**, investigate | $\Delta_U < 0$ (unusual for ads. Check for data or leakage issues.) |
| **No detectable lift** | $\Delta_L \le 0 \le \Delta_U$ **and** $\Delta_U < \delta^*$: any lift is too small to meet the target |
| **Inconclusive** | $\Delta_L \le 0 \le \Delta_U$ **and** $\Delta_U \ge \delta^*$: the test can't rule out a worthwhile effect. **Or** $\Delta_L \le 0 \le \Delta_U$ and $\delta^*$ is not defined (see "A locked target needs the spend" below). **Or** a blocking honesty check failed ([§11](#11-honesty-checks-read)). |

Head-to-head verdict: "**{a} vs {b}: distinguishable**" if the Δ interval excludes zero, otherwise "**not distinguishable on this evidence**."

**What the answer may say.** $\delta^*$ from a target is a statement about money; $\delta^*$ from the planned MDE is only the size of effect the test was built to see. So the answer in plain words (`core/fosit/explain.py`) says "did not pay off" and "do not spend more" for a "no detectable lift" only when the plan locked a target and the read used it. With the planned MDE as the basis it says that the test found no effect of that size, and gives the cost per extra order that the range still allows, for the reader to compare with their margin. A "positive" verdict is never worded as "works": extra orders are not yet a profit, so the answer shows the cost per extra order and, when the result has it, the extra revenue for each 1 of spend. Each cell's result records which basis was used (`meaningful_basis_kind`).

**A locked target needs the spend.** A target gives $\delta^*$ only together with the cell's actual spend $S_k$. When the plan locked a target and the read has no spend for a cell (no spend file, or no spend rows for that cell), $\delta^*$ is **not defined** for that cell, and FOSIT does not put the planned MDE in its place. "Positive" and "negative" do not use $\delta^*$, so they stand. A range that includes zero is **inconclusive**, because "no detectable lift" needs $\Delta_U < \delta^*$. The read says so in a check row ("Worthwhile effect"), in the verdict's reason and in the answer, which asks for the spend file. Loading the spend file gives the verdict that the plan locked.

*Why (decided 2026-12-03).* Until then the read used the planned MDE when the spend was missing, and did not say so. The planned MDE is a different threshold from the one the plan locked, and it can give a firmer verdict. Example: `examples/vendor_split` with a target iCPA of 60 locked. Vendor B's 90% range is −3,673 to 3,756 extra orders. With the spend file, $\delta^* = 200{,}000 / 60 = 3{,}333$ orders, below the top of the range, so the locked rule says "inconclusive". Without the spend file the old read compared with the planned MDE (5,445 orders) and said "no detectable lift": a firm "no" that the locked rule does not give. A verdict must not depend on which files were loaded, except to become less sure.

**An early read gets no verdict.** A read before the plan's end (§11.1) is an **early read**, and the Timing check is blocking for it (§11): every cell is **inconclusive**, no comparison is called ("too early"), and the answer in plain words is "it is too early to tell … do not decide yet". The estimates and ranges for the days so far are shown, labelled as an early read. The verdict that those days alone would give is kept in the result as `provisional_verdict` (comparisons: `provisional_distinguishable`), with the date of the read (`read_on`), for the record and for the study below; no screen shows it. The read at the plan's end is not changed by earlier looks.

*Why.* A locked plan has one read. Each extra look is one more chance for noise to give a "positive". `validation/early_read_study.py` plans 200 two-cell tests as the app does (250 metro areas, a 28-day test with a 7-day cooldown, 40 placebo cells; 172 could be sized, median planned MDE 18.1%) and reads each one at days 10, 14, 18, 21 and 28 and at the planned end, with the verdict rule applied to the days so far. In brackets: the same study on control markets as they are (plans locked before 2026-12-04, §4.6; 147 sized, 294 cells).

| With no effect (344 cells; nominal 5%) | Cells called "positive" |
|---|---|
| The planned read alone | 3.5% ± 1.0 (4.4% ± 1.2) |
| One early look (day 10, 14, 18, 21, 28) | 6.7%, 6.4%, 4.7%, 5.8%, 4.7% (3.1%, 4.4%, 4.4%, 5.8%, 5.8%) |
| Any of the five early looks | 12.2% (8.8%) |
| Any weekly look (days 14, 21, 28) or the planned read | 10.8% (8.2%) |
| "Positive" at an early look, and not at the planned read | 9.3% (4.8%) |

Each look on its own is near the nominal rate: every single figure is ± 1.0 to 1.3, and the two earliest looks are the highest, at 6.7% and 6.4%. Taking the first "positive" from several looks is not: it gives about three times the planned read's false positives (about twice on control markets as they are). With a real lift equal to the planned MDE in one cell, 1.2% of those cells got "no detectable lift" at some early look (3.4%), and 0.6% got it and then "positive" at the planned read (1.4%). Early looks did not lack power on these panels (about 98% "positive" at that lift, against 91.9% at the planned read, whose last week is a cooldown that the study gives no lift), so the rule costs waiting time and nothing else. FOSIT has no rule for planned early looks at a stricter level (alpha spending); such a rule would have to be locked in the plan.

```
python validation/early_read_study.py --seeds 200 --workers 6        # about 10 minutes on 6 cores
python validation/early_read_study.py --seeds 200 --workers 6 --donor-scale none     # the figures in brackets
```

**Multiplicity:** the plan names one **primary** metric (default: head-to-head Δ iCPA on orders, or Δ iROAS if revenue is primary). Everything else is labelled *secondary*. We don't adjust secondary intervals, and we say so.

**Three or more cells.** Each cell's verdict uses its own 90% range, so with no effect each cell has about a 5% chance to read "positive", and each pair of cells about a 10% chance to read "distinguishable". With $K$ cells the chance that at least one cell reads "positive" by luck is at most $K \times 5\%$ (15% for three), and there are $K(K-1)/2$ comparisons. FOSIT does not adjust the ranges for this (no Bonferroni or Holm step): every read with three or more cells says so in a note, with these numbers, and the reader should ask more of a single "positive" among many cells. An adjusted rule would have to be locked in the plan; it is an open decision.

---

## 9. Market selection (Plan)

> **In plain English:** We search thousands of ways to split your markets into one group per vendor plus a shared control group. We keep the splits where (1) each group's twin tracks it well, and (2) the groups are fair to each other: similar size, similar share of your sales, similar population, similar trends. A fair split matters as much as a precise one. Otherwise the "winning" vendor might just have had the better markets.

### 9.1 Inputs

KPI history, number of cells $K$ (default 2), excluded geos, per-cell share-of-national-KPI bounds $[s_{\min}, s_{\max}]$ (defaults 3%–15%), minimum control share (default 50% of national KPI), geo attributes (population, from Census, or user-supplied).

### 9.2 Candidate generation: stratified randomized search

1. Compute per-geo features over the pre-period: KPI share of national, population, trend (last-4-weeks ÷ first-4-weeks), seasonality correlation with the national series, and revenue per order (if revenue exists).
2. Sort eligible geos by KPI volume and form **strata** of $K+1$ adjacent geos (similar size).
3. To build one candidate design: draw a target share per cell in $[s_{\min}, s_{\max}]$. Pick strata in a uniformly random order, skipping a stratum whose largest geo would push a cell past $s_{\max}$. In each chosen stratum, **randomly** assign one geo to each cell and leave the rest in control. Stop when every cell reaches its target share.
4. Repeat with a seeded RNG (default 2,000 candidates). The seed is locked in the plan, so anyone can regenerate the same candidates.

Randomizing within strata gives balance by construction and means **no one hand-picked the markets.** It also limits overfitting to noise in the pre-period.

**Markets that are too large for a cell.** "Eligible" in step 2 leaves out any market with more than $s_{\max}/2$ of the KPI (7.5% with the default $s_{\max}$ = 15%), so that no single market dominates a cell. Such a market is never in a cell: in a geo-cells test it is always a control market, and the result holds no evidence of how the ads work there (§15, external validity). On the app's sample data that is New York among the metro areas (14% of sales), and Florida and California among the states (27% together). The search returns these markets (`too_large`: the limit, each market's share and their total), and the planner, the skill's design list, the plan page and the report page name them. A plan keeps the list in its appendix. In a national holdout the same rule keeps large markets out of the holdout, which is the intent there.

### 9.3 Scoring

- **Eligibility:** a geo can be a treatment candidate only if it isn't excluded, is treatment-eligible (non-CBSA remainders aren't by default), has nonzero KPI on at least half the pre-period days, and holds at most half of $s_{\max}$ on its own, so no single market dominates a cell.
- **Fit (holdout):** for each cell, fit on the pre-period minus its final $H$ days ($H$ = shortest planned test length), forecast those $H$ days, and compute nRMSE. The holdout keeps us from rewarding designs that only *look* good in-sample. For speed this runs in two stages. Every candidate that passes the share and balance gates is screened with plain synthetic control. The best 60 are then re-scored with full ASCM (λ by cross-validation), and that score is the one reported and gated. In a geo-cells search both stages use the twin of §4.6: each control market is first brought to the cell's level, with the constant taken from the days the twin is fitted on and not from the $H$ days it is scored on.
- **Balance:** for each feature, the relative gap between cells, $|f_a - f_b| / \text{mean}(f_a, f_b)$ (for $K>2$, max over pairs). Balance score = the largest gap. Default gate: ≤ 10%.
- **Gates:** share bounds, control share, fit ≤ threshold (default holdout nRMSE ≤ 10%), balance ≤ 10%.
- **Small advertisers: fit judged on weekly totals.** A daily fit score can't tell a bad twin from small numbers. A group selling 80 orders a day swings about 11% from day to day by chance alone ($1/\sqrt{80}$), so even a perfect twin fails a 10% daily gate. Those swings cancel over a test of several weeks, which is the scale results are read at. So when the smallest group a design may have would sell fewer than 400 orders a day (the share minimum × national orders over the last 12 weeks; below that, chance alone is over 5% a day), fit is judged on **weekly totals**: the twin's daily misses are summed over 7-day blocks ending on the last day and compared with seven days of sales. A twin that drifts away still fails; day-to-day chance no longer does. The planner chooses automatically (`fit_period: auto`), or the user can force day or week. The choice is locked in the plan (`thresholds.pre_fit_period`), and the Read module's pre-period check uses the same rule. **Only the gate changes: the estimate, the ranges and the power simulation stay daily.** We first tried running the whole analysis on weekly totals; with about 20 weekly points the conformal test lost most of its power (many designs couldn't detect even a 50% lift), so it was dropped.

  Evidence (`validation/calibration_study.py --orders-per-day 400`, 200 synthetic state panels at about 400 orders a day nationally, placebo calibration on): judged day by day, **no** vendor-split design passed the gate in any of 50 panels. Judged weekly, every panel got a design, and the reads stayed honest:

  | Design (400 orders/day) | Covers zero, no effect | "Positive", no effect | Planned MDE detected | Median planned MDE (4 weeks) |
  |---|---|---|---|---|
  | Vendor split, 2 vendors | 89.0% | 6.2% | 87.0% | 26.2% |
  | National holdout | 94.0% | 2.0% | 84.7% | 22.5% |

  The last two columns count the plans that have an MDE: 177 and 183 of the 200 (§10.1 explains the others; they are read with no effect only). Until 2026-12-04 the study counted a plan with no MDE as a 30% MDE, and these columns read 88.5% and 28.1%, 85.5% and 23.8%.

  At 1,500 orders a day (vendor split, 100 panels): 87.0% coverage, 3.5% false positives, MDE detected 77% (92 plans with an MDE). Placebo calibration (§5.6) is what keeps a looser gate safe: a weaker twin gets wider ranges, not false wins; the cost shows up as a larger MDE, which the planner reports.
- **The Read check's limit.** For the shortlisted designs we also compute the **in-sample** fit over the whole pre-period, which is exactly what the Read module's pre-period fit check recomputes (§11). The plan locks a limit of 1.5 × the worse of the two fits, capped at 15%. Using the holdout fit alone set limits that a perfectly good design could miss at read time, because the two measure different things (on state-level holdouts the in-sample fit over 18–26 weeks ran higher than the 4-week forecast fit); with the in-sample fit included, the check fires when the data or the markets' behaviour really changed.

### 9.4 Ranking

Designs passing all gates are shortlisted (top 20 by `max cell holdout nRMSE`, ties broken by balance). The top 5 run the power simulation (§10). The final list is ranked by **worst-cell MDE** at the shortest planned duration (a head-to-head is only as sensitive as its weakest cell), with any design that fails the calibration check (§10.1 step 7) ranked last. Each design shows fit, balance, MDE, and the share of national sales in test (the opportunity cost of the test).

Expect the fit score to favour larger cells, because averaging more markets smooths noise. That's a real trade-off against the share of sales held out of business-as-usual, so the UI shows both side by side and doesn't hide it in the ranking.

### 9.5 Optional: coin flip for vendor-to-cell assignment

After the user picks a design, FOSIT can randomly decide which label goes to which market set (cryptographic RNG, result recorded in the plan). That way neither vendor can claim the other got the better markets.

---

## 10. Power simulation (Plan)

> **In plain English:** Before spending a dollar, we replay your past data many times and pretend the ads worked by a known amount. If the method catches a 5% lift in 80 out of 100 replays, the test can "see" 5%. The smallest lift it reliably catches is the minimum detectable effect (MDE). Then we translate it into money: "if a vendor's true iCPA is worse than $X, this test probably won't see it."

### 10.1 Procedure

For a design, each cell, each candidate duration $D$ (default options: 3, 4, 6, 8 weeks, plus cooldown):

1. **Placebo windows:** choose start dates for windows of length $D$ + cooldown in the historical data, latest first, 7 days apart so each starts on the same weekday. Each window gets a pre-period before it. For each test length $D$ we use the longest pre-period, up to the planned one, that still leaves **6 weeks of history spare**, never shorter than 8 weeks. That gives 6 or 7 placebo windows for most files (the code allows up to 10 when the history is long). The trade-off is deliberate: more windows make the power estimate more reliable, a longer pre-period makes it more realistic, and a shorter simulated pre-period makes the MDE conservative (§5.5). The UI shows the history length behind each estimate. λ and the pre-period fit are computed once per window, because injecting an effect into the window doesn't change them.
2. **Inject** a multiplicative lift $e$ into the cell's geos during the test portion of the window: $Y_{it} \leftarrow Y_{it}(1+e)$, with no lift during cooldown (conservative).
3. **Run the full read pipeline** (ASCM + conformal p-value, §4–5) with **exactly** the estimator and $\alpha$ that will be locked for the real read. Power simulation never uses a shortcut estimator. How close the planned MDE comes to what real tests detect depends on the length of the sales history, and is measured at the end of this section.
4. Detected = $p(0) \le \alpha$ and the estimate has the correct sign.
5. Power$(e, D)$ = share of windows detected. Effect grid: 0%, then a coarse grid (2.5%, 5%, 10%, 15%, 20%, 30%, 50%) refined by bisection around the 80% crossing.
6. **MDE** = smallest $e$ with power ≥ 80% (configurable). **MDE range:** with $W$ windows, the share of windows that detect a lift has a binomial standard error of $\sqrt{0.8 \cdot 0.2 / W}$ at the target (15 points for 7 windows, 13 for 10). The range is the two lifts at which that share crosses 80% minus and plus one standard error, linear between the lifts tested. With 7 windows that is from "5 of 7 windows detect" to "all 7 detect". For the upper end the simulation tests up to two more coarse lifts above the MDE; if the share still does not reach the upper level, the range has no upper end ("or more"). The plan locks the MDE as before; the range is shown next to it (`mde_range`) and is not part of the fingerprint.
7. **Calibration check:** power at $e = 0$ is the false-positive rate and should be close to $\alpha$. With few windows a single false hit is common by chance (1 of 7 is 14%), so the design is flagged only when the count is surprising for a calibrated test. That means a one-sided binomial test, $P(X \ge k \mid n, \alpha) < 0.05$: with 7 windows at α = 0.10, 3 or more false hits. Flagged designs are ranked last and labelled "Found fake lifts in past data".

With at most 7 windows, power estimates are coarse (one window is about 14 points), and overlapping windows are correlated. The UI shows the number of windows behind each estimate and the MDE range of step 6, for example "9.4% (8.9% to 13.3%)" on `examples/two_vendor`. The range treats the windows as independent, so it is a lower limit on how far the MDE can move, not a confidence interval. This is a property of the data available, and we don't hide it.

**When the planner cannot size a design.** If no tested lift reaches 80% of the windows, the design has no MDE. Until now the planner then said that the test "can see only a very large effect: more than 50%". On a short sales file that sentence was usually wrong. With 18 weeks of history the simulation has 8 weeks before each past window, against a 5-week window. On so short a series the test of step 3 stops responding to larger lifts: its model is refitted with the lift in place and bends toward it, so the p-value settles near 0.10 however large the lift is (in one such plan the six windows gave 0.011, 0.066, 0.110, 0.110, 0.099 and 0.121 for a 50% lift). The real read has the plan's full pre-period and does not behave this way:

| Sales history (51 states, two cells, 100 panels) | History before each past window | Plans with no MDE | Median planned MDE of the others |
|---|---|---|---|
| 18 weeks | 8 weeks | 11 (19) | 18.1% (18.8%) |
| 22 weeks | 11 weeks | 3 (4) | 15.0% (15.3%) |
| 26 weeks | 15 weeks | 0 (0) | 11.2% (11.2%) |
| 32 weeks | 18 weeks | 0 (0) | 10.0% (10.6%) |
| 52 weeks | 18 weeks | 0 (0) | 10.0% (10.6%) |

In brackets: the same panels on control markets as they are (plans locked before 2026-12-04, §4.6). On 250 metro areas the new twin leaves 12 of 100 plans without an MDE at 18 weeks and none from 22 weeks up.

On 18 weeks of history the first design had no MDE in 21 of 200 state panels with two cells (38 on control markets as they are) and 63 of 200 with a national holdout, and in 28 of 200 metro panels with two cells (53) and 94 of 200 with a national holdout (§5.6). Read as the app reads them, those same plans called a true 20% lift "positive" in 20 of 21 tests (two cells; 38 of 38 on control markets as they are) and 59 of 63 (holdout), and a 30% lift in 21 of 21 (38 of 38) and 61 of 63. The 28 metro plans were "positive" in 28 of 28 at both lifts. So "no MDE" on a short file says that the simulation could not size the test, not that the test is weak. The curve now carries `history_short` (no MDE, and less history before each window than the plan's pre-period), and the planner, the designs page and the skill say "not sized: the sales file is too short for this check" and ask for 26 weeks of sales or more. With the plan's full pre-period before each window the old sentence stays. The table also shows that a short file gives a larger planned MDE where it gives one (18.1% against 10.0% on the same panels). Which of the two is nearer the truth is a separate question: real tests detect the short-file MDE about as often as planned or more often, and the long-file MDE less often than planned (the next paragraph). `validation/sizing_study.py` gives the table (no options) and the reads (`--read`, with `--design cells` or `holdout`, 200 panels).

**With a long history the planned MDE is too good.** The design is picked and sized on the same weeks: the planner sizes its five best splits and puts the one with the smallest MDE first, and the smallest of five noisy numbers runs low. `validation/selection_study.py` measures what a plan then delivers. It plans as the app does on 32 weeks of history, so that every past window has the read's own 18-week pre-period (two cells, 200 panels, 10 windows), and reads fresh data in which cell 1 has a lift equal to the planned MDE of the design in use: once with the design ranked first, and once with one of the other four sized designs, drawn at random. Mean ± standard error:

| Panels | Designs sized for | Design read | Median planned MDE | "Positive" at its own planned MDE (promise: 80%) | Range covers the truth | "Positive" with no effect (5% nominal) | Error of the estimate |
|---|---|---|---|---|---|---|---|
| 250 metros | 80% of windows (the app) | ranked first | 8.8% | **65.0% ± 3.4** | 96.5% | 4.5% ± 1.0 | +4.4% ± 3.6 |
| 250 metros | 80% of windows (the app) | another, at random | 11.2% | 77.0% ± 3.0 | 94.5% | 4.2% ± 1.0 | +0.7% ± 2.7 |
| 51 states | 80% of windows (the app) | ranked first | 10.0% | **66.5% ± 3.3** | 98.0% | 5.0% ± 1.1 | +5.8% ± 2.9 |
| 51 states | 80% of windows (the app) | another, at random | 13.1% | 78.0% ± 2.9 | 93.0% | 4.8% ± 1.1 | +8.5% ± 3.4 |
| 250 metros | 90% of windows | ranked first | 10.0% | 73.0% ± 3.1 | 97.5% | 3.8% ± 0.9 | +5.4% ± 2.9 |
| 250 metros | 90% of windows | another, at random | 13.8% | 83.0% ± 2.7 | 96.0% | 3.5% ± 0.9 | −0.3% ± 2.3 |
| 51 states | 90% of windows | ranked first | 11.2% | 74.0% ± 3.1 | 97.5% | 3.8% ± 0.9 | +4.9% ± 2.5 |
| 51 states | 90% of windows | another, at random | 15.0% | 85.0% ± 2.5 | 92.5% | 5.8% ± 1.2 | +8.1% ± 2.9 |

These are plans as the app makes them now, with each control market at the cell's level from the search to the read (§4.6). What this shows:

- **On a long history the design the planner puts first does not keep the promise of 80%.** Real tests detect its own planned MDE 65.0% ± 3.4 of the time on metro panels and 66.5% ± 3.3 on state panels, 65.8% ± 2.4 over the 400 panels.
- **The ranking is the main cause.** On the same panel the first design is detected less often than the other one: by 12.0 ± 4.5 points on metros and 11.5 ± 4.2 on states, 11.8 ± 3.1 over the 400 panels. A design that was not picked for its MDE comes close to the promise (77.0% ± 3.0 and 78.0% ± 2.9). The planner sizes five designs and puts the smallest MDE first, and the smallest of five noisy numbers runs low. The sizing has a part too: the MDE is the first lift at which 8 of 10 overlapping windows detect, and those windows are the weeks the design was fitted and gated on.
- **On a short history the error runs the other way.** With 18 weeks the simulated test is weaker than the real one (the table above), and real tests detect the planned MDE 77% to 92% of the time, 80% or more in seven of the eight configurations measured (§5.6, §9.3, §13). The two effects are separate; a short file hides the first one.
- **Sizing for 90% of the windows is not enough for the first design.** It brings that design to 73.0% ± 3.1 on metros and 74.0% ± 3.1 on states, at the price of a planned MDE about 1.2 points larger (8.8% to 10.0%, and 10.0% to 11.2%), while the design that was not picked goes above the promise (83.0% and 85.0%). The crossover planner works with such a margin (`replay_margin`, §14.4). **For geo designs this is an open decision, and nothing is changed.** The figures point at the ranking more than at the sizing. A candidate that acts on the ranking, treating planned MDEs within one window of each other as equal and then preferring the better fit, is not built or measured.
- **The estimates lean a little high.** At its planned MDE the first design's estimate is above the truth by 4.4% ± 3.6 of the lift on metros and 5.8% ± 2.9 on states (5.1% ± 2.3 over both), which is 0.2% and 0.4% of the cell's sales. With no effect it is called "positive" in 4.5% and 5.0% of cells, and the other design in 4.2% and 4.8%, against a nominal 5%. The ranges cover the truth 92% of the time or more. (The 90% rows use the same panels as the 80% rows, so they are not a second observation.)
- **What the twin of §4.6 changed here.** The same study on control markets as they are (plans locked before 2026-12-04; `--donor-scale none`) gave, for the first design, 70.0% ± 3.2 on metros and 72.0% ± 3.2 on states (71.0% ± 2.3 over both), and 79.5% ± 2.9 and 78.0% ± 2.9 when sized for 90%; for the other design 73.5% ± 3.1 and 80.0% ± 2.8; first minus other 5.8 ± 2.6 points. That first design read high by 9.5% ± 2.2 of the lift (0.7% and 0.9% of sales), with 5.8% and 6.5% false positives. So with the new twin the first design leans less (5.1% ± 2.3 of the lift) and has false positives at the nominal rate, and it falls further short of its own planned MDE: 65.8% ± 2.4 against 71.0% ± 2.3. A likely reason, not tested: an estimate that ran high helped the old twin's first design over the line, as the surge does in §5.7. Earlier versions of this paragraph said first that the ranking was not the cause (metro panels only) and then that it was one of two causes (with the state panels).

```
python validation/selection_study.py --seeds 200 --workers 6
python validation/selection_study.py --seeds 200 --workers 6 --power-target 0.9
python validation/selection_study.py --seeds 200 --workers 6 --unit state                      # and with --power-target 0.9
python validation/selection_study.py --seeds 200 --workers 6 --donor-scale none                # plans locked before §4.6
```

About 10 minutes each on 6 cores for the metro panels, 2 to 4 minutes for the states.

### 10.2 From MDE to money

For cell $k$ with planned budget $B_k$ and baseline KPI $\bar B_k(D)$ over the $D$ test days, estimated as the cell's average daily total over the last 28 days of history times $D$. The MDE is a lift *during the ads-on days*; cooldown days are measured but get no injected lift:

- **MDE in orders:** $M_k = e^*_k \cdot \bar B_k(D)$
- **Detectable iCPA:** $\text{iCPA}^*_k = B_k / M_k$. "If this vendor's true iCPA is above **$iCPA\*$**, this test will probably *not* detect it."
- **Detectable iROAS:** $M^{\text{rev}}_k / B_k$.

**The season of the test's weeks.** $\bar B_k(D)$ stands on the last 28 days of history. If the test runs in a busier or quieter season, the money figures move with it: with sales 30% higher in the test's weeks, the detectable iCPA is $1/1.3$ of the figure shown (23% lower), and the detectable iROAS 30% higher. The MDE as a percent does not move in this way. `power.season` measures it when the file holds a year more than the planner needs (about 56 weeks): the season index is all markets' mean daily KPI in the test's weeks 364 days earlier, over the mean of the 28 days that lie 364 days before the last 28 days of history. When the index is 10% or more away from 1, the planner's last step, the skill and the plan page say so, with the two effects in plain words; for a geo-cells test the note adds that a market-wide change during the test also moves the estimate a little (§5.7). When the file is too short to measure it, the note appears only if the ads-on days touch 20 November to 31 December (the year-end peak in the United States, where the shipped markets are). **No planned number is changed:** the figures keep the 28-day baseline, and the note says which way and how far they can be off. Putting the index into the figures themselves is an open decision.

**Power by budget:** assume incremental orders scale linearly with spend at a hypothesized true iCPA $c$ (no saturation in the tested range). Then lift $e(B) = (B/c)/\bar B_k(D)$ and power comes from the effect curve with **no extra simulation**. The linearity assumption is stated next to every budget curve.

### 10.3 Runtime

The total is about (shortlisted designs × cells × durations × effects × windows) ASCM refits. In Pyodide we expect minutes, not seconds. Results stream in progressively, the run can be cancelled, and the UI always shows what's done.

---

## 11. Honesty checks (Read)

> **In plain English:** Before you believe any result, these checks ask: did anyone change the plan, did the twin fit, did ads leak into the wrong markets, was the money split as agreed, did we look too early, and did anything else change? They appear on every report, including the PDF.

| Check | Pass | Warn | Blocking? |
|---|---|---|---|
| **Plan match** | Plan hash recomputed from the loaded plan equals the hash shared before launch (user pastes it), and all analysis inputs (geos, dates, KPI, method) come from the plan | Any mismatch. The report shows a field-by-field diff when the original plan is available and is watermarked "NOT THE PRE-REGISTERED ANALYSIS." | Watermark, verdicts kept |
| **Pre-period fit** | Each cell's pre-period nRMSE ≤ the plan's threshold | Above threshold | Cell verdict → **Inconclusive** |
| **Geo leakage** | ≤ 5% of a cell's impressions outside its assigned geos | > 5%. Shown split into: in control geos, in another cell's geos, outside the study, unknown geo (`*`) | No (warn). Leakage into control biases lift **toward zero**. Leakage into another cell contaminates the comparison. Both are explained. |
| **Spend balance** | Realized spend share within ±5 points of planned share, and each cell ≥ 90% of planned budget | Outside either bound | No (warn). iCPA/iROAS already use actual spend. |
| **Early read** (Timing) | The read misses at most 2 days of the planned window (data and read date), and every day with ads is in the data (§11.1) | Earlier | Every cell verdict → **Inconclusive**, and no comparison is called (§8). The numbers so far are shown, labelled **early read**, with conformal windows truncated to the available days. |
| **History** | The sales file covers the plan's history period | The file starts late, but at least 8 weeks of the history remain (§11.1) | No (warn). The read uses the history the file has. |
| **Worthwhile effect** | The plan locked a target iCPA or a break-even iROAS, and the read has each cell's spend to apply it (§8) | No spend for a cell | For that cell, a range that includes zero → **Inconclusive**. "Positive" and "negative" stand. |
| **External shocks** | User confirms no other channel, promotion, pricing, or stock change differed across cells or vs. control | Not confirmed, or user describes a change (free text goes into the report) | No (warn) |

Unknown-geo impressions (`geo_id = *`) count as **unverifiable**, not as leakage, and are shown separately.

### 11.1 Late or short data: realistic rules

> **In plain English:** Sales exports often arrive a day or two late, and many tools export a fixed look-back. FOSIT does not send people back for data that would not change the answer.

- **Late data.** A read is final when it misses at most `LATE_DAYS_OK = 2` days at the end of the planned window, counted from the earlier of the data's last day and the read date. The missing days must be cooldown days: a read that misses a day with ads is always early. For a crossover (§14) the last block counts when it misses at most 2 days; its washout is at its start, so it keeps most of its measured days. The Timing check says how many days were missing.
- **History that starts late.** If the sales file starts after the plan's `pre_start`, Read uses the history the file has, as long as at least `MIN_PRE_DAYS = 56` days (8 weeks) remain before the test. The History check reports it as a warning. With less, the read stops and names the exact dates to add.
- **Why this is still the pre-registered analysis.** Nothing here is the analyst's choice: the data decides, the rule is fixed in code, and the check reports it. The estimator, the method settings, the markets and the dates stay as locked. Fewer history days only make the ranges a little wider.
- **Planning.** 8 weeks of history is enough; the planner does not ask for more. It uses up to 26 weeks when the file has them.

---

## 12. Validation against GeoLift

> **In plain English:** We didn't just write our own math and hope. We run the same datasets through Meta's open-source GeoLift (in R) and check that our answers match within stated tolerances. The check runs automatically on every code change.

- **Independence:** FOSIT's core is written from the papers in [§17](#17-references). No GeoLift or `augsynth` source is copied, and none ever will be. GeoLift's licensing is ambiguous: GitHub's license detection lists MIT, but the package's DESCRIPTION file says GPL (≥ 2), and GPL code can't be folded into an Apache-2.0 project. `augsynth` is MIT. Both are used only as external black boxes in CI.
- **Harness:** `/validation` generates deterministic synthetic cases (null effects, 10% and 20% lifts, a single-geo test). It runs `GeoLift::GeoLift()` on each with `model = "Ridge"`, `fixed_effects = TRUE`, `stat_test = "Total"`, `conformal_type = "block"` (GeoLift's own default is `"iid"`, see §5.5), `grid_size = 250`, α = 0.10 and `ConfidenceIntervals = TRUE`. A GitHub Actions job (`.github/workflows/validation.yml`) compares the outputs to FOSIT's. GeoLift and augsynth are pinned to exact commits, and the job runs on R 4.5. augsynth is pinned to the version current when GeoLift was last updated (March 2026). Later augsynth releases changed internals GeoLift calls, and GeoLift crashes with them. Bumping either pin is a deliberate change logged in the CHANGELOG.
- **Two comparisons per case** (`validation/compare.py`):
  1. **Matched (gating).** FOSIT runs with GeoLift's selected λ *and* GeoLift's test statistic (`sum_abs`). Same model, same test, so every number must agree. This validates the estimator and the conformal engine.
  2. **Defaults (informational).** Each tool uses its own defaults, side by side, with each one's error against the known truth. They differ by design: FOSIT picks λ with 7-day held-out blocks and tests the average effect; GeoLift picks λ with 1-day holdouts and tests every day. This table never fails the job.
- GeoLift searches interval bounds on a fixed grid (mean ATT ± 6 × RMS of the post-period ATT, 250 points) and falls back to jackknife+ when no grid point is accepted. Bounds at the grid edge, or from the fallback, aren't conformal bounds, so they're skipped and reported.
- **What the comparison covers, and what it does not.** Both tools get the same control-market series as they are. That checks FOSIT's synthetic-control weights, ridge step and conformal test against GeoLift's. A new geo-cells plan adds one step before them: each control market is brought to the cell's level (§4.6). The same engine then runs on those series. GeoLift has no such step, so the step itself, and the search and sizing that use it, rest on FOSIT's own simulations (§4.6, §5.6), as the national holdout's indexing does.

| Quantity (matched comparison) | Tolerance |
|---|---|
| Percent lift | ±0.25 pp absolute |
| ATT (avg daily effect) | ±1% relative |
| CI bounds | ±5% of GeoLift's CI width (its grid step is about 2% of a typical width) |
| p-value | ±0.02, and same side of α |

**Results (CI run 6, GeoLift 2.7.5 at db34ea4, augsynth 65c5a6f, R 4.5; all gating checks pass):**

- *Matched (same λ, same statistic):* lift and ATT agree to within 1e-5 relative in all six cases, and the counterfactual to within 0.004% of the daily level. **p-values are identical in all six cases.** Where GeoLift's interval is a real conformal bound (3 cases), FOSIT's bounds agree within 0.2–1.4% of the interval width, inside GeoLift's own grid resolution. In the other 3 cases GeoLift's interval runs into its search limit and FOSIT's is unbounded: both tools are saying the same thing, "very wide".
- *Defaults (informational), against the known truth:*

| Case | True effect | FOSIT p-value | GeoLift p-value | FOSIT 90% CI covers truth | GeoLift 90% CI covers truth |
|---|---|---|---|---|---|
| lift10_a | +10% | **0.017** | 0.68 | yes | yes |
| lift10_b | +10% | **0.050** | 0.34 | yes | yes (±70 per day: uninformative) |
| lift20_a | +20% | **0.034** | 0.83 | yes | yes (±65 per day: uninformative) |
| null_a | none | 0.008 (false positive) | 0.79 | no | yes |
| null_b | none | 0.54 | 0.87 | yes | yes |
| single_geo | +15% | 0.11 | 0.14 | yes | yes |

  FOSIT's defaults detected all three real effects at α = 0.10, and GeoLift's detected none. In 3 of 6 cases GeoLift's cross-validation picked a near-zero λ (≈0.01), which lets the ridge step overfit so the conformal refit absorbs the effect. FOSIT's 1-SE rule kept λ large; on lift10_b that gave an estimate 6× closer to the truth. FOSIT produced one false positive in two nulls. That's consistent with its measured 8% rate over 500 simulations (§5.5), but it's a real example, and it's why the honesty checks and pre-registered thresholds exist. Six cases are an illustration; the calibration evidence is the 500-panel simulation.

These tolerances are **provisional**. They'll be tightened or justified after the first harness runs, and every change is logged in [CHANGELOG.md](CHANGELOG.md).

**Also tested (in `/tests`):**
- SCM weights vs. an independent QP solve on small problems. Ridge step vs. a closed-form reference.
- Conformal p-values on constructed series where the answer is known.
- **Coverage simulation:** 500 synthetic panels with known effects (nightly; 200 on every change). Nominal 90% intervals must cover the truth 86–94% of the time. **Current result: 92.2% (90% intervals), 95.4% (95% intervals), 8.0% false positives at α = 0.10** (§5.5).
- **End-to-end** (`tests/test_end_to_end.py`, data from `examples/generate_examples.py`): the two-vendor example's true incremental orders, revenue and iCPA all fall inside the 90% intervals. The cell given 1.5× its planned MDE is called "positive". The null example returns "no detectable lift" or "inconclusive" for both cells, never "positive", and no head-to-head difference is called distinguishable. The effect is *added* to the same base data the plan was built on (extra orders drawn on ads-on days), so the truth is the exact number of orders added. Current run: Vendor A 1,242 estimated vs 1,321 true (90%: 913–1,834); Vendor B 449 vs 446 (90%: 37–839).

---

## 13. National holdout

> **In plain English:** Most advertisers don't want to switch CTV off in most of the country. A national holdout keeps the campaign running nearly everywhere and leaves about a tenth of the country without it. FOSIT builds a twin of those dark markets from the markets that kept the ads, which shows what the dark markets would have sold *with* the ads. The gap is what the ads were worth, and it's applied to the markets that ran them.

### 13.1 When to use it, and the one rule

Use it to measure **one campaign** (one or several vendors together) that runs nationally. Use geo cells (§2) to compare vendors.

The plan has one cell, the **campaign markets** (every market not held out or excluded), and the control pool is the **holdout**: markets the campaign must not reach during the test and cooldown.

**The rule:** during the history period the holdout and the campaign markets must have had the *same* exposure to this campaign: either it was off everywhere, or it ran everywhere the same way. A twin learns how the holdout moves with the rest of the country; if the campaign ran in only some of them during the history, that relationship is already bent. The plan records which case applies (`design.ads_before_test`), and it changes what the result means:

- **`off` (launch):** the holdout is the campaign's "without" world from day one. The result is what the campaign added.
- **`always_on`:** the holdout markets go dark at `test_start`. The result is what the campaign was adding while it ran. Past advertising keeps working for a while after it stops, so the holdout's sales fall gradually and the measured effect is **conservative** (it understates the campaign). Keep the holdout dark through the cooldown.

### 13.2 Choosing the holdout

The search of §9.2 picks the holdout instead of cells (one market per chosen stratum), so the holdout spans small and large markets. Gates:

- **Holdout share** of national KPI: 10%–20% (default, see §13.6). Markets above half the maximum share can't be held out alone (as in §9.2).
- **At least 10 holdout markets.** A holdout of a handful of markets is noisy, and the twin of a small holdout can lean on one or two markets. In one synthetic state panel, a 6-state holdout drifted 10–15% from its twin within weeks with no effect at all.
- **Balance** (§9.3), holdout vs. campaign markets, on trend, revenue per order, and sales per capita (when population is known). Share and population are left out because the two sides are meant to differ in size. Correlation with the national series is also left out: the campaign markets nearly *are* the nation, so the gap would measure the holdout's noise, which the fit gate already covers.
- **Fit** (§9.3): the holdout twin's forecast error over the last `test_days` of history.

Ranking and power work as in §9.4 and §10, with the lift injected into the campaign markets (§13.5).

### 13.3 The estimator

The obvious design is the wrong one. Building a twin of the *campaign markets* (90% of the country) from the *holdout* (about 10 markets) leaves very few donors, and the twin ends up leaning on one or two of them. We tried it: on 64 synthetic state panels with no effect (holdouts chosen by the planner), its 90% intervals covered zero **80%** of the time and it called a **positive** effect in **16%** of them.

FOSIT instead builds the twin **for the holdout, from the campaign markets**. This has many donors and is the standard setting of §4. To make the campaign markets' movement transfer to the holdout, every series is **indexed** to its own pre-period average:

$$\tilde y_t = \frac{\sum_{i \in H} Y_{it}}{\overline{\sum_{i \in H} Y_{i\cdot}}^{\,\text{pre}}}, \qquad \tilde Y_{jt} = \frac{Y_{jt}}{\overline{Y_{j\cdot}}^{\,\text{pre}}} \quad (j \in \text{campaign markets, screened as in §3})$$

The holdout's index $\tilde y$ is the treated series and the campaign markets' indexes $\tilde Y$ are the donors. Everything in §4–§5 then applies unchanged: ridge ASCM with fixed effects, λ by cross-validation, moving-block conformal inference, intervals by test inversion. On the same 64 panels this covered zero **84%** of the time and called a positive effect in **5%** (the rate a 90% two-sided interval should give).

During the test the campaign markets get the ads and the holdout doesn't, so the twin (built from campaign markets) shows what the holdout would have sold **with** the ads, and the estimated effect $\hat\tau$ (§4.4) is **negative** when the ads work.

### 13.4 From the holdout's gap to business metrics

The **ads share** is the part of with-ads sales the ads were responsible for, over the measurement window $\mathcal W$:

$$d = \frac{\sum_{t \in \mathcal W} (\hat{\tilde y}^{\,N}_t - \tilde y_t)}{\sum_{t \in \mathcal W} \hat{\tilde y}^{\,N}_t} = \frac{-\hat\tau \, |\mathcal W|}{\sum_{t \in \mathcal W} \hat{\tilde y}^{\,N}_t}$$

and the incremental total in the campaign markets is

$$\hat\Delta = d \cdot \sum_{t \in \mathcal W} \sum_{i \in \text{campaign}} Y_{it}.$$

Intervals map through the same formula (it is decreasing in $\tau$, so the upper $\tau$ bound gives the lower $\Delta$ bound). The counterfactual total is observed minus $\hat\Delta$, and lift, iCPA, iROAS and orders per 1,000 follow §6 using the campaign's **actual** spend, so iCPA needs no assumption about money that wasn't spent. Verdicts follow §8.

**Assumptions, stated:**
1. The holdout markets would have responded to the ads like the campaign markets the twin leans on (proportional lift). The twin's weights are listed under "Under the hood".
2. That lift is representative of every campaign market, so it can be applied to all of them. Balance on trend, revenue per order and sales per capita supports this but can't prove it.
3. The holdout received no campaign impressions. The leakage check (§11) counts impressions delivered into holdout markets.

Campaign markets missing from the sales file at read time are dropped from the total and listed (a check warning), rather than stopping the read.

The **chart** shows the holdout: its actual sales and its twin (in the holdout's own sales units). The gap between them is the ads' effect in the holdout's terms.

### 13.5 Power

As in §10, with one change: the lift is injected into the **campaign markets** (the twin's donors) on ads-on days, so the twin rises above the holdout. The twin's weights don't depend on the post-period, so the lifted twin is the pre-period twin plus the weights times the added sales. A design is "detected" when the estimated effect is negative and $p \le \alpha$. MDE and money (§10.2) refer to the campaign markets' sales and the full campaign budget.

### 13.6 Evidence

`tests/test_holdout.py` checks the gates, the translation and the shipped example (`examples/national_holdout`) on every change. `validation/calibration_study.py --design holdout` runs the larger study: 200 synthetic state-level panels (51 states, about 6,500 orders a day nationally, with per-state trends; 18 weeks of history, a 4-week test and 1-week cooldown; holdout chosen by the planner), each read once with no effect and once with lift = the planned MDE. On this 18-week history the planner could not size the first design in 63 of the 200 panels (a limit of its simulation, not of the test, §10.1); those are read with no effect only, and the three "lift = MDE" columns and the median count the other 137. With placebo calibration (§5.6, on by default):

| Holdout share | Covers zero, no effect (90% nominal) | "Positive", no effect (5% nominal) | Covers truth, lift = MDE | "Positive", lift = MDE (80% planned) | Mean bias | Median MDE (4 weeks) |
|---|---|---|---|---|---|---|
| **10%–20% (default)** | **93.0%** | **1.5%** | **95.6%** | **81.8%** | **+0.0%** | **13.8%** |

Before placebo calibration, the same study gave 83.0% / 7.5% / 94.1% / 83.1% / −0.8% / 13.8%. An earlier run with holdout sizes of 5%–15% and 10%–25% gave 80% and 85% coverage of zero before calibration; larger holdouts calibrate better, which is why the default is 10%–20%. Until 2026-12-04 the study counted a plan with no MDE as a 30% MDE: the table then read 97.0% / 86.5% / +0.1% / 19.4% in its last four columns.

### 13.7 Several vendors split the country

> **In plain English:** Each vendor runs in its own part of the country, say 40% each, and a group with no CTV at all, say 20%, shows what would have happened without it. Each vendor is measured against that same no-CTV group, using only its own markets.

**Design.** The plan has $K$ cells (2–4 vendors) and a holdout; every market that isn't held out or excluded belongs to exactly one cell. Markets a vendor can't target (`treatment_eligible = false`) get no one's ads, so they are left out of every cell.

**Choosing the split** (`selection.py`). The holdout is drawn as in §13.2 (default 15%–25% of sales; at least 10 markets). The remaining markets are dealt to the cells largest first: each goes to the cell that is smallest so far, measured by the larger of its share of sales and its share of population, so both sales and sales per person stay even; cells within half that market's size of the smallest are equally likely, so the search explores many splits. Each cell must also have at least 10 markets. Balance (§9.3) is checked between the cells (share of sales, trend, revenue per order, sales per person) and between the holdout and all markets with ads (trend, revenue per order, sales per person, as `holdout_*`). A single market that holds a large share of sales at an unusual rate per person can make every split fail the balance gate; then exclude it or accept a looser gate.

**Estimation.** Cell $k$ gets its own twin of the holdout, built only from cell $k$'s markets (§13.3), so cell $k$'s gap is the share of sales *its* ads drove, applied to *its* markets (§13.4). Placebo calibration (§5.6) draws placebo cells from cell $k$'s markets. Power (§10, §13.5) injects the lift into cell $k$'s markets.

**Head-to-head.** Both twins share the holdout as their treated series, so their errors are correlated. The joint conformal region of §7.2 handles this: both cells are permuted with the same time shift. A holdout read maps $\tau$ to incremental sales linearly (§13.4, with a negative slope), so the joint region projects onto every comparison exactly as for geo cells.

**Evidence** (`validation/calibration_study.py --design split`, 200 synthetic state panels, two vendors, placebo calibration on; 193 panels got a design, and 160 of those an MDE): with no effect, 90% ranges held zero 90.7% of the time and 3.6% were called "positive"; with lift = the planned MDE in vendor 1, ranges held the truth 98.1% of the time and 83.1% were called positive (80% planned); bias +2.4%; median planned MDE 15.6% for 4 weeks. The head-to-head range held the true difference 99.5% of the time with no effect, and called a difference in 39% of tests where one vendor had its planned MDE and the other none (0.5% with no effect), about the same as the two-cell design (43%). Until 2026-12-04 the study counted a plan with no MDE as a 30% MDE, and the figures after the first semicolon read 98.4%, 86%, +1.9%, 18.8%, 50% and 48%.

---

## 14. Geo crossover for small advertisers

> **In plain English:** When an advertiser is too small to split the country into test and control markets, FOSIT splits it into two balanced halves that **take turns** having the ads: every two weeks (or four), in a random order fixed before launch. Both halves live through the same season, news and paydays at the same time, so when one half has the ads and the other doesn't, the gap is what the ads did. Every market gets the ads half the time, and nothing has to go dark for months.

### 14.1 When to use it

For advertisers at a few hundred orders a day or less, where geo cells or a holdout can't detect a useful lift (§9.3: below about 100 orders a day no geo design passes at all). It measures **one campaign** (one vendor, or several together). It takes longer than a geo test (16 weeks by default). **It assumes that the ads' effect fades within days of the ads stopping.** The planner asks how long the advertising keeps working ("a few days": 2-week blocks; "a week or more": 4-week blocks), locks the answer as a half-life (`design.planning_half_life`, 3 or 7 days), and every result states it. If the effect lasts longer than assumed, the estimate is too low and its range can miss the truth (§14.5).

**Rejected alternatives**, with evidence from simulations on synthetic state data:
- **National on/off weeks** (the whole country on, then off, at random): honest, but national week-to-week swings drown the effect. It caught a 20% lift only 58% of the time even at 400 orders a day, and sales volume barely helped.
- **Before/after models** (e.g. CausalImpact without control series): not an experiment; can't tell the ads from anything else that changed.
- **Larger fit blocks or relaxed market screening for geo designs**: at 50–100 orders a day the designs that pass couldn't detect less than a 42–50% lift.

### 14.2 Design

- **Halves.** Every market not excluded (and that vendors can target) goes to half A or half B. Markets are dealt largest first to whichever half is smaller so far, by the larger of its share of sales and of population; near-ties are random (as in §13.7). Balance gates (§9.3, ≤ 10%) apply between the halves on share of sales, trend, sales per person and revenue per order. Of the balanced splits, the planner shows them **in balance order, not by how well the halves tracked each other in the past**: picking the luckiest history made the planned sensitivity overpromise (detection fell from a planned 80% to 62% in testing).
- **Blocks.** 2-week blocks for ads whose effect fades within days, 4-week blocks for effects that last a week or more. When the advertiser is not sure, 4-week blocks are the safer choice: about as sensitive, much less biased, 8 weeks longer (§14.5). Test lengths: 8 or 12 blocks of 2 weeks, 6 or 8 blocks of 4 weeks (an even number, at least 6: with 4, chance can't be ruled out at α = 0.10).
- **Washout.** The first 3 days of a 2-week block (5 of a 4-week one) are left out of the comparison, while the previous block's ads fade.
- **Schedule.** Drawn at random when the plan is locked, each half on in exactly half the blocks (a balanced sequence), and fingerprinted with the plan (`design.schedule`, A = the cell's markets, B = the control list). Spend is not cut: the whole budget runs in whichever half is on.

### 14.3 Estimate and inference

For half $h$ and block $b$, $y_{hb}$ is the log of mean daily sales over the block's days after the washout. With two halves, the two-way fixed-effects estimate (half + block) of the ads' log lift is

$$\hat\tau = \tfrac12\left(\overline{d}_{A\text{ on}} - \overline{d}_{B\text{ on}}\right), \qquad d_b = y_{Ab} - y_{Bb},$$

which removes each half's level and every block's national shock. **Inference** (Fisher; Bojinov, Simchi-Levi & Zhao 2023): for the sharp null "the ads change log sales by $\tau_0$ in the blocks where they run, and not at all in the others", remove $\tau_0$ where the ads ran and recompute $\hat\tau$ under every other balanced schedule the randomization could have drawn (70 for 8 blocks; a seeded sample above 5,000). The p-value is the share at least as extreme as the observed; the range is every $\tau_0$ not rejected (bisection). **The test of "no effect at all" ($\tau_0 = 0$, in every block) is exact whatever the ads' carryover**, so false positives are controlled (§14.5). The range for $\tau_0 \neq 0$ is exact only if the effect is gone by the end of each washout: when it lingers, the half without the ads still carries part of it, and the range moves down (§14.5). No model of how sales move over time is needed, so the planning-time fit gates and placebo calibration (§5.6) don't apply: a noisy pair of halves makes the range wider.

**Business metrics.** For ads whose effect builds up and fades geometrically, the total extra sales over time equal the steady lift times the ads-on days, so incremental $= (1 - e^{-\hat\tau}) \times$ sales in the ads-on half-blocks (all days), **if $\hat\tau$ is the steady lift**. It is not quite: after the washout the effect is still building in the half with the ads and still fading in the half without them, so $\hat\tau$ is pulled toward zero, and **the estimate is too low even when the assumed half-life is right**: with no noise at all, 19% low for 2-week blocks at a 3-day half-life and 27% low for 4-week blocks at 7 days (table in §14.5). The estimate counts all extra orders the test's ads cause, including those after the test while the last block's ads fade (there is no cooldown). iCPA uses actual spend (§6), so it is too high by the same factor. The read states the locked half-life with every result and shows how low the number reads for four fade times (§14.5); it does not use either to correct the estimate.

**Checks** (§11, all non-blocking because the test is exact, except Timing on an early read, §8): the halves' block-to-block noise before the test vs. 1.5× the planned value; impressions delivered to the half that should have been dark ("schedule followed"); spend vs. budget; whole blocks only in an interim read.

### 14.4 Planning the sensitivity

The planner replays the test on past stretches of the history (up to 10, stepped by a week), each with 30 random schedules, adding a known lift to whichever half has the ads. The lift builds up and fades with a planning half-life (3 days for 2-week blocks, 7 days for 4-week blocks, locked as `design.planning_half_life`), so the replay measures what the washed-out days would really show. If the real effect fades more slowly, the real test is less sensitive than planned (§14.5). A test length is offered only if the history is at least as long, because the replay needs a stretch of history that long. Because the replay is essentially one stretch of history, its sensitivity estimate is noisy and, on average, flattering; the planner therefore aims for 90% detection in the replay so real tests reach the 80% target (`replay_margin`).

### 14.5 Evidence

`validation/crossover_study.py`: 200 synthetic state panels per row (51 states, 26 weeks of history). Each panel is planned as the app plans it (with the app's planning half-life for the block length), gets a schedule from its own random stream, and is read twice: with no effect, and with lift = the planned MDE, building up and fading with a **true** half-life that can differ from the planned one. The truth is **all extra orders the test's ads cause**, including the fade after the test, which is what the estimate claims (§14.3). Python 3.13, numpy 2.5, pandas 3.1; about 1 s per panel.

**When the assumed fade is right** (2-week blocks × 8, true and planned half-life 3 days):

| Orders a day | No effect: range covers zero (90% nominal) | No effect: "positive" (5% expected) | Lift = MDE: "positive" (80% planned) | Range covers the truth (90% nominal) | Range wholly below the truth (5% nominal) | Mean bias | Median planned MDE (16 weeks) |
|---|---|---|---|---|---|---|---|
| 50 | 89.0% | 4.0% | 83.0% | 76.0% | 22.5% | −21.2% | 15.6% |
| 100 | 94.0% | 2.5% | 85.0% | 79.0% | 19.5% | −19.3% | 10.6% |
| 400 | 93.5% | 4.5% | 88.5% | 85.0% | 14.5% | −16.3% | 7.5% |

For comparison, geo designs at 400 orders a day planned about 24–28%, and none could be planned at 50. The range misses the truth more often than 10% because the estimate is too low (§14.3), not because the test is over-confident about "no effect": the range lies wholly **above** the truth only 0.5–1.5% of the time.

**When the ads keep working longer than assumed** (100 orders a day unless stated):

| Blocks (planned half-life) | True half-life | Lift = MDE: "positive" | Range covers the truth | Range wholly below the truth | Wrongly "no detectable lift" | Mean bias | Share of the effect after the test |
|---|---|---|---|---|---|---|---|
| 2 weeks × 8 (3 days) | 3 days | 85.0% | 79.0% | 19.5% | 4.0% | −19.3% | 3.5% |
| 2 weeks × 8 (3 days) | 7 days | 42.0% | 50.5% | 49.5% | 36.0% | −49.5% | 8.7% |
| 2 weeks × 8 (3 days), 400 a day | 7 days | 47.5% | 55.5% | 44.0% | 31.0% | −47.0% | 8.7% |
| 2 weeks × 8 (3 days) | 14 days | 20.0% | 25.0% | 75.0% | 65.0% | −72.9% | 17.8% |
| 2 weeks × 12 (3 days) | 3 days | 81.5% | 85.0% | 15.0% | 9.5% | −21.1% | 2.3% |
| 2 weeks × 12 (3 days) | 7 days | 52.5% | 48.5% | 51.5% | 33.5% | −49.6% | 5.8% |
| 4 weeks × 6 (7 days) | 3 days | 94.0% | 88.5% | 8.5% | 2.0% | −6.5% | 2.3% |
| 4 weeks × 6 (7 days) | 7 days | 78.5% | 70.5% | 29.5% | 10.0% | −27.4% | 5.8% |
| 4 weeks × 6 (7 days) | 14 days | 48.0% | 41.5% | 58.5% | 34.5% | −53.1% | 11.8% |

With no effect, every row stays honest: "positive" 2.5–4.5%, range covers zero 89–94%. The test of "no effect" is exact whatever the carryover (§14.3).

**The same bias with no noise at all** (constant sales, a 10% lift, averaged over every balanced schedule, against all extra orders; `estimate_tau` and `adstock` from `core/fosit/crossover.py`):

| True half-life | 1 day | 3 days | 5 days | 7 days | 10 days | 14 days | 21 days |
|---|---|---|---|---|---|---|---|
| 2-week blocks × 8, washout 3 | −1.6% | −18.6% | −35.7% | −48.4% | −61.3% | −71.8% | −81.9% |
| 4-week blocks × 6, washout 5 | −0.4% | −6.6% | −16.8% | −27.0% | −39.9% | −52.7% | −67.0% |

More blocks change these by under 2 points (12 blocks of 2 weeks: −17.9% at 3 days, −46.8% at 7); longer blocks change them a lot. So the bias is a property of the design, not chance, and a longer or larger test does not remove it: it narrows the range around a number that is still too low.

**Every result shows these factors for its own schedule.** A crossover result carries `carryover.rows`: the same noise-free shortfall for half-lives of 1, 3, 7 and 14 days, for the plan's block length, washout and locked schedule (`crossover.carryover_rows`). The answer shows them as a small table, "If the ads' effect lasts longer", with the plan's assumed fade marked, in the app, the PDF, the interactive page and the skill report. One schedule can be several points from the average over all schedules: `examples/crossover_small` (schedule BBABAABA) shows about 2%, 22%, 55% and 76%, where the row above has 1.6%, 18.6%, 48.4% and 71.8%. The factors are the design's arithmetic for a geometric fade, not a measurement: the test cannot tell how long the effect lasts, so FOSIT does not use them to correct the estimate or its range. A corrected number would look more certain than it is.

**What this means for a decision:**
- "At least X extra orders" (the low end of the range) held in every row: the range lay wholly above the truth at most 3% of the time.
- The high end is not reliable: the range lay wholly below the truth 15–23% of the time even when the assumed fade was right (5% nominal), and 44–75% of the time when the effect lasted longer. So "no detectable lift" and "does not pay off" need care, and every crossover result says so (§14.3).
- When the advertiser is not sure, 4-week blocks cost 8 more weeks for nearly the same sensitivity (median MDE 11.2% vs 10.6% at 100 orders a day) and much less bias.
- Effects that last two weeks or more (pure brand building) are out of reach of any design this short.

**Corrections to earlier versions of this section.** The 4-week row printed before (bias −21%, truth covered 84%, false positives 9.2%) could not be reproduced: the study of that time gives −20.5%, 85.5% and 9.0% "positive" with no effect. That 9% came from the study drawing the schedule from the planner's random stream; the app draws it with a cryptographic coin, and with an independent stream the rate is 4.5%. The study now also passes the app's planning half-life (it planned 4-week tests with 3 days), reports panels it can't size instead of assuming a 30% lift, and counts the extra orders after the test. Against the test window only, its old truth, the 2-week rows above read −13% to −18% bias and 79–88% coverage.

Commands (each prints its settings, versions and run time):

```bash
python validation/crossover_study.py --orders-per-day 50 --seeds 200     # and 100, 400
python validation/crossover_study.py --orders-per-day 100 --half-life 7 --seeds 200     # and --half-life 14; 400 a day
python validation/crossover_study.py --orders-per-day 100 --blocks 12 --seeds 200     # and --half-life 7
python validation/crossover_study.py --orders-per-day 100 --block-days 28 --blocks 6 --half-life 3 --seeds 200     # and 7, 14
```

The shipped example `examples/crossover_small` (about 100 orders a day, lift 1.5× the planned MDE) reads as positive: 884 extra orders estimated vs. 1,064 true (90% range 481–1,261).

---

## 15. Known limitations

- **Markets aren't vendors:** head-to-head differences include market differences (§7.3).
- **Spillover:** people who live in one CBSA and shop or watch TV in another blur the line between treatment and control. This usually biases lift toward zero. Not modelled in v1.
- **External validity:** results apply to the tested markets. Scaling to national assumes those markets are representative, which balance checks support but can't prove. In a geo-cells test the largest markets are never tested (§9.2): the plan and the report name them.
- **Linear budget response:** power-by-budget curves assume no saturation (§10.2).
- **Lift % uncertainty:** treats the counterfactual total as fixed (§6).
- **Short histories:** under 8 weeks of pre-period, fit and power estimates are unreliable. FOSIT warns but doesn't block.
- **The planned MDE is too good on a long sales history (geo cells, §10.1).** On 32 weeks of history, a real test detected a lift equal to the planned MDE of the design the planner puts first 65.8% ± 2.4 of the time (two cells, 400 synthetic panels), against the 80% the plan promises; for plans locked before 2026-12-04 the figure was 71.0% ± 2.3. So a true lift of the planned size is found about two times in three, not four in five. The main cause is the ranking: the planner sizes five designs and puts the smallest planned MDE first. On an 18-week history plans are cautious instead. A planning margin and a ranking that prefers fit among near-equal MDEs are open decisions; neither is built.
- **A season inside the test window (geo cells locked before 2026-12-04, §5.7).** In a plan without `method.donor_scale`, a market-wide rise or fall in sales during the test that the history does not have (a holiday peak, a sale, a slump) moves the estimate by about one twentieth of that change, in its direction: with sales about 23% above normal over the read, about 1.3% of the cell's sales. False positives and coverage hold; the best estimate of a small lift is what moves. A new plan brings each control market to the cell's level (§4.6), and the same surge then moved the estimate by −0.06% ± 0.11 of sales. That figure rests on synthetic panels with one surge shape and its mirror image. A change that hits only some markets is not removed by either twin; it is what the external-shocks check asks about.
- **Out of scope for v1:** time-series-only reads without controls (for example, a past campaign that ran nationwide with no market held out), MMM (see README roadmap).
- **Household tests rest on the vendor (§20).** FOSIT does not make the split and cannot see how it was made, how purchases are matched to households, or how ghost ads are logged. It checks the group sizes and the share of households with an ad opportunity, and nothing else. A split that is not random, or a match that works better in one group, gives a wrong result that looks clean. People who see the ads on a device that is not matched to their household count as not reached, which pushes the effect toward zero.
- **Ghost bidding assumes that the ghost log marks the households that real ads would reach (§20.3).** If the vendor logs ghost ads by another rule than it serves real ads, the comparison of households with an ad opportunity is biased, in a direction FOSIT cannot know. The whole-group comparison is always shown beside it.
- **A direction is not proof (§19).** With no real effect, about 1 test in 10 points up and 1 in 10 points down. Several results read together point somewhere by chance more often than that. The 80% range of the national holdout and of the crossover was not simulated on its own.
- **Spend-change tests take the usual spend on trust (§21.2).** The change in spend is the spend file minus a number that the advertiser states in the plan. FOSIT cannot see if the usual ads in control markets changed during the test.
- **A look back cannot be made fair after the fact (§22).** The markets were not chosen at random or for balance, and the reason they got the ads can be linked to their sales. Its result is a direction at most, and can be wrong in ways no check shows.
- **The interview's rules are judgment, not measurement (§18).** The sizes at which a test with markets gives a firm result or a direction are round numbers from §9.3 and §14.1. The planner's sizing for the person's own sales (§10) is the real answer and can differ.
- **National holdout:** the effect is measured in the holdout and applied to the campaign markets, which assumes the ads would have worked the same way there (§13.4).
- **Crossover carryover (§14.3, §14.5).** Halves taking turns assumes that the ads' effect fades within days. Even then, its estimate of extra orders is about 20% low (2-week blocks); if the effect lasts longer than assumed, the estimate falls further, the range can miss the truth, and "no detectable lift" can be wrong. The low end of the range held in simulation. The read states the assumed half-life with every result, and shows how low the number reads for four fade times, but does not correct for it.
- **Evidence is synthetic, and the GeoLift check is narrow.** Coverage, power and bias figures come from simulations on synthetic data with a known truth. The GeoLift comparison (§12) covers the geo-cells estimator only, with matched settings and on control markets as they are; the step that brings control markets to the cell's level, the national holdout, vendor split, placebo calibration, weekly fit gate and crossover rest on FOSIT's own simulations (§4.6, §5.6, §9.3, §13, §14.5). One independent review has been completed, on synthetic data ([REVIEW.md](REVIEW.md)); the changes made after it have not been reviewed again, and no review has used real campaign data.
- **Few markets, wider ranges.** With 51 states, twins drift more than with hundreds of metro areas. Plain conformal ranges were over-confident on such data; placebo calibration (§5.6) corrects that by widening them, so state-level tests need bigger effects to reach a verdict. Prefer metro areas (CBSAs) when vendors can target them.

---

## 16. Defaults reference

| Parameter | Default | Locked in plan |
|---|---|---|
| Geo unit | CBSA | ✓ |
| Aggregation | Daily | ✓ |
| Pre-period | Up to 26 weeks when available. Warn < 8, recommend ≥ 12 (§5.5) | ✓ |
| Cooldown | 7 days | ✓ |
| Fixed effects | On | ✓ |
| λ selection | Time-series CV, 1-SE rule | ✓ |
| Test statistic | Two-sided average effect, $\lvert\sum \hat u\rvert$ (GeoLift's "Total" is $\sum\lvert \hat u\rvert$; see §5.1) | ✓ |
| Permutations | Moving-block (circular shifts). iid optional (§5.5) | ✓ |
| Placebo calibration | 40 placebo cells per cell and KPI; report the hull with the conformal range (§5.6) | ✓ |
| Donor screening | Drop donors with zero KPI on > 50% of pre-period days | ✓ |
| Control markets in a geo-cells twin | Each scaled to the cell's pre-period average, in the search, the sizing and the read (§4.6). Not used by the national holdout, which indexes its series (§13.3), or by the crossover | ✓ (`method.donor_scale`; a plan without the field is read on the control markets as they are) |
| Decision α | 0.10 (90% interval). 95% also reported | ✓ |
| Head-to-head | Joint conformal region, projected | ✓ |
| Cell share of national KPI | 3%–15% | ✓ |
| Min control share | 50% | ✓ |
| Fit gate (holdout nRMSE) | ≤ 10%, day by day; on weekly totals when the smallest group would sell < 400 orders/day (§9.3) | ✓ (read threshold = 1.5 × the worse of the achieved holdout fit and the in-sample pre-period fit, capped at 15%; `pre_fit_period`) |
| Balance gate | ≤ 10% relative gap | ✓ |
| Power target | 80% | ✓ |
| Leakage warn | > 5% of impressions | ✓ |
| Spend balance warn | ±5 pp share, < 90% of budget | ✓ |
| Candidates searched | 2,000 (seeded) | ✓ (seed) |
| National holdout: holdout share | 10%–20% of national KPI (§13.2) | ✓ (holdout markets) |
| National holdout: min holdout markets | 10 | ✓ (holdout markets) |
| Crossover: blocks | 2 weeks (washout 3 days) or 4 weeks (washout 5 days), 8/12 or 6/8 blocks, balanced random schedule (§14) | ✓ (`design`) |
| Evidence grade: the level of "a direction" | 80% range, two-sided; fixed in the code (§19) | Not in the plan: no plan can change it |
| Household test: control share | 20% (sizing table: 10%, 20%, 30%, 50%) (§20.4) | ✓ (`design.control_share`) |
| Household test: range | Newcombe hybrid score for the difference of two rates (§20.2) | ✓ (`method.interval`) |
| Household test: purchases needed | 30 buyers in each group, or a warning; 10, or no result (§20.5) | Fixed in the code |
| Household test: broken split | Group sizes against the plan, p < 0.001 (§20.5) | Fixed in the code |
| Ghost bidding: ad opportunities | Shares within 2% (relative), or a warning; within 5%, or the whole groups are compared (§20.5) | Fixed in the code |
| Spend-change test: limit for a cut | `max_drop`, a share of expected sales; without it the planned MDE, and the answer never says "safe" (§21.3) | ✓ (`design.intervention`) |
| Look back: settings | The defaults of a geo-cells plan, fit limit 15%, up to 26 weeks of history (§22) | Not locked: a direction at most |
| Crossover: fade assumption | Planning half-life 3 days (2-week blocks) or 7 days (4-week blocks); stated with every result, not used to correct the estimate (§14.3) | ✓ (`design.planning_half_life`) |

---

## 17. References

- Abadie, A., Diamond, A., & Hainmueller, J. (2010). Synthetic control methods for comparative case studies. *JASA* 105(490).
- Ben-Michael, E., Feller, A., & Rothstein, J. (2021). The augmented synthetic control method. *JASA* 116(536).
- Bojinov, I., Simchi-Levi, D., & Zhao, J. (2023). Design and analysis of switchback experiments. *Management Science* 69(7), 3759–3777 (arXiv:2009.00148). Basis of the crossover's randomization test (§14).
- Chernozhukov, V., Wüthrich, K., & Zhu, Y. (2021). An exact and robust conformal inference method for counterfactual and synthetic controls. *JASA* 116(536).
- Meta Open Source, GeoLift (R package). Used as the reference implementation for validation only.
- Rundgren, A., Jordan, B., & Erdtman, S. (2020). RFC 8785: JSON Canonicalization Scheme (JCS) (used for plan hashing, see [PREREGISTRATION.md](PREREGISTRATION.md)).
- Johnson, G. A., Lewis, R. A., & Nubbemeyer, E. I. (2017). Ghost ads: improving the economics of measuring online ad effectiveness. *Journal of Marketing Research* 54(6), 867–884. Basis of the comparison of households with an ad opportunity (§20.3).
- Newcombe, R. G. (1998). Interval estimation for the difference between independent proportions: comparison of eleven methods. *Statistics in Medicine* 17(8), 873–890. Method 10 is the range of §20.2.
- Wilson, E. B. (1927). Probable inference, the law of succession, and statistical inference. *JASA* 22(158), 209–212.

---

## 18. Exploration: find the test that fits

> **In plain English:** Before any plan, FOSIT asks a few short questions: which decision the test is for, how large the business is, what the vendor can do, what leadership thinks, and what you think yourself. It then names the one test that fits, says what you can expect from it (a firm result, or a direction only), and says why the other tests cannot work. When no test fits, it says so and names the nearest one.

Sections 18 to 22 were added on 2026-12-17. No outside reviewer has read them (see [REVIEW.md](REVIEW.md)). The designs of §20 and §21 (household holdout, ghost bidding, more spend, less spend, a pause, a new approach), the simple check of §21.4 and the limit of §21.3 follow an overview of test designs by Gili Avieli and Noam Leibovich. The statistics and any error in them are FOSIT's own.

### 18.1 The questions

Eleven questions, each with fixed answers (`core/fosit/explore.py`, `QUESTIONS`). The first four are enough for a first recommendation; each later answer can change it.

| Question | What the rules use it for |
|---|---|
| Which decision is this test for? (prove, compare vendors, spend more, spend less, a new approach, which audiences, a past campaign) | The tests that answer that decision (§18.2) |
| Orders on a normal day, in all markets | If a test with markets can see an effect (§9.3, §14.1) |
| Where the sales come from (many markets, a few regions, one market) | If there are markets to compare |
| Do the ads run now? (launch, everywhere, some markets, stopped) | Which kind of market test is possible (§13.1, §21, §22) |
| What the vendor can do (target markets, hold out households, log ghost ads) | Which tests can be run at all |
| Which sales data exists (by market, totals only, matched to households) | The same |
| What the business accepts during the test (most markets off, 10% to 20% off, nothing off) | Tests that switch ads off |
| How long the test can run | Tests that need many weeks (§14) |
| What leadership thinks about this spend | The advice, and how strong the answer must be |
| What the person thinks | The advice |
| How strong the answer must be (a number finance can check, a direction, anything better than the vendor's report) | If a test that gives a direction only can be first |

### 18.2 The rules

The rules are fixed and written in the code; there is no model and no score that a person cannot read. For each of the ten tests FOSIT builds a short case:

- **blocked**: a fact that makes the test impossible (one market only; the vendor cannot hold out households; no ads may go off and the test needs ads off; under about 100 orders a day for a test with markets). A blocked test is never recommended. It is listed with the reason.
- **fits**: reasons for the test, each worth one to three points (it answers the decision directly, it is built for a business of this size, it needs no history).
- **gives up** and **do first**: what the test costs and what must be checked before it starts.
- **expect**: `firm` or `directional`. A look back (§22) is always `directional`. A test with markets at 100 to 400 orders a day is `directional` unless the budget is large for the sales.

A test that does not answer the decision gets no points, whatever else fits. The recommendation is the open test with the most points. When the person needs a firm answer (leadership wants proof, or finance must check the number), tests that can give a firm result rank before tests that cannot. If the best test can give a direction only and the person needs a firm answer, FOSIT says so (`gap`) and names what closes the gap: budget, length, markets.

`tests/test_explore.py` runs every combination of the first four answers (420) and checks that the recommended test is never a blocked one, and that a person with no recommendation gets a reason.

### 18.3 What the opinions change, and what they do not

Leadership's opinion and the person's own opinion change the **advice** and the **strength the answer must have**. They never change a threshold, a range or a verdict.

- Leadership wants proof → lock a target in the plan (a cost per extra order, or a return), so the test can also say "does not pay".
- Leadership wants to cut → the test must be able to show a drop; a spend-less test needs a locked limit (§21.3).
- Leadership does not agree → agree on the decision rule before the test, and lock it.
- The person is sure the ads work → write down now which result would change their mind. The plan's fingerprint keeps that promise.
- The person doubts → a test with a locked target can end the question in both directions.

### 18.4 When no test fits

FOSIT does not invent a test. A campaign that ran in every market at the same time cannot be measured: nothing ran next to it (§15). A business with one market, a vendor that cannot hold out households, and nothing that may go off has no test today. In each case the answer names what is missing and the nearest test, with what stands in its way.

---

## 19. Evidence grades: firm, a direction only, or only noise

> **In plain English:** Many honest tests do not end with proof. Some of them still point one way, and a business can use that, if it is told plainly what it is. FOSIT gives every result a grade. **Firm**: the plan's 90% range decides. **Direction only**: the 80% range points one way; with no real effect a test does this by chance about 1 time in 10. **Only noise**: nothing to read. A direction is never shown as proof.

### 19.1 The rule

Every result keeps its verdict (§8). The grade is added to it (`core/fosit/evidence.py`):

| Grade | Rule |
|---|---|
| **Firm** | The verdict on the plan's $(1-\alpha)$ range is positive, negative or "no detectable lift"; the plan was locked before the test; no blocking check failed; nothing puts a ceiling on the result (below). |
| **Direction only** | The verdict is inconclusive, and the **80% range** is entirely above zero ("points up") or entirely below zero ("points down"). **Or** the verdict is firm but the result has a ceiling. |
| **Only noise** | The 80% range includes zero. |
| *No grade* | An early read (§8) is shown as "too early to tell", and a result with a failed blocking check (a twin that did not fit, too few purchases) as "no result". The 80% range is not judged for either. |

The 80% level is fixed in the code. A person cannot choose it after seeing the result, and a plan cannot lock another one. The 80% range is computed with the same method as the plan's range: the conformal inversion at α = 0.20 with its own placebo calibration (§5.2, §5.6) for tests with markets, the randomization test for a crossover (§14.3), and Newcombe's range for households (§20.2).

**Ceilings.** A result can be a direction at most, whatever its range says, when the claim "this was set before the test" cannot be checked:

- no plan was locked before the test (a look back, §22; a household test read with no plan);
- the plan file was changed after it was locked, or does not match the fingerprint that was sent before the test (a read with no fingerprint given gets a warning, not a ceiling);
- the two groups of a household test are not the sizes that the plan set, or the ghost log cannot be checked (§20.5);
- a segment that the plan did not name (§20.8).

A positive or negative result under a ceiling keeps its numbers and its side, and is worded "the numbers point to …", never "caused". A "no detectable lift" under a ceiling becomes "only noise": ruling out an effect of a useful size is a claim that only a locked plan can make.

**Words.** Every direction carries the same three statements: it is not proof; how often chance alone gives it; use it to choose the next step, and do not show it as proof. "Only noise" says that the best estimate has no direction to read. The action for a direction never says "scale" or "cut": it says to keep the spend as it is and to run a longer or larger test. The action for a result under a ceiling is always the same: use it to choose the next step, and do not decide a budget on it alone.

### 19.2 Evidence

`validation/evidence_study.py` counts what the grade costs and what it adds, on synthetic data with a known truth. Geo cells: 2,000 panels as in `tests/test_recovery.py` (100 markets, one cell of 10, 4 weeks; conformal ranges with no placebo widening, which can only widen them). Households: 20,000 simulated tests for each case.

| Case | Coverage of the 80% range | Coverage of the 90% range | No effect: points up | No effect: points down | Real effect: firm | Real effect: firm or a direction |
|---|---|---|---|---|---|---|
| Geo cells, true lift 10% | 81.7% | 91.1% | 8.7% | 10.2% | 43.1% | 64.6% |
| Households 80,000 / 20,000, rate 2%, lift 10% | 79.8% | 89.8% | 10.1% | 9.9% | 53.7% | 68.0% |
| Households 8,000 / 2,000, rate 4%, lift 25% | 79.9% | 89.9% | 9.8% | 10.3% | 59.3% | 73.1% |
| Households 4,000 / 1,000, rate 1%, lift 50% | 80.5% | 90.5% | 9.7% | 10.0% | 30.2% | 48.3% |
| Households 2,000 / 2,000, rate 0.5%, lift 100% | 80.2% | 90.2% | 9.8% | 10.2% | 58.1% | 71.5% |

"Points up" counts every test whose 80% range is above zero, the firm ones included (about 5% of tests with no effect are "positive" on the 90% range). So with no effect about 1 test in 10 points up and about 1 in 10 points down, as the words say; about half of those are also firm, which is the plan's own error rate (§8). With a real effect of the size in the table, the grade turns 14 to 22 of every 100 tests from "inconclusive" into "points up".

```
python validation/evidence_study.py --geo 2000 --households 20000      # about 2 minutes
```

**What this does not show.** The geo row is one panel shape and one lift. The 80% range of the national holdout and of the crossover was not simulated on its own; both use the method of their 90% range. A direction is weaker evidence than the table's last column suggests when several results are read together: with three cells and no effect, the chance that at least one points up is up to 30%.

---

## 20. Household tests: random holdout and ghost bidding

> **In plain English:** The vendor splits households at random. One group gets the ads, the other does not. Chance makes the two groups alike, so the difference in how many households buy is what the ads caused. No twin and no sales history are needed. **Ghost bidding** adds one thing: for the group without ads the vendor logs each ad that it would have shown. FOSIT can then compare only households that the ads reach, which makes the result sharper when the ads reach few households.

### 20.1 When to use it

Use it when the vendor can keep a random share of households without the ads, and purchases can be matched to households. It works where a test with markets cannot: one market, a short test, no history. It does not need the ads to be off anywhere at the start.

What it needs: the vendor makes the split, **at random, one time, before the first ad**, and keeps the control group without the ads on every device of the household until the end of the cooldown. FOSIT cannot see how the split was made. It checks what it can (§20.5) and the plan records the vendor's confirmation.

The measure is **buyers**: households that buy at least one time in the window. Revenue is the second measure.

### 20.2 The comparison

Test group: $n_T$ households, $x_T$ buyers, rate $p_T = x_T/n_T$. Control group: $n_C$, $x_C$, $p_C$.

- Expected buyers in the test group with no ads: $n_T \, p_C$.
- **Extra buyers**: $\hat\Delta = n_T (p_T - p_C)$. **Lift**: $p_T/p_C - 1$.
- **Range** of $p_T - p_C$: Newcombe's hybrid score method (Newcombe 1998, method 10). With Wilson ranges $[l_T, u_T]$ and $[l_C, u_C]$ at the same level:

$$\Big[(p_T-p_C) - \sqrt{(p_T-l_T)^2 + (u_C-p_C)^2},\;\; (p_T-p_C) + \sqrt{(u_T-p_T)^2 + (p_C-l_C)^2}\Big]$$

  It is multiplied by $n_T$ for extra buyers. The range of the lift divides by $n_T p_C$ and treats the control rate as fixed, as §6 does for a twin. We chose this range over "estimate ± z standard errors" because purchase rates are low and groups can be small, and the simple range is then too narrow.
- **p-value**: the pooled two-sided z test of "the two rates are the same". It is reported and decides nothing; the verdict uses the range.
- **Verdict**: the four answers of §8 on the range of extra buyers. The meaningful effect $\delta^*$ is, as locked in the plan: the smallest lift that matters times $n_T p_C$; or spend / target cost per extra buyer; or the lift that the test was sized to see (§20.4).
- **Revenue**: with revenue for each household, the difference of the two averages with a Welch range. With group totals only, extra buyers times the average order of the test group's buyers; the report says which.

Evidence: `tests/test_audience.py` checks the range against Newcombe's published example (56/70 against 48/80: 0.0524 to 0.3339) and its coverage in simulation; §19.2 has the coverage for four sizes.

### 20.3 Ghost bidding: households with an ad opportunity

A holdout compares all households, and most of them may never see an ad. Their purchases add noise and no signal. With a ghost log FOSIT compares:

- test group: households that got at least one real ad;
- control group: households that got at least one **ghost ad**, an ad that the vendor would have shown.

This comparison is fair only if the ghost log marks the same kind of household that real ads reach: the same targeting, bids and frequency limits, logged by the same rule (Johnson, Lewis & Nubbemeyer 2017). FOSIT cannot see the vendor's system. It checks the one thing the data shows: the share of households with an opportunity must be the same in the two groups (§20.5). When it is not, FOSIT falls back to the comparison of all households, which the random split still protects.

With logs, a purchase counts in this comparison from the day of the household's first opportunity. A purchase before the first ad cannot be caused by it.

Both comparisons are always shown. The one named in the plan (`design.primary_view`) gives the verdict.

### 20.4 Sizing

Before the test, with $N$ households, control share $s$, and baseline rate $p$ (the share of households that buy in the window with no ads):

$$\text{MDE (lift)} = \frac{(z_{1-\alpha/2} + z_{0.80}) \sqrt{p(1-p)\left(\frac{1}{N(1-s)} + \frac{1}{Ns}\right)}}{p}$$

The same formula with $z_{0.90}$ in place of $z_{1-\alpha/2}$ gives the lift at which the test will usually show at least a direction (§19). For ghost bidding the households are $N \times$ reach and the rate is that of reached households. The table shows a holdout and ghost bidding side by side, and what the holdout needs among reached households ($\text{MDE} \times p / (\text{reach} \times p_r)$): with 15% reach a holdout needs about seven times the lift among reached households that it needs over all households. A simulation in `tests/test_audience.py` checks that a lift equal to the MDE is found 80% of the time. A weekly purchase rate $w$ becomes the window's rate as $1-(1-w)^{\text{weeks}}$, which assumes that weeks are independent; a business with loyal repeat buyers should give the window's rate itself.

### 20.5 Checks

| Check | Rule | Blocking? |
|---|---|---|
| **Group sizes** | The split matches the planned share. A chi-square test of the two counts against the plan gives p < 0.001 → the split is broken | Ceiling: a direction at most |
| **Ad opportunities match** (ghost bidding) | The share of households with an opportunity differs between the groups by more than 2% (relative) → warning; by more than 5% → FOSIT uses all households | Changes the comparison |
| **Control group stayed dark** | More than 1% of control households got a real ad → warning: the effect reads too low | Warning |
| **Enough purchases** | Under 30 buyers in a group → warning; under 10 → no result | Under 10: blocking |
| **Purchases matched** (logs) | More than 20% of purchases belong to no household in the test → warning | Warning |
| **Two comparisons agree** | The estimate for households with an opportunity is outside the 95% range of the whole-group comparison → warning | Warning |
| **Timing** | A read before the plan's end gets no verdict and no direction (§8) | Blocking |
| **Plan match**, **Other changes** | As §11 | As §11 |

### 20.6 The plan

A household plan is locked and fingerprinted like any plan ([PREREGISTRATION.md](PREREGISTRATION.md); `schema/household_plan.schema.json`). It locks: the kind of test, the control share, the dates, the comparison that gives the verdict, α, the meaningful effect, the sizing, and the segments named before the test. A read with no plan is allowed and is a direction at most (§19.1).

### 20.7 Money

`spend` is what the advertiser paid for the ads to the test group: media cost, or the commission when the vendor is paid that way.

- Cost per extra buyer = spend / extra buyers; its range from the range of extra buyers.
- Return = extra revenue / spend.
- **Break-even margin** = spend / extra revenue: the share of each sale that the business must keep as profit for the ads to pay. Above 100%, the answer says that the ads did not pay for themselves in the test.
- **Share of the attributed count** = extra buyers / the purchases that the vendor's report credits to the ads. It shows how much of the report the test confirms.

### 20.8 Segments

A segment (an audience, new against past customers) is read like the whole test, in the comparison that gives the verdict. Segments are compared by **extra buyers for each 10,000 households**, not by purchase rate: the audience that buys most often needs the ads least. Example: an audience that buys 5.0% with ads and 4.8% without gains 20 buyers for each 10,000; one that buys 3% and 1% gains 200.

A segment named in the plan can be firm. A segment that the plan does not name is a direction at most. With $K$ segments and no effect, the chance that at least one reads positive is up to $K \times 5\%$; FOSIT does not adjust the ranges and says so in a note (as §8 for three or more cells).

---

## 21. Tests that change the spend: more, less, a pause, a new approach

> **In plain English:** Not every test switches ads on in markets that had none. You can raise the spend in some markets, lower it, pause it, or change the targeting or the creative there. The other markets keep their usual ads. FOSIT builds the same twin and reads the gap. Two things change: the money that counts is the **change** in spend, and a test that lowers the spend must set, before it starts, the largest drop in sales the business accepts. "No drop found" is not the same as "the cut is safe".

### 21.1 Design

A geo-cells plan (§2, §9) can carry `design.intervention`: `heavy_up`, `cut`, `pause` or `other` (a new targeting, creative or frequency). A plan without the field is a launch, as before. Markets are chosen, sized and read as in §9 and §10. What differs:

- Control markets **keep their usual ads**. The twin is then "these markets with the usual ads", and the estimate is the effect of the change.
- Each cell's budget in the plan is the **planned change in spend**, not a total, so the planner's detectable cost is the cost of the change.
- The geo-leakage check of §11 does not apply (ads in control markets are the usual ads, not a leak). FOSIT cannot see if the usual ads in control markets changed; the report asks the vendor to confirm that they did not.

### 21.2 The change in spend

The plan locks `usual_spend` for each cell: what its markets would get during the test with no test. From the spend file, `own` is the cell's spend in its own markets.

- More spend, new approach: extra = own − usual. Cost per extra order = extra / incremental orders.
- Less spend, pause: saved = usual − own. A pause with no spend file saved all of the usual spend.

Without `usual_spend` FOSIT shows the sales result and no money figures. The usual spend is the advertiser's own statement, and the result is only as good as it is. When it is given as a national amount, it is shared out by each market set's share of sales, which assumes that spend follows sales.

### 21.3 The verdict for a test that lowers the spend

The numbers are read as a **drop**: lost = −incremental. The plan locks `max_drop`, the largest drop in sales that the business accepts, as a share of the sales expected with no change. With the range of the drop $[D_L, D_U]$ and the limit $L$ = `max_drop` × the twin's counterfactual:

| Verdict | Rule | Words |
|---|---|---|
| **Sales dropped** (negative) | $D_L > 0$ | The drop, the limit, and what each lost order had cost in saved spend |
| **No drop of the size you set** (no detectable lift) | $D_L \le 0 \le D_U$ and $D_U < L$ | "The lower spend looks safe at the limit that you set" |
| **The test cannot tell** (inconclusive) | $D_L \le 0 \le D_U$ and $D_U \ge L$ | "No drop found is not proof that the lower spend is safe" |
| **Sales rose** (positive) | $D_U < 0$ | Check the data: sales seldom rise when ads stop |

Without `max_drop` the limit is the planned MDE, and the answer never says "safe": it says that the test found no drop of the size it was built to see. This is a non-inferiority test: the burden of proof is on the cut.

**Saved spend for each lost order** = saved / lost. It is the cost per extra order of the spend that was cut. Above the target cost, the cut pays; below it, the spend was worth more than it cost.

A test that lowers the spend gets no vendor comparison.

### 21.4 The simple check: before and after, against control

Next to every twin estimate of a geo-cells test FOSIT shows a difference-in-differences on totals: expected = the cell's daily average before the test × the control markets' growth from before to during; incremental = observed − expected. The history is cut to whole weeks. It has no range of its own and decides nothing. It is there because it is the number an analyst computes first: when it falls outside the twin's range, the report says so and asks for a closer look.

### 21.5 Evidence

`tests/test_change.py` reads the shipped examples as spend-change tests: the sales numbers do not move when a plan gains the field; the money of a heavy-up divides the extra spend only; a 10% drop put into a cell's sales is found and read as a drop; a cell with no drop is "safe" only at a limit that its range rules out; a pause with no limit never says "safe". The estimator is that of §4 and §5, so its coverage is that of §12 and §5.6. **Not measured:** a test with markets where the ads already run has a history that includes the ads' effect, which the twin handles like any stable level; a spend that changed during the history weakens the twin, and the pre-period fit check is the only guard.

---

## 22. Look back: markets that already differed

> **In plain English:** Sometimes the test already happened by accident: the ads ran in some markets and not in others. FOSIT can build a twin for those markets and read the gap. Nobody locked the markets and dates first, and nobody chose them for balance, so the result is **a direction at most**, never proof. It is the honest way to use data that exists, and a first step to a planned test.

`core/fosit/lookback.py` builds the settings of a geo-cells read from what the person names: the markets that got the change, the dates, and optionally the control markets (default: every other market). The method settings are the defaults of a planned test (§16), with the loosest fit limit a plan can lock (15%), fit on weekly totals for a small group (§9.3), and up to 26 weeks of history (at least 8).

Every cell gets the ceiling of §19.1: its grade is "direction only" or "only noise", the headline says "the numbers point to …", and the report opens with the reason. The report asks why these markets got the change and the others did not: if the reason is linked to sales (a strong market, a store opening, a local promotion), the result is not about the ads, and no check in FOSIT can see that.

A campaign that ran in every market at the same time has no markets to compare, and FOSIT does not read it (§18.4).
