import { describe, expect, it } from "vitest";
import { h2hSentence } from "../src/read/text";
import type { H2HMetric, HeadToHead, ReadResult } from "../src/read/types";

// METHODOLOGY §8: an early read never calls a comparison. The engine sends `distinguishable: null`; a results file from
// an older build can still hold true or false. The sentence in the app's "In numbers" card and in the PDF must not call it.
describe("the comparison sentence", () => {
  const metric = (distinguishable: boolean | null): H2HMetric =>
    ({ estimate: 57, intervals: { "0.9": [28.5, 83.3] }, distinguishable, note: "" }) as unknown as H2HMetric;
  const pair = { a_label: "Vendor A", b_label: "Vendor B", kpi: "orders", metrics: {} } as unknown as HeadToHead;
  const result = (interim: boolean) => ({ interim, decision_level: 0.9 }) as unknown as ReadResult;
  const say = (d: boolean | null, interim: boolean) => h2hSentence(pair, "delta_incremental_per_1000", metric(d), result(interim), "USD");

  it("says too early on an early read, whatever the file holds", () => {
    for (const d of [null, true, false]) {
      expect(say(d, true)).toContain("Too early to compare");
      expect(say(d, true)).not.toMatch(/istinguishable/);
    }
  });

  it("calls a final read, and does not call a range that has no call", () => {
    expect(say(true, false)).toContain("Distinguishable from zero");
    expect(say(false, false)).toContain("Not distinguishable on this evidence");
    expect(say(null, false)).toContain("Not defined");
  });
});
