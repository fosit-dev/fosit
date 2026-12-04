# Reading and explaining FOSIT results

Read this before explaining a `read` report. The aim is a summary a CFO can act on and nobody can accuse of spin.

Start with the answer. `report.md` begins with "The answer": one headline, one detail and one action per vendor, already in Simplified Technical English (`writing.md`). Use it, at the person's level. Then point to `report.html`: its "Is it worth the money?" slider lets them test their own value of one order.

## Verdicts (per vendor/cell, at the plan's 90% level)

| Verdict | Means | Say it like |
|---|---|---|
| **Positive lift** | the whole 90% range of extra sales is above zero | "Vendor A drove about 1,240 extra orders (90% range 910 to 1,830), at roughly $40 per extra order." |
| **No detectable lift** | the range includes zero, and even its top is below what would have been worthwhile | With a target in the plan: "We can rule out an effect large enough to pay off." With no target (the planner's "I'm not sure yet"): "The test found no effect of the size it was built to see. If the ads work at all, one extra order cost about $X or more." Do not say "did not pay off" or "stop it" unless the plan locked a target and the read used it. |
| **Inconclusive** | the range includes zero but also effects of a useful size; or the pre-period fit check failed; or the plan locked a target and the read has no spend to apply it (load the spend file and read again) | "The test can't tell either way." Explain why (small budget relative to sales, short test, noisy markets) and what would make the next test decisive. Don't hunt for a better cut. |
| **Negative lift: investigate** | the whole range is below zero | Unusual for advertising: check data problems, leakage, and the "other changes" answer before anything else. |

A **positive** verdict means that the ads caused extra orders. It does not mean that they paid for themselves, so never say "works" for it. Give the cost per extra order and, when the report has it, the extra revenue for each 1 of spend, and let the reader compare with their margin.

On an **early read**, FOSIT gives no verdict: every vendor reads "too early to tell" and no comparison is called. Give the numbers so far, no decision and no winner, and say when the test ends. Do not read a verdict into the numbers yourself: taking the first "positive" from several looks about doubles the false alarms (METHODOLOGY §8).

Always give the range with the number. The point estimate alone overstates certainty.

## iCPA and iROAS
- **iCPA** = spend ÷ extra orders. When the range of extra orders includes zero, iCPA has **no upper limit**: say "at least $X; we can't rule out zero extra orders", never a single number.
- **iROAS** = extra revenue ÷ spend (2.0 = each $1 brought back $2 that wouldn't have come otherwise).
- **Extra orders per 1,000 spent** is the safest comparison between vendors: it stays meaningful when one vendor's lift is near zero.

## Head-to-head
"Distinguishable from zero" means the data can tell the vendors apart; "not distinguishable on this evidence" means it can't, even if one point estimate looks better. Always add the standing caveat: **the vendors ran in different markets, so this compares vendor + markets** (FOSIT balanced the markets at planning time, which is why it's still fair, but not identical).

## Honesty checks (lead with any that aren't PASS)

| Check | If it warns or fails |
|---|---|
| **Plan match** | FAIL: the plan was changed after locking, or this isn't the plan from the email. The report is not the pre-registered analysis; say so first. WARN: no fingerprint given; ask for the one from the pre-launch email. |
| **Pre-period fit** | The twin didn't track the markets well before the test; affected cells are inconclusive by rule. |
| **Geo leakage** | Ads ran outside assigned markets (>5% of impressions): lift is biased toward zero, comparisons blurred. Name the vendor. |
| **Spend balance** | Actual split or delivery differed from plan; iCPA/iROAS use actual spend so they stay right, but sensitivity was lower than planned. |
| **Timing** | An early read: the data or the calendar ends more than 2 days before the planned end, so the numbers can change and FOSIT gives no verdict yet. Data that ends 1–2 days early is normal (exports lag) and FOSIT reads it as final: do not ask for a new file. |
| **History** | The sales file starts after the plan's history start, but at least 8 weeks remain, so FOSIT used what it has. Nothing to do. |
| **Worthwhile effect** | The plan locked a target, and the read has no spend to apply it. FOSIT uses no other threshold, so a range that includes zero is inconclusive. Ask for the spend file and read again; do not judge the result by another number yourself. |
| **Other changes** | A promotion, price change, stock-out or other channel differed across markets: the ad effect is mixed with it. Never mark this as passed unless the person confirmed it. |

## For national holdouts and vendor splits
The effect is measured in the held-out markets (no ads) against a twin of them built from the markets with ads, and applied to the markets with ads. In words: "the held-out states sold X% less than they would have with the ads; applied to the states where the ads ran, that's N extra orders." If the campaign was always on before the test, add that the number is cautious (past ads keep working for a while after they stop).

## For a crossover (halves take turns)
Every crossover result carries a note with the fade assumption the plan locked (3 days for 2-week blocks, 7 for 4-week). Read it to the person, in their words:
- The number of extra orders is likely too low: about 20% low on average, even if the assumption is right.
- "At least X extra orders" (the low end of the range) is the safest sentence to quote.
- The report has a table, "If the ads' effect lasts longer": how far below the truth the number reads when the effect fades by half in 1, 3, 7 or 14 days. Use it to answer "how wrong can this be?". Do not multiply the result by a row: FOSIT does not correct the number, and nobody knows which row is true.
- If the ads keep working longer than assumed, the true effect is larger, and "no detectable lift" or "does not pay off" can be wrong. Before anyone stops a campaign on a crossover result, ask how long its effect lasts (METHODOLOGY §14.5).

## CFO summary template
```
## What we tested
<vendors / campaign>, <dates>, <markets>, <budget>. Plan locked and sent to all parties on <date> (fingerprint <short code>).

## What we found
<one line per vendor: verdict, extra orders with range, iCPA or iROAS with range>
<head-to-head line, with the markets caveat>

## How sure we are
<checks: all passed / which didn't and what it means>. Ranges are 90% confidence ranges; the method is open source and was fixed before launch.

## What it means for the budget
<decision implied by the target iCPA / break-even iROAS, or "not decisive; to get a decisive answer next time: …">
```

## Things not to do
- Don't round a range away or quote only the point estimate.
- Don't re-run with different markets, dates or KPIs to "check robustness" and then report the better one.
- Don't call a "no detectable lift" a failure of the test: it's an answer.
- Don't present synthetic examples as real results.
