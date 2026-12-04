# Independent review

**Status: one independent review has been completed (December 2026).** It looked at the code, the method and the wording of results, on synthetic data. It is not a validation on real campaign data, and the changes made after it have not been reviewed again. This page is linked from the app's footer and lists every review, good or bad, with its date, its scope and the exact commit reviewed.

## Reviews

### 1. December 2026

- **Delivered:** 2026-12-03.
- **Reviewer:** an independent analyst. The name, the affiliation and the report are the reviewer's to publish. This page will add them when the reviewer agrees.
- **Version reviewed:** `main` at `c02fd2a`. Its engine is the one of the tag `v0.1.0-review.1` (fingerprint `bcd3d3e4…`).
- **Scope:** the statistics code, [METHODOLOGY.md](METHODOLOGY.md) against the code, what the tool tells a person, and the reviewer's own runs on synthetic data. No real campaign data.
- **Outcome:** 14 issues. Each was checked against the code, and all 14 held.

What the issues were about, in our words:

- **What a person is told.** An answer could say that the ads "did not pay off" when the plan had locked no target, and that a vendor "works" after any positive result. A comparison of vendors did not always say that the vendors ran in different markets.
- **A wrong number.** The range of a vendor comparison was cut off at the edge of its grid, so it could print too narrow.
- **What a plan promises.** The design is picked and sized on the same weeks. The smallest effect a test can see rested on a few past windows and came as one number. An early read got a full verdict. Three or more vendors get no adjustment for the number of comparisons. The largest markets never get the test ads, and the tool did not say so. The money figures use the last four weeks of sales.
- **The estimate under a season.** A market-wide surge in the test window moved the geo-cells estimate up.
- **Smaller.** The documented fingerprint check gave a wrong hash on Windows. The halves-take-turns result did not show what a longer-lasting effect does to it. One step of the method document did not match the code.

What happened next ([CHANGELOG.md](CHANGELOG.md), the entries of 2026-12-03 and 2026-12-04):

- **Eleven issues led to a change in the tool or its documents.** The wording follows what the plan locked, and every comparison says that the vendors ran in different markets. The comparison's grid grows until the range closes. The fingerprint check gives the same hash on Windows, and the method document matches the code. An early read gets no verdict. The smallest effect comes with a range. The markets that never get the test ads are named. The halves-take-turns result shows how low it reads for longer-lasting effects. A new geo-cells plan brings each control market to the cell's level, which removed the season error in our simulations (METHODOLOGY §4.6).
- **Three are answered with a measurement, a note or a warning, and the method is the same.**
  - *Picked and sized on the same weeks.* Measured: on a long sales history a real test detects a lift equal to the planned MDE of the first-ranked design about 66% of the time, where the plan says 80% (§10.1, §15). The planner is not changed.
  - *Three or more vendors.* The answer states the chance of one false "positive". The ranges are not adjusted (§8).
  - *Money figures.* The planner warns when the test falls in a different season from the weeks its money figures use. The figures are not changed (§10.2).

What this review does not show:

- That FOSIT is right on real campaign data. The review and all of FOSIT's own evidence use synthetic data with a known truth (§15).
- That the changes made after it are right. They have our own tests and simulations behind them, and no outside reader yet.

## How to review FOSIT

1. Read [METHODOLOGY.md](METHODOLOGY.md). Every number the app shows links to a section of it.
2. Run the tests: `python -m unittest discover -s tests -t .` (Python core, including the coverage simulation) and `pnpm test && pnpm test:e2e` in `/web`.
3. Run the GeoLift comparison in [`/validation`](../validation/README.md).
4. Check the privacy claim yourself: open the app with your browser's network panel and run a plan. Only same-origin static files should load, and nothing should be sent.

Open an issue with your findings. We'll link it here whether or not we agree.

## Which version does a site run?

Every build of the web app writes `fosit-core.json` next to the app. It holds the engine fingerprint (`sha256` of the Python core bundle that does every calculation) and the git `commit` the build came from (`dirty: true` if it had uncommitted changes). The app's footer shows both. To check a site yourself:

1. Open `<site>/fosit-app/fosit-core.json` (or read the footer).
2. Check out that commit and run `python web/scripts/build_core_bundle.py`. The bundle is built reproducibly, so it prints the same `sha256` if the site runs that code.

As of 2026-12-04, the production site (adte.com) runs commit `7c6481f` (engine `bcd3d3e4…`): the engine that was reviewed, without the changes made after the review. The staging site runs a later commit of main with those changes; its footer names it. A change to the screens only (nothing under `core/`) keeps the engine fingerprint, so compare the commit as well as the fingerprint.

## Open questions for reviewers

- The crossover (METHODOLOGY §14) assumes that the ads' effect fades within days. Its estimate is low even when that is true, and its range can miss the truth when it isn't (§14.5). Since December 2026 the result shows how low it reads for half-lives of 1, 3, 7 and 14 days. Should the read also correct for the locked half-life, or refuse effects that last longer?
- On a long sales history the planned MDE of the first-ranked design is too good (§10.1). Should the planner size for more than 80% of past windows, or rank designs with near-equal MDEs by fit?
- With three or more vendors the ranges are not adjusted for the number of comparisons (§8). Should they be?
- The money figures use the last four weeks of sales (§10.2). Should they use the test's own season when the file has it?
