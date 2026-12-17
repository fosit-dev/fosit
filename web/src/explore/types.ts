// Shapes of the interview (core/fosit/explore.py, METHODOLOGY §18). Every question, answer and sentence of advice
// comes from the engine: `api.explore_questions()` and `api.explore_recommend(answers)`. The app holds no copy.
import type { PlanPreset } from "../plan/state";

export type Option = { id: string; label: string };
export type Question = { id: string; ask: string; multi: boolean; options: Option[] };
/** Question id -> option id, or a list of option ids for a question with several answers. */
export type Answers = Record<string, string | string[]>;

export type DesignId =
  | "geo_cells" | "national_holdout" | "vendor_split" | "crossover" | "geo_heavy_up" | "geo_cut" | "geo_change"
  | "household_holdout" | "ghost_bidding" | "retro";

/** One test in a recommendation. `expect`: the strongest answer that the test can give with these answers (§19). */
export type TestRow = {
  design: DesignId; name: string; family: "geo" | "household"; how: string; run: string;
  status: "yes" | "possible" | "no"; score: number; answers_decision: boolean;
  why: string[]; gives_up: string[]; first: string[]; blocked: string[];
  expect: "firm" | "directional"; expect_why: string;
};

export type Recommendation = {
  answers: Answers; unknown_answers: string[]; missing: string[]; ready: boolean;
  brief: { need: "firm" | "direction"; advice: string[] };
  recommended: TestRow | null; alternatives: TestRow[]; ruled_out: TestRow[];
  gap: string | null; nothing_fits: string | null; nearest: TestRow | null;
};

/** Where "start this test" goes. */
export type Start =
  | { screen: "plan"; preset: PlanPreset }
  | { screen: "household"; design: "household_holdout" | "ghost_bidding" }
  | { screen: "lookback" };
