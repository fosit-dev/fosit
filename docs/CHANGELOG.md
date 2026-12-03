# Changelog

All notable changes to FOSIT are documented here. Changes to methodology, defaults, or validation tolerances are always listed, because they can change results.

## [Unreleased]

### Fixed and changed after the first independent review, batch 1 (2026-12-03)
An independent analyst reviewed `main` at `c02fd2a` and drafted 14 issues. Each was checked against the code; all held. This batch covers what a person is told, the one confirmed bug, and the evidence for the estimator question. Batches 2 and 3 follow.
- **Fixed: vendor-comparison ranges were cut off at the edge of their grid (METHODOLOGY §7.2 step 5).** The joint region is wider than each cell's own interval, and the grid never grew, so a region that reached the edge was read as ending there. The error ran one way: a range too narrow. On `examples/vendor_split` the 95% range of the difference in orders per 1,000 spent printed as 3.6 to 110.1; it is −10.0 to 110.1. The grid now grows on the side the region reaches (same step, old points kept, up to three times), and a level whose region still reaches an edge gets no range ("not defined") and no "distinguishable" call. **Results that change:** 95% comparison ranges in reports and in `results.csv` can be wider. Decisions of plans locked by the app or the skill (α = 0.10) did not change on the three shipped examples; on 200 synthetic panels with a real difference between the cells, 5 calls went from "distinguishable" to "not distinguishable". A plan with α = 0.05, or with 90% as its only reported level, could get a false "distinguishable"; `examples/vendor_split` at α = 0.05 did. New result fields: `grid_extended`, `open_levels`. `joint_p_values` now works row by row, with the same result.
- **Changed: the answer in plain words follows what the plan locked (§8).** "Did not cause enough extra sales to pay off" and "do not spend more … or stop it" appear only when the plan locked a target and the read used it. With the planner's default ("I'm not sure yet") the answer says that the test found no effect of the size it was built to see, and gives the cost per extra order that the range still allows. A positive result is no longer called "works": the answer gives the cost per extra order and, when the result has it, the extra revenue for each 1 of spend, and says so when that is below 1. Labels on the interactive page: "The ads caused extra sales", "No effect of a useful size". The page always builds the answer from today's wording, so an older results file reads the same. New result field: `meaningful_basis_kind`. No verdict changes.
- **Changed verdict rule: a locked target is never replaced (§8).** A plan that locked a target iCPA or a break-even iROAS needs the spend to apply it. Until now, a read without the spend file compared the result with the planned minimum detectable lift and did not say so. Now the threshold is not defined for a cell without spend: "positive" and "negative" stand, and a range that includes zero is **inconclusive** ("the test cannot tell without the spend file") where it could read "no detectable lift" before. A new check row, "Worthwhile effect", names the cells. Loading the spend file gives the verdict that the plan locked. Plans with the default basis (planned MDE) are not affected. Evidence in METHODOLOGY §8: on `examples/vendor_split` with a target of 60, the old stand-in said "no detectable lift" for Vendor B where the locked rule says "inconclusive".
- **Early reads decide nothing in words.** On an early read every action is "do not decide yet", and a comparison names no winner. Verdict logic is unchanged.
- **Every comparison carries the markets sentence (§7.3).** It now comes with the answer itself, so the interactive page has it too; the web results, the PDF and the skill report each show it once.
- **Fingerprint check on Windows.** The documented one-liner opens the plan as UTF-8 (the system default code page gave a wrong hash for plans with non-ASCII text). `.gitattributes` keeps LF line endings so the engine fingerprint is the same on every checkout; the order helper writes LF. The Python tests now run on Windows as well as Ubuntu.
- **New evidence: `validation/stress_study.py` (§5.7).** Geo cells when the test period is not like the history, paired by seed, 200 panels in 12 minutes. A holiday-style surge in the test window adds about 1.3% of the cell's sales to the estimate (a true 10% lift reads as about 11%), and a decline takes the same away; false positives and coverage hold. The cause is the additive fixed effect on raw sales. Stated as a limitation in §15; an indexed option for geo cells is to be decided. Runs in CI on manual dispatch.
- **Docs corrected to match the code:** §7.2 step 1 (grid points are extra refits), §9.2 step 3 (strata are drawn uniformly), §10.1 (number of placebo windows), `crossover.find_halves` (ranked by balance). The calibration study's plan builder is now shared with the stress study.

### Changed: planning adapts to the reader, in plain words and pictures (2026-11-16)
- **The Plan screens use the Brief / Guided / Full switch.** Brief asks the fewest questions and FOSIT chooses the rest (test lengths, cooldown, history, group sizes). Guided (the default) explains each step and shows a picture. Full shows every setting with the technical names. The first Plan screen asks "How much detail do you want?", so a newcomer finds the switch.
- **The question first.** Step 1 asks "What do you want to find out?" ("Which vendor brings more extra sales?" or "Do my ads bring extra sales?") and then offers the three test types that answer it. Each test type has a picture of the country (who has the ads where), one plain sentence and "Good for…". The old template names ("National campaign with a holdout", "Small business: halves take turns") are now "Ads everywhere, except a small part" and "Two halves take turns"; the technical name shows at Full.
- **Pictures that follow the choices** (`web/src/components/Visuals.tsx`, the same pictures as the interactive reports): the numbered steps of the chosen test, a share bar for the groups, a timeline that moves with the dates, the block strip of a crossover, and "Will the test see it?" on the chosen design (a slider for the expected cost of one extra order, with the chance per vendor in words). With revenue as the goal, the slider and the money line use the return for each 1 of ads; before, they showed a cost per order computed from revenue.
- **No test-design words unless the person asks for them.** At Brief and Guided the screens say *vendor*, *group of markets*, *markets with no test ads*, *extra orders*, *the smallest rise in sales the test can see* and *cost of one extra order*. "Cell", "MDE", "iCPA", "iROAS", "fit error" and "balance gap" show at Full. Every ⓘ title now says the idea first and the term in brackets ("Smallest effect the test can see (minimum detectable effect, MDE)"). `web/tests/words.test.ts` and `web/e2e/levels.spec.ts` check the wording, the sentence lengths and the three levels.
- **Neutral names by default.** The groups start as "Vendor A", "Vendor B" (or "Campaign" for a one-campaign test), not "Cell 1", "Cell 2". A name that the person typed stays when the test type changes.
- **A hint for a small business.** When the sales file shows about 400 orders a day or less and the chosen test is not "Two halves take turns", the data step says so and offers to switch (METHODOLOGY §14.1; below about 100 a day no geo design passes, §9.3). It is a hint only: the search, the gates and the statistics are unchanged.
- **Lighter for visitors and search engines.** The Python engine (about 28 MB) now loads when the person first clicks, types or touches the tool, not on every page view; a `#read` link still loads it at once. New build flag `VITE_ROBOTS` (off by default): an embedding site sets `noindex, indexifembedded` so the app's own address is not indexed as a second page. The README links the hosted tool.
- **No change to the engine.** `core/` is untouched, so the engine fingerprint is the one of the review version (`v0.1.0-review.1`). Plans, results and reports are the same; only the Plan screens and the intro changed.

### Changed: the crossover's carryover limit is measured and disclosed; status text made consistent (2026-11-15)
- **Investigated** (commit 65a5e39): the halves-take-turns estimate is too low whenever the ads' effect is still building or fading after the washout, and its range can then miss the truth. This is a property of the design (it shows with no noise at all), not a coding error, and the test of "no effect" stays exact. New figures, against all extra orders: about 19% low with 2-week blocks when the assumed 3-day half-life is right; about 48% low, with the range covering the truth about half the time and wrongly ruling out the planned lift 36% of the time, if the effect really fades over 7 days (METHODOLOGY §14.3, §14.5). The low end of the range held in every scenario. No change to the estimator or its decision rules.
- **Disclosed:** every crossover result (app, PDF, interactive page, skill report) now states the locked planning half-life and what a longer effect does; a crossover "no detectable lift" says to find out how long the effect lasts before stopping the campaign. The planner explains the choice and suggests 4-week blocks when unsure. The page no longer says the halves "do not mix".
- **Planner:** a crossover test length is offered only if the sales history is at least as long (a 32-week test with 26 weeks of history could never be sized).
- **Validation study fixed** (`validation/crossover_study.py`): it now plans with the app's planning half-life for the block length (4-week tests were planned with 3 days), draws schedules from their own random stream (sharing the planner's stream had inflated "positive" with no effect to 9% for 6 blocks), reports panels it can't size instead of assuming a 30% lift, and counts the extra orders after the test as part of the truth. §14.5's old 4-week row (−21%, 84%, 9.2%) could not be reproduced and is replaced.
- **Status:** README, METHODOLOGY, SCHEMA and PREREGISTRATION now all say pre-release and not yet independently reviewed; the README says GeoLift cross-checks the geo-cells estimator only. The app footer shows "Review status (none yet)", the version, the engine fingerprint and the git commit, which `fosit-core.json` now records. REVIEW.md explains how to check which version a site runs. New tests keep the documented bias figures, the status lines and the half-life rule (web, CLI, study) in step.

### Added: answers at the reader's level, interactive pages, and realistic data rules
- **The answer first, in plain words.** Every read now starts with "The answer": per vendor, one headline ("Vendor A caused about 1,240 extra orders."), one detail with the range and cost, and one action ("What to do: …"), plus the vendor comparison. Written in Simplified Technical English (ASD-STE100 style) in `core/fosit/explain.py`, and shared by the web app, the PDF, the interactive page and the skill's `report.md`. With a locked target iCPA or break-even iROAS, the action says if the campaign pays off.
- **Brief / Guided / Full.** A detail switch for leaders, marketers and analysts, in the web app header and in every interactive page. Brief hides tables and shows only the checks that did not pass; Full opens the numbers and the details. Warnings show at every level.
- **Interactive HTML plans and reports.** One self-contained file (offline, no network requests) next to the PDF: the anatomy of the test as numbered steps, a timeline and block schedule, charts with hover and a running total of extra orders, "Is it worth the money?" and "Will the test see it?" sliders, and a checklist for each team. Web app: "Download interactive plan / report (HTML)". Skill CLI: `designs.html`, `plan.html`, `report.html`, and a new `anatomy` command with `--level`. Plan appendices now also store the planning power curve (`points`, `baseline_test_total`) for the slider; they stay outside the fingerprint.
- **Realistic data rules (METHODOLOGY §11.1).** A read that misses at most 2 days at the end of the cooldown (or of a crossover's last block) is final, not an early read. A sales file that starts after the plan's history start is used when at least 8 weeks of history remain (a History warning says so); otherwise the error names the exact dates to add. The planner no longer asks for more than 8 weeks of history. No change to estimates when the data is complete.
- **Skill:** writing rules and a words list (`references/writing.md`), anatomy pictures for the chat (`references/anatomy.md`), guidance to read the person's level and to work as a realistic statistician, and a new eval (`read-for-busy-cmo`).

### Added: geo crossover for small advertisers (METHODOLOGY §14)
- For advertisers at a few hundred orders a day or less: two balanced halves of the country take turns having the ads in 2- or 4-week blocks, on a random balanced schedule locked in the plan. Estimate: two-way (half + block) comparison of log sales after a washout; exact randomization test against every balanced schedule. New Plan template ("Small business: halves take turns"), lock step with the schedule, PDF, Read (block-by-block table, schedule-followed check), skill CLI (`--design crossover --lingering short|long`), example `examples/crossover_small`, `validation/crossover_study.py`.
- Evidence (200 synthetic state panels per row, 16 weeks): no effect, 91.5–94% coverage and 3–4.5% false positives; the planned MDE detected 85–88% of the time; median planned MDE 15.6% at 50 orders a day, 10.6% at 100, 7.5% at 400 (geo designs: none at 50, about 24–28% at 400). Estimates err about 15% low (cautious). Lingering effects weaken it; 4-week blocks help.
- Rejected after simulation: national on/off weeks (too weak), larger geo fit blocks (no viable design below ~100 orders a day).
- Plan schema: `design.type: crossover` with `block_days`, `washout_days`, `schedule`, `planning_half_life`; method enums gain `crossover_twfe`, `randomization`, `balanced_schedules`, `abs_tau`, `none`. METHODOLOGY sections after §13 renumbered (limitations §15, defaults §16, references §17).

### Changed: small advertisers can now get a design (METHODOLOGY §9.3)
- **Found:** at a few hundred orders a day, the 10% daily fit gate rejected every design, because day-to-day chance alone exceeds 10% for a small group. In a real case (about 400 orders a day) a 40/40/20 vendor split scored 18% and the only passing option held out 56% of the country.
- **Fix:** when the smallest group a design may have would sell under 400 orders a day, the planner judges twin fit on weekly totals (automatic; can be forced either way). It's locked in the plan as `thresholds.pre_fit_period` and Read checks fit the same way. Estimates, ranges and power stay daily. Plans without the field are read exactly as before.
- **Evidence:** 200 synthetic state panels at 400 orders a day: the daily gate found no vendor-split design in 50 of 50 panels; the weekly gate found one in all of them, with 89% coverage and 6.2% false positives (vendor split) and 94% / 2.0% (national holdout); median planned MDE 28% and 24% for 4 weeks. A full weekly analysis was tried and rejected: too few points for the conformal test.
- `validation/calibration_study.py` gains `--orders-per-day` and `--fit-period`.

### Added: vendors split the country, plus a no-CTV group (METHODOLOGY §13.7)
- New Plan template: 2–4 vendors each run in their own part of the country (for example 40% each) and a holdout with no CTV (default 15%–25% of sales) is the yardstick. Each vendor gets its own twin of the holdout, from its own markets; vendors are compared with the joint head-to-head. Read and the PDFs say which vendor ran where. New in-app example `examples/vendor_split`.
- Validation (200 synthetic state panels): no effect, 90.7% coverage and 3.6% false positives; planned MDE detected 86%; head-to-head held the true difference 99.5% of the time and found a planned-MDE difference half the time.
- Plans now lock a pre-period fit limit of 1.5 × the worse of the holdout fit and the in-sample fit the Read module recomputes (§9.3). Using the holdout fit alone set limits a good holdout design could miss at read time.

### Added: getting back to Read, and help from a person
- After locking, "Go to Read results with this plan" opens Read with the plan loaded. The email text and the plan PDF include a link back to the tool that opens straight on Read (`#read`, also on the embedding page).
- Optional offer of a free planning call (`VITE_CONSULT`, off by default): a header button, a callout on the intro and on the first Plan step. With `VITE_CONSULT=host` the embedding page opens its own contact form; the click sends nothing from the tool.

### Added: national holdout (METHODOLOGY §13)
- A new design for one campaign that runs nationally: it runs everywhere except a planner-chosen holdout (default 10%–20% of sales, at least 10 markets). Plan: new template, a required question about whether the campaign ran before the test (only "off everywhere" or "on everywhere" can be measured), holdout-share settings, design cards, lock step, email and plan PDF. Read: holdout wording, chart and report. A second in-app example, `examples/national_holdout` (US states).
- Method: the twin is built **for the holdout, from the markets with ads**, on series indexed to their own history. The gap is the share of sales the ads drove, applied to the markets with ads; iCPA uses actual spend. Building the twin the other way round (campaign markets from ~10 holdout markets) was tried and rejected: on 64 synthetic state panels it called a false positive 16% of the time, vs 5% for the method shipped.
- Plan schema: optional `commitment.design` (`type`: `geo_cells` | `national_holdout`, plus `ads_before_test`). Plans without it read as geo cells, so existing plans and their fingerprints are unchanged.
- Validation: `validation/holdout_study.py` (200 synthetic state panels) and `tests/test_holdout.py`. Results: close to unbiased (−0.6%), the planned MDE is detected 86% of the time (80% planned), but with no effect the 90% intervals hold zero only 83% of the time.

### Changed: placebo calibration of every range (METHODOLOGY §5.6) — can change results
- **Found:** for designs chosen the way the planner chooses them, plain conformal ranges were over-confident: with no effect, nominal 90% ranges held zero 83–84% of the time on synthetic state data and 85–86% on metro data, with 7–8% false "positive" verdicts (5% nominal). Cause: a twin's gap drifts slowly, and the test window sits at the end of the series, where drift is largest. More history, a different ridge penalty and per-market trends did not fix it.
- **Fix:** each cell is also checked against 40 placebo cells (markets without ads, same size, same dates, same estimator). The reported range is the hull of the conformal and placebo ranges, and the p-value is the larger of the two, so ranges never get narrower. The power simulation applies the same rule, so planned MDEs include it.
- **Result** (`validation/calibration_study.py`): states, two cells 83.7% → 93.5% coverage and 7.3% → 2.3% false positives; states, holdout 83.0% → 93.0% and 7.5% → 1.5%; metros, two cells 85.8% → 92.5%; metros, holdout 85.0% → 88.3%. The planned MDE is still detected 85–92% of the time. Planning takes about twice as long.
- Plan schema: `method.placebo_calibration` (`{"n": 40}`), written by the Plan module. Plans without it are read exactly as locked. Examples regenerated with it: the two-vendor and null examples keep the same data and truth; the national-holdout example's planned MDE rose from 6.9% to 8.8%, so its injected lift (1.5× the MDE) and its truth changed.
- `validation/holdout_study.py` is now `validation/calibration_study.py` (both designs, states or metros, with or without placebos).

### Added: Read module
- Core: `spend.py` (spend & delivery validation, leakage by destination) and `read.py`: per-cell estimates for every KPI with 90/95% intervals; incremental orders and revenue, lift, iCPA, iROAS and orders per 1,000 with intervals; verdicts (§8); joint-region head-to-head (§7.2); data-based honesty checks (§11); results CSV.
- Web: Read screens (load plan + fingerprint anchor + diff against the original; data files; six honesty checks; "other changes" question before results; per-cell results with charts; head-to-head; under the hood), CFO-ready PDF report with INTERIM label and "NOT THE PRE-REGISTERED ANALYSIS" watermark, results CSV, analysis config for re-running.
- `examples/`: two-vendor and null-effect datasets with a known truth (`generate_examples.py`), used by the in-app example and by `tests/test_end_to_end.py`.
- Browser tests: Read on the example, a tampered plan being caught, and Read on a phone in dark mode.

### Validation
- **Correction:** METHODOLOGY §5.1 wrongly said FOSIT's test statistic matched GeoLift's "Total". GeoLift uses the sum of |daily residuals|; FOSIT uses |sum of residuals| (the average effect). Both are documented now, `sum_abs` is available as an option, and the GeoLift comparison is done with the statistics matched.
- **GeoLift validation passes** (CI run 6). With the same λ and statistic, point estimates agree to within 1e-5, p-values are identical in all 6 cases, and CI bounds agree within 0.2–1.4% of width. With each tool's defaults, FOSIT detected all 3 real effects (GeoLift: 0) and gave one false positive in 2 nulls (GeoLift: 0). Details: METHODOLOGY §12.

### CI
- GeoLift validation: authenticated R installs from GitHub, R 4.5 (required by `bsts`, a GeoLift dependency), and augsynth pinned to 65c5a6f (2026-03-11), the version GeoLift was built against. Newer augsynth crashes inside GeoLift's `summary()` call. Runners pinned to Ubuntu 24.04; actions updated to current majors.

### Changed
- The plan now locks `decision.planned_mde_lift`, so "no detectable lift" can't be redefined after the results are in (§8).

### Added: Plan module (web)
- `/web`: React + TypeScript + Vite app; Python core runs in Pyodide 314 (Python 3.14) in a Web Worker. Pyodide and the numpy/scipy/pandas wheels are self-hosted (SHA-256 checked at build time); the core ships as a reproducible zip whose hash goes into every plan.
- Screens: "Why this exists" (flyer story), then a 7-step Plan wizard (template → test → sales data → markets → timing → find markets → lock & share), ⓘ explanations with "Read more" / "See the code" links, light/dark themes, mobile layout.
- Sales data: CSV upload, order-export helper (ZIP → CBSA/state via the shipped crosswalk, or a user mapping), clearly-labelled synthetic sample data on real metro areas.
- Locked plan: RFC 8785 + SHA-256 in the browser (Web Crypto), JSON and PDF (jsPDF) downloads, optional coin flip, email text. TypeScript and the documented Python one-liner are tested against the same fixture.
- Privacy: Content-Security-Policy `connect-src 'self'`; Playwright test runs the full flow on canary data and fails on any off-origin, non-GET or data-carrying request.
- `docs/REVIEW.md` placeholder; CI job for the web app.

### Changed
- Power simulation picks the history length per test length, keeping 6 weeks spare so there are up to 7 placebo windows (METHODOLOGY §10.1). Previously one length was shared, so adding an 8-week option made the 4-week estimate worse.
- The calibration flag is now a one-sided binomial test (3+ false hits in 7 windows at α = 0.10). The old "above 1.5α" rule flagged almost every design when there were only 5 windows.
- Sample data volume set to about 1 order per 100k people per day (~3,000 orders/day nationally).

### Added: statistical core
- `/core` Python package (`fosit`), numpy/scipy/pandas only (the Pyodide set):
  - `panel.py`: KPI-history validation (SCHEMA.md §1) and the geo × day panel.
  - `ascm.py`: ridge-augmented synthetic control with fixed effects; λ by time-series CV with the 1-SE rule.
  - `conformal.py`: conformal p-values, test-inversion intervals, joint head-to-head regions; moving-block (default) and iid permutations.
  - `estimate.py`: per-cell estimates and incremental totals.
  - `selection.py`: seeded stratified market search with share, balance and holdout-fit gates.
  - `power.py`: placebo-window power simulation, MDE, detectable iCPA/iROAS, power by budget.
  - `api.py`: JSON entry points for the web worker.
  - `synthetic.py`: factor-model panels with known effects for tests and examples.
- `core/fosit/geo_data/`: Census ZCTA→CBSA crosswalk (33,642 ZCTAs), CBSA/state attributes with Vintage 2025 populations, builder script and SOURCES.json.
- `/validation`: deterministic cases, GeoLift R harness (pinned commits), FOSIT-vs-GeoLift comparison with METHODOLOGY §12 tolerances; GitHub Actions workflows for unit tests (nightly 500-panel coverage) and validation.
- `schema/validate.py` CLI.
- 58 unit tests, including a coverage simulation.

### Methodology
- **Permutation scheme:** moving-block is confirmed as the default, with evidence added as METHODOLOGY §5.5 (500 panels: 92.2% coverage of 90% intervals and 8.0% false positives, vs 87.4% and 12.8% for iid). iid is available as a plan option. The locked-plan schema now has `method.permutations`.
- Recommended pre-period raised to "up to 26 weeks when available" (§5.5, power).
- SCM weights are solved by NNLS with a sum-to-one penalty row; the tiny ridge term ζ is dropped (§4.2).
- Market selection screens fit with plain SCM, then re-scores the best 60 with full ASCM (§9.3). Geos holding more than half the max cell share can't be treatment.
- Designs failing the power simulation's false-positive calibration check are ranked last (§9.4).

### Fixed
- p-values exactly equal to α are rejected (1 − 0.90 is 0.0999…98 in floating point).

## Draft docs (2026-11-02)
- Draft `docs/METHODOLOGY.md`, `docs/SCHEMA.md`, `docs/PREREGISTRATION.md`, `docs/UX_FLOW.md`.
- Draft `/schema` specs: KPI history, order export, spend & delivery, geo mapping, geo attributes, results (Frictionless Table Schema), and the locked plan (JSON Schema 2020-12).
- Provisional GeoLift validation tolerances (METHODOLOGY §12).
