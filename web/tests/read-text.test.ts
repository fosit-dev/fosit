import { describe, expect, it } from "vitest";
import { answerBadge, cellSentence, gradeFor, gradeLabel, h2hSentence, simpleCheckWords, spendLine } from "../src/read/text";
import type { Answer, CellResult, H2HMetric, HeadToHead, ReadResult } from "../src/read/types";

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

// METHODOLOGY §19: every result has a grade. A direction is never shown as proof, and noise never gets a direction.
describe("evidence grades in the read", () => {
  const firm: Answer = { id: "cell_1", label: "Vendor A", verdict: "positive", headline: "Vendor A caused about 1,200 extra orders.", detail: "The 90% range is 400 to 2,000.",
    action: "Keep Vendor A.", evidence: { grade: "firm", lean: "up", label: "Firm", capped: false, reasons: [], sentence: "This is a firm result: the plan's 90% range decides it." } };
  const kpi = (over = {}) => ({ incremental: 1200, lift: 0.05, spend: null, intervals: { "0.9": { incremental: [400, 2000], lift: [0.01, 0.09] } }, ...over });
  const cell = (over: Record<string, unknown> = {}): CellResult => ({ id: "cell_1", label: "Vendor A", budget: 50000, spend: 48000, n_geos: 12, verdict: "positive",
    kpis: { orders: kpi() }, evidence: { grade: "firm", lean: "up", capped: false, reasons: [] }, ...over }) as unknown as CellResult;
  const result = (over: Record<string, unknown> = {}): ReadResult => ({ interim: false, decision_level: 0.9, primary_kpi: "orders", design: "geo_cells", change: "launch",
    cells: [cell()], summary: { cells: [firm], head_to_head: null, notes: [] }, ...over }) as unknown as ReadResult;

  it("uses the engine's own words for the badge when it sends them", () => {
    expect(answerBadge(firm).label).toBe("Positive lift");
    expect(answerBadge({ verdict: "inconclusive", pill: { label: "Points up, not proof", tone: "neutral" } })).toMatchObject({ label: "Points up, not proof", tone: "neutral" });
    expect(answerBadge({ verdict: "negative", pill: { label: "Sales dropped", tone: "bad" } })).toMatchObject({ label: "Sales dropped", tone: "warn" });
    expect(answerBadge({ verdict: "no_detectable_lift", pill: { label: "No drop of the size you set", tone: "good" } }).tone).toBe("ok");
  });

  // A ceiling comes from the engine (core/fosit/evidence.py: no locked plan, a plan that does not match its fingerprint).
  // The app adds none of its own: it shows the engine's badge, headline and grade as they are.
  const WHY = "the plan does not match the fingerprint from before the test, so nobody can check that the markets, the dates and the measure were set first.";
  const cappedAnswer: Answer = { ...firm, headline: "Vendor A: the numbers point to about 1,200 extra orders.", pill: { label: "Direction only", tone: "neutral" },
    action: "Use this result to choose the next step. Do not decide a budget on it alone.",
    evidence: { grade: "directional", lean: "up", label: "Direction only", capped: true, reasons: [WHY], sentence: `This is a direction, not proof. The numbers point to extra sales, but ${WHY}` } };
  const cappedCell = () => cell({ evidence: { grade: "directional", lean: "up", capped: true, reasons: [WHY], why_none: null } });

  it("shows a result that the engine capped as a direction: its badge, its grade, and no 'drove'", () => {
    const r = result({ cells: [cappedCell()], summary: { cells: [cappedAnswer], head_to_head: null, notes: [] } });
    expect(answerBadge(r.summary!.cells[0])).toMatchObject({ label: "Direction only", tone: "neutral" });
    expect(gradeFor(r, "cell_1")).toMatchObject({ grade: "directional", label: "Direction only", capped: true });
    const say = cellSentence(r.cells[0], r, "USD");
    expect(say).toBe("Vendor A: the estimate is 1,200 incremental orders (90% range: 400 to 2,000). This is a direction, not proof.");
    expect(say).not.toMatch(/drove|caused/);
  });

  it("names a grade as the engine does: 'only noise' is for a range that was judged", () => {
    expect(gradeLabel({ grade: "firm" })).toBe("Firm");
    expect(gradeLabel({ grade: "directional" })).toBe("Direction only");
    expect(gradeLabel({ grade: "none" })).toBe("Only noise");
    expect(gradeLabel({ grade: "none", why_none: null })).toBe("Only noise");
    expect(gradeLabel({ grade: "none", why_none: "early" })).toBe("Too early to tell");
    expect(gradeLabel({ grade: "none", why_none: "unusable" })).toBe("No result");
  });

  it("never shows 'Only noise' on an early read", () => {
    const tooEarly = { grade: "none" as const, lean: null, label: "Too early to tell", capped: false, reasons: [], sentence: "It is too early for a grade." };
    const early = (answerEv: Answer["evidence"], cellEv: Record<string, unknown>) => result({ interim: true, cells: [cell({ verdict: "inconclusive", evidence: cellEv })],
      summary: { cells: [{ ...firm, verdict: "inconclusive", headline: "Vendor A: it is too early to tell.", evidence: answerEv }], head_to_head: null, notes: [] } });
    // the engine marks the cell's grade as early, and names it
    const r = early(tooEarly, { grade: "none", lean: null, capped: false, reasons: [], why_none: "early" });
    expect(gradeFor(r, "cell_1")).toMatchObject({ label: "Too early to tell" });
    // a result from an engine that did not mark early reads: no grade at all, not "Only noise"
    const noise = { ...tooEarly, label: "Only noise", sentence: "There is no direction: the 80% range includes zero." };
    expect(gradeFor(early(noise, { grade: "none", lean: null, capped: false, reasons: [] }), "cell_1")).toBeNull();
    expect(gradeFor(early(noise, { grade: "none", lean: null, capped: false, reasons: [], why_none: "early" }), "cell_1")).toBeNull();
    expect(gradeFor(early(firm.evidence, { grade: "firm", lean: "up", capped: false, reasons: [] }), "cell_1")).toBeNull();
    // the sentence of an early read gives no grade and no direction
    expect(cellSentence(r.cells[0], r, "USD")).toBe("So far, Vendor A: the estimate is 1,200 incremental orders (90% range: 400 to 2,000).");
    // a final read keeps the grade that the engine gave
    expect(gradeFor(result(), "cell_1")).toMatchObject({ label: "Firm" });
    expect(gradeFor(result({ summary: { cells: [{ ...firm, evidence: undefined }], head_to_head: null, notes: [] } }), "cell_1")).toBeNull();
  });

  it("says 'drove' only for a firm, positive result", () => {
    expect(cellSentence(cell(), result(), "USD")).toBe("Vendor A drove 1,200 incremental orders (90% range: 400 to 2,000).");
    const dir = cell({ verdict: "inconclusive", evidence: { grade: "directional", lean: "up", capped: false, reasons: [] } });
    expect(cellSentence(dir, result(), "USD")).toBe("Vendor A: the estimate is 1,200 incremental orders (90% range: 400 to 2,000). This is a direction, not proof.");
    const noise = cell({ verdict: "inconclusive", evidence: { grade: "none", lean: null, capped: false, reasons: [] } });
    expect(cellSentence(noise, result(), "USD")).toMatch(/the estimate is .*This is only noise: it has no direction\.$/);
    // a failed check is not noise: the range was not judged
    const unusable = cell({ verdict: "inconclusive", evidence: { grade: "none", lean: null, capped: false, reasons: [], why_none: "unusable" } });
    expect(cellSentence(unusable, result(), "USD")).toMatch(/A check failed, so this is no result: do not read a direction into it\.$/);
    expect(cellSentence(unusable, result(), "USD")).not.toMatch(/only noise/);
    expect(cellSentence(cell(), result({ interim: true }), "USD")).toMatch(/^So far, Vendor A: the estimate is/);
    // a result from before grades existed keeps its old sentence
    expect(cellSentence(cell({ evidence: undefined }), result(), "USD")).toMatch(/^Vendor A drove/);
  });

  it("names what the test changed, and reads a cut as a drop", () => {
    expect(cellSentence(cell(), result({ change: "heavy_up" }), "USD")).toMatch(/^The extra spend on Vendor A drove/);
    expect(cellSentence(cell(), result({ change: "other" }), "USD")).toMatch(/^The new approach in Vendor A drove/);
    const cut = cell({ verdict: "negative", evidence: { grade: "firm", lean: "down", capped: false, reasons: [] },
      kpis: { orders: kpi({ incremental: -300, cut: { saved: 30000, lost: 300, saved_per_lost: 100, intervals: { "0.9": { lost: [100, 500], saved_per_lost: [60, 300] } } } }) } });
    expect(cellSentence(cut, result({ change: "cut" }), "USD")).toBe(
      "Vendor A: the drop in orders with less spend is 300 (90% range: 100 to 500); spend saved per lost order $100 (range $60 to $300).");
  });

  it("shows the change in spend, not the spend, in a test that changes the spend", () => {
    expect(spendLine(cell(), "USD")).toBe("spend $48,000 of $50,000 planned");
    expect(spendLine(cell({ spend_change: { own: 90000, usual: 40000, delta: 50000 } }), "USD")).toBe("change in spend $50,000, planned $50,000; usual spend $40,000");
    expect(spendLine(cell({ spend_change: { own: null, usual: null, delta: null } }), "USD")).toBe("change in spend –, planned $50,000; usual spend –");
  });

  it("says plainly when the simple check does not agree", () => {
    expect(simpleCheckWords(true)).toBe("inside the range");
    expect(simpleCheckWords(false)).toMatch(/^OUTSIDE the range/);
    expect(simpleCheckWords(undefined)).toMatch(/^OUTSIDE the range/);
  });
});
