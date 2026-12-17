# Choosing a FOSIT design

Read this when recommending a design or answering "how should we test this?". Source of truth: `docs/METHODOLOGY.md` in the FOSIT repository. To show the person how a design works, use the pictures in `anatomy.md`.

Recommend **one** design for the decision they need. Show alternatives only when they ask, when the first choice cannot work, or when you talk with an analyst.

The interview (`interview.md`, `fosit_cli.py explore`) picks the design from the person's answers. Use its recommendation; this file has the detail for each design.

## The designs with markets

### Geo cells (`--design cells`)
Each vendor gets its own small set of markets (default 3–15% of national sales per cell); everything else is a shared control that sees no test ads. A twin of each cell is built from the control markets. A new plan first scales each control market to the cell's average sales, so the twin follows a rise or fall in all markets in percent (the plan locks `method.donor_scale`; a plan locked before that is read as it was locked, and its report says so).
- **Best for:** a clean vendor-vs-vendor comparison or a single channel test (`--cells 1`) where most of the country can go without the test media for a few weeks.
- **Trade-off:** only a small share of sales is "in test", so detectable lifts depend heavily on budget.
- Up to 6 cells.

### National holdout (`--design holdout`)
One campaign (one vendor, or several running together) runs everywhere except a planner-chosen holdout (default 10–20% of sales, at least 10 markets). A twin of the **holdout** is built from the markets with ads; the gap is the share of sales the ads drove, applied to the markets with ads.
- **Best for:** advertisers who won't switch CTV off in most of the country, or an always-on campaign.
- **The one rule:** during the history period the campaign must have been **off everywhere** (a launch) or **on everywhere** (always on). If it ran in only some markets, the twin learns a bent relationship: don't plan it; suggest a clean few weeks first.
- **Always-on:** held-out markets go dark at the test start; past ads keep working a while, so the result understates the campaign a little (cautious). Keep the holdout dark through the cooldown.
- Assumes the ads would have worked in the holdout like in the markets its twin leans on.

### Vendor split (`--design split --cells 2..4`)
Vendors split every market that isn't held out (for example 40% / 40%), and a no-CTV holdout (default 15–25% of sales) is the yardstick. Each vendor gets its own twin of the holdout, built only from its own markets; vendors are then compared head-to-head.
- **Best for:** "we want both vendors running at scale, and still know which one works".
- Same history rule as the national holdout.
- The split is balanced on sales and population; a single market with a large share of sales at an unusual rate per person can make every split fail the balance check: exclude it (`--exclude ID:reason`) or accept that no fair split exists.

### Halves take turns, for small businesses (`--design crossover`)
Two balanced halves of the country take turns having the ads, every 2 weeks (or 4), in a random balanced order drawn when the plan is locked. Both halves face the same season and news at once, so the gap when one has the ads is what the ads did; an exact randomization test against every other balanced schedule gives the range. Every market gets the ads half the time and spend isn't cut.
- **Best for:** one campaign at a few hundred orders a day or less, where geo designs can't detect anything useful (below ~100 orders a day none can be planned). On synthetic state data: smallest detectable lift about 16% at 50 orders a day, 11% at 100, 7.5% at 400, for a 16-week test.
- **Ask how long the ads keep working after they stop.** A few days → `--lingering short` (2-week blocks, 16 or 24 weeks). A week or more → `--lingering long` (4-week blocks, 24 or 32 weeks). **If they are not sure, choose `long`:** about as sensitive (smallest detectable lift 11.2% vs 10.6% at 100 orders a day), much less wrong, 8 weeks longer. A test length is planned only if the sales history is at least as long.
- **The crossover's known limit (METHODOLOGY §14.5).** Its estimate is too low even when the fade assumption holds (about 20% with 2-week blocks). If the ads keep working longer than chosen, it is much too low (about 50% for a 7-day half-life with 2-week blocks), its range can miss the true number, and "no detectable lift" can be wrong. The low end of the range ("at least X extra orders") held in simulation. Say this when you recommend the design, and again when you read it. Effects that last two weeks or more are out of reach.
- **Vendors must switch targeting between the halves on the schedule's dates.** The read checks impressions that landed in the dark half.
- Lock with `lock DIR --weeks <test length> --confirm-targeting` (no `--ads-before`, no coin flip: the schedule is the randomization). The plan summary lists the dated schedule; send it with the plan.

## Tests that change the spend (`--design cells --change …`, METHODOLOGY §21)
The ads already run. The test changes them in a few markets, and **the control markets keep their usual ads**. The market search, the twin and the checks are those of geo cells.

| `--change` | What the test markets get | The question it answers |
|---|---|---|
| `heavy_up` | More spend than usual | Does more spend bring more sales? |
| `cut` | Less spend than usual | Can we spend less? |
| `pause` | No ads | Can we stop? |
| `other` | A new targeting, creative or frequency at the same spend | Is the new approach better than the usual one? |

- **`--budget` is the change in spend**, not the total: the extra spend, or the spend that the test markets lose. The design table then shows the detectable cost of the change (for a cut: the detectable drop, and the spend saved for each lost order).
- **Usual spend** (`lock --usual-spend A,B` for each market set, or `--usual-spend-national X`, shared out by sales): what the test markets would get with no test. The read takes it from the spend file to get the change. Without it there are no cost figures.
- **A cut or a pause needs `lock --max-drop`** (a share, 0.03 = 3%): the largest drop in sales that the business accepts. "No drop of the size you set" needs the whole range below that limit. A range that includes zero and a larger drop is "the test cannot tell". **No drop found is not proof that the cut is safe**: say it when you plan and when you read. Without a limit the report never says "safe".
- **Is the limit reachable?** Compare `--max-drop` with the detectable drop in the design table. A limit smaller than the detectable drop will most likely end as "cannot tell": use more markets, a longer test, or a pause in place of a small cut.
- A heavy-up result is about the extra spend only. It can be lower than the average return: the next dollar often brings less than the first.
- No vendor head-to-head for a cut or a pause. FOSIT cannot see if the usual ads in the control markets changed: ask the vendor to confirm that they did not.

## Household tests (`household-size`, `household-plan`, `household-read`, METHODOLOGY §20)
The vendor splits households at random, one time, before the first ad. No markets, no twin, no sales history.

### Household holdout (`--design holdout`)
A random share of households (default 20%) gets no ads. FOSIT compares the share of households that buy in each group.
- **Best for:** one market or a few, a short test, an always-on campaign that cannot go dark in whole markets, a vendor that offers a holdout.
- **Limit:** every household counts, also those that the ads never reach. With low reach the effect is thin: at 15% reach the test needs about seven times the lift among reached households.

### Ghost bidding (`--design ghost`)
The same split, and the vendor logs a "ghost ad" each time it would have shown an ad to a control household. FOSIT compares households with a real ad against households with a ghost ad.
- **Best for:** low reach, and "which audiences need the ads?" (segments).
- **Needs:** ghost ads logged by the same rules as real ads (targeting, bids, frequency limits). FOSIT checks that the two groups have the same share of households with an ad opportunity. If they differ by more than 5%, it falls back to all households.
- With the exposure log and the purchase log, a purchase counts from the household's first ad opportunity.

### Both
- **Size first** (`household-size`): the table gives the smallest lift for a firm result and for a direction, for control shares of 10% to 50%. Under 30 buyers in the control group the result will be noise.
- **The measure is buyers** (households that buy at least one time), then revenue.
- **Name segments in the plan** (`--segments`). A segment that the plan does not name is a direction at most. Compare segments by extra buyers for each 10,000 households, not by purchase rate: the audience that buys most often may need the ads least.
- **The vendor does the split and the matching.** FOSIT cannot see either. Say so, above all when the vendor that runs the test is the vendor being measured. Ask how purchases are matched to households, and if the match is the same for both groups.
- **Three levels of data** give the same numbers: counts for each group, one row for each household, or logs (`data-formats.md`).

## Look back (`lookback`, METHODOLOGY §22)
The ads already ran in some markets and not in others, and nothing was locked. FOSIT builds a twin of those markets from the others and reads the gap, with the settings of a planned test.
- **Always a direction at most.** Nobody chose the markets for balance, and no fingerprint proves that the choices came first.
- Ask **why** those markets got the ads. A reason that is linked to sales makes the result unsafe, and no check can see it.
- Needs at least 8 weeks of sales before the start and at least 3 markets without the change.
- Several groups: `--group "West:CA,OR,WA" --group "South:TX,FL"`. A heavy-up or a cut: `--change heavy_up --usual-spend "West=20000"`.
- A campaign that ran everywhere at the same time cannot be read.

## Geography (`--unit`)
- **`cbsa` (US metro and micro areas):** hundreds of markets, sharper tests. Vendors usually target these via ZIP lists. Prefer it.
- **`state`:** only 51 markets, so twins drift more and ranges are wider (FOSIT's placebo check widens them honestly). Use it when vendors can only target states.
- **`custom`:** the advertiser's own market IDs (e.g. DMAs via their own ZIP mapping). Nielsen DMA definitions are proprietary, so FOSIT doesn't ship them.

## Sizing
- **Test length:** compare 3/4/6/8 weeks (`--weeks`). Longer usually detects smaller lifts, but each extra week needs history to simulate, so on short histories longer tests can look *less* sensitive. Trust the table.
- **Cooldown:** 7 days by default (measured, no ads) to catch delayed purchases; 0 or 14 possible.
- **History:** 8 weeks is enough to run a test; FOSIT uses up to 26 (`--pre-weeks`). Do not hold the work up for more history when they have 8 weeks or more. But say what more would buy: with under 26 weeks the design table can show "not sized (sales history too short)": about one plan in four in FOSIT's own tests at 18 weeks, none at 26 weeks or more (METHODOLOGY §10.1). "Not sized" does not mean a weak test: real reads of such plans still found a 20% lift 94 to 100 times in 100.
- **Detectable iCPA** is the decision-maker's number: budget ÷ (detectable lift × baseline sales). If the vendor's realistic iCPA is better (lower) than this, the test should see the effect; if worse, expect "inconclusive". Levers, in order: more budget, a longer test, bigger cells or holdout, metro areas instead of states. More history does not make the test itself stronger; under 26 weeks it helps the planner size it.
- **Budget split** between vendors can be uneven; iCPA and iROAS always use actual spend.

## Small advertisers
At a few hundred orders a day, day-to-day chance is larger than 10% in a small group, so a daily fit score would reject every design. The planner then judges fit on weekly totals automatically (`plan --fit-period auto`, the default) and says so in `designs.md`; the plan locks that choice. Estimates and ranges stay daily, and placebo calibration keeps them honest. Expect larger detectable lifts: on synthetic data at 400 orders a day, about 24–28% for a 4-week test at $50k per vendor. More budget relative to sales, or a longer test, is the main lever. Don't hold out half the country just to pass a daily fit score.

## Exclusions
Leave out markets with something unusual during the test (a local promotion, store opening, a market a vendor can't reach): `--exclude ID:reason`. Excluded markets are dropped from the analysis entirely.

## Defaults worth knowing
Decision level 90% (95% also reported); moving-block conformal inference with placebo calibration (40 placebo cells); geo cells: control markets scaled to the cell's size; fit gate ≤ 10% holdout error; balance gate ≤ 10% gap; power target 80%; leakage warning above 5% of impressions outside assigned markets.
