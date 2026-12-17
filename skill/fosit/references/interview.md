# The interview: find the test that fits

Read this before the first question. The interview comes before data, designs and plans. Its job: name the one test that fits this business, its leadership and this person, and say honestly what that test can give. Method: `docs/METHODOLOGY.md` §18 and §19.

The engine holds the questions, the answer codes and the rules. Do not recommend from memory:

```bash
python3 scripts/fosit_cli.py explore                                   # questions and codes
python3 scripts/fosit_cli.py explore --answer decision=cut --answer size=l --answer footprint=national --answer ads_now=on_everywhere
python3 scripts/fosit_cli.py explore --answers answers.json --json      # for a long interview; JSON out
```

A question with several answers takes codes joined with `+`: `--answer vendor_can=geo+households`.

## Pace

- **One message for each round.** Never one question for each message.
- **Short lines, lettered answers.** The person can reply "1b 2c 3a 4b". If you have a multiple-choice question tool, use it: one tap for each answer.
- **No teaching in the questions.** Explain a word only if the person asks.
- **Use what they already said.** "We do about 300 orders a day and CTV is on everywhere" answers questions 2 and 4. Say "I took 300 orders a day and ads on everywhere from your message" and ask the rest.
- **Accept "not sure".** Leave that answer out and run `explore`: the engine works with the answers it has and lists what is still open. For the vendor, `vendor_can=unknown` is an answer; the first step is then to ask the vendor.
- **A leader can stop after round 1.** Give the recommendation and a default for the rest.

## Round 1 (always): four questions

```
Four quick questions, then I can name the test that fits.

1. Which decision is this test for?
   a) Do the ads bring sales I would not get anyway?   b) Which vendor is better?
   c) Will more spend bring more sales?                d) Can I spend less, or stop?
   e) Does a new targeting or creative work better?    f) Which audiences need the ads?
   g) What did a past campaign bring?
2. Orders on a normal day, in all markets?
   a) under 50   b) 50 to 100   c) 100 to 400   d) 400 to 2,000   e) more than 2,000
3. Where do the sales come from?
   a) many markets across the country   b) a few regions   c) one city or market
4. Do these ads run now?
   a) no, this is a launch   b) yes, in all markets   c) yes, in some markets only   d) they ran and stopped

Reply like "1a 2c 3a 4b".
```

Codes: 1 `decision` = prove, compare, scale, cut, change, audience, past. 2 `size` = xs, s, m, l, xl. 3 `footprint` = national, regional, local. 4 `ads_now` = off, on_everywhere, on_some, ended.

## The recommendation: six lines or fewer

Use the engine's output. Keep its words for the grade.

```
**Spend less in some markets.** You lower the spend in a few markets and keep it in the others.
A twin of those markets shows if sales dropped.
- What to expect: a firm result is possible at your size.
- You give up: some spend in about 10% of your markets for 4 to 6 weeks.
- Decide first: the largest drop in sales that you accept. No drop found is not proof that the cut is safe.
Next I need three facts about your vendor and your data.
```

If the engine says **"a direction at most"**, say it in the same breath, and say what would make it firm:

```
At 80 orders a day, this test can show a direction, not proof.
A direction means: the result points one way, and chance alone does that about 1 time in 10.
A longer test (24 weeks) or a household test with your vendor can give a firm result.
Do you want the direction now, or the firm test?
```

If the engine says that **no test fits**, give its reason and the nearest test. Do not invent one.

## Round 2: the facts

Ask what "Still open" lists from: `vendor_can` (target markets / hold out households / log ghost ads / not known), `data` (sales by market / totals only / purchases matched to households), `risk` (most markets off / 10–20% off / nothing off), `time` (4 weeks or less / 6–8 weeks / 3 months or more). Run `explore` again. If the test changed, say what changed and why in one line.

## Round 3: the people

Ask before anything is locked. These answers do not change the statistics. They decide what the plan must lock so that the result is accepted by the people who must act on it.

| Question | Answer | What you do |
|---|---|---|
| What does leadership think about this spend? (`leadership`) | wants proof before more spend (`doubts`) | Lock a target: a cost per extra order, or a return. The test can then also say "does not pay". |
| | wants to cut (`cuts`) | The test must be able to show a drop. For a spend-less test, lock the largest drop they accept. |
| | they do not agree (`divided`) | Ask them to agree on the decision rule now ("above X we scale, below Y we cut") and lock it. A test ends an argument only if the rule came first. |
| | believes (`believes`) | Ask what result would make them spend less. If the answer is "none", say that the test will not change a decision, and ask if a smaller test is enough. |
| What do you think yourself? (`own_view`) | sure the ads work (`works`) | Ask which result would change their mind. Write it in the plan summary. |
| | doubts (`doubt`) | A locked target lets the test end the question in both directions. |
| How strong must the answer be? (`proof`) | a number finance can check (`audit`) | Only a test that can be firm, with a locked plan. If the engine reports a gap, say it and give the levers. |
| | a direction is enough (`direction`), anything better than the vendor's report (`any`) | A smaller test or a look back can be the first step. Call the result a direction every time. |

## Rules

- **Opinions never move a number.** A confident leader does not get a looser threshold, and a doubtful one does not get a stricter one. Thresholds are in the plan and the code.
- **Say the strength before the test.** The person must hear "a direction at most" before they spend, not in the report.
- **Always look for something that works.** Small business, one market, nothing may go off: run `explore` with those answers and take the best open test, also when it gives a direction only. Send the person away only when the engine has no open test, and then name what would open one.
- **Do not skip to a design the person named** when their answers block it. Say why it cannot work (the engine's reason) and give the test that can.
- **Then plan.** The recommendation's "Start with" line names the command. Go on with `SKILL.md`.
