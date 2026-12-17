// The parts of the interview that need no screen: which question is next, and where a recommended test starts.
import type { Change } from "../lib/plan";
import type { Template } from "../plan/state";
import type { Answers, Question, Start, TestRow } from "./types";

const one = (a: Answers, key: string): string | null => {
  const v = a[key];
  return Array.isArray(v) ? v[0] ?? null : v || null;
};

export const isAnswered = (a: Answers, id: string) => {
  const v = a[id];
  return Array.isArray(v) ? v.length > 0 : !!v;
};

/** The words of an answer, for the list "Your answers". */
export function answerLabel(q: Question, a: Answers): string {
  const v = a[q.id];
  const ids = Array.isArray(v) ? v : v ? [v] : [];
  return ids.map((id) => q.options.find((o) => o.id === id)?.label ?? id).join("; ");
}

/** The next question of the first round, or null when the first round is complete. */
export const nextFirst = (firstRound: string[], a: Answers) => firstRound.find((id) => !isAnswered(a, id)) ?? null;

/** The next open question after the first round, in the engine's order. `skipped`: questions the person passed. */
export const nextMore = (order: string[], missing: string[], skipped: string[]) =>
  order.find((id) => missing.includes(id) && !skipped.includes(id)) ?? null;

/** Where a test starts in the app. A test with markets opens the Plan wizard on its test type (and on what the test
 * changes, METHODOLOGY §21); a household test and a look back have their own screens. */
export function startFor(test: Pick<TestRow, "design" | "name">, answers: Answers): Start {
  const ads = one(answers, "ads_now");
  const before = ads === "on_everywhere" ? "always_on" as const : ads === "on_some" ? "some" as const : ads ? "off" as const : undefined;
  const plan = (template: Template, change: Change = "launch", holdout = false): Start =>
    ({ screen: "plan", preset: { template, change, name: test.name, ...(holdout && before ? { adsBeforeTest: before } : {}) } });
  switch (test.design) {
    case "household_holdout": case "ghost_bidding": return { screen: "household", design: test.design };
    case "retro": return { screen: "lookback" };
    case "national_holdout": return plan("national_holdout", "launch", true);
    case "vendor_split": return plan("vendor_split", "launch", true);
    case "crossover": return plan("crossover");
    case "geo_heavy_up": return plan("single", "heavy_up");
    case "geo_cut": return plan("single", "cut");
    case "geo_change": return plan("single", "other");
    default: return plan(one(answers, "decision") === "compare" ? "two_vendor" : "single");
  }
}

/** The button that starts a test. */
export const startLabel = (t: Pick<TestRow, "design" | "family">) =>
  t.design === "retro" ? "Look back at these markets →" : t.family === "household" ? "Set up this test →" : "Plan this test →";

/** §19 in a few words: the strongest answer that this test can give. */
export const EXPECT: Record<TestRow["expect"], { label: string; tone: "ok" | "warn" }> = {
  firm: { label: "A firm result is possible", tone: "ok" },
  directional: { label: "A direction at most", tone: "warn" },
};
