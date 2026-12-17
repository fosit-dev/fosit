// Plain-English rendering of results. Shared by the screen and the PDF report so they always agree.
import { money, num, pct } from "../lib/format";
import type { Answer, CellResult, Evidence, EvidenceNote, H2HMetric, HeadToHead, Interval, KpiResult, ReadResult, Verdict } from "./types";

export const VERDICT: Record<Verdict, { icon: string; label: string; tone: "ok" | "neutral" | "warn" }> = {
  positive: { icon: "✓", label: "Positive lift", tone: "ok" },
  no_detectable_lift: { icon: "–", label: "No detectable lift", tone: "neutral" },
  inconclusive: { icon: "?", label: "Inconclusive", tone: "neutral" },
  negative: { icon: "!", label: "Negative lift: investigate", tone: "warn" },
};

type Tone = "ok" | "neutral" | "warn";
const PILL_TONE = { good: "ok", bad: "warn", neutral: "neutral" } as const;

/** The badge of an answer: the engine's own words when it sends them (METHODOLOGY §19, §21), else the verdict's name. */
export function answerBadge(a: Pick<Answer, "verdict" | "pill">): { icon: string; label: string; tone: Tone } {
  if (a.pill?.label) return { icon: a.pill.tone === "good" ? "✓" : a.pill.tone === "bad" ? "!" : "–", label: a.pill.label, tone: PILL_TONE[a.pill.tone] ?? "neutral" };
  return VERDICT[a.verdict];
}

/** §19: the short name of a grade, as core/fosit/evidence.py::label gives it. A result with no direction is "only
 * noise" only when its 80% range was judged: an early read and a result with a failed check have their own names. */
export function gradeLabel(ev: Pick<Evidence, "grade" | "why_none">): string {
  if (ev.grade === "firm") return "Firm";
  if (ev.grade === "directional") return "Direction only";
  return ev.why_none === "early" ? "Too early to tell" : ev.why_none === "unusable" ? "No result" : "Only noise";
}

/** The answer that the engine wrote for a cell; its badge and grade also head the cell's own card. */
export const answerFor = (r: ReadResult, cellId: string): Answer | undefined => r.summary?.cells.find((a) => a.id === cellId);

/** The grade to show for a cell, in the engine's words. An early read has no verdict and no direction (§8, §19): the
 * engine marks it (why_none "early") and names it "Too early to tell". An early read never shows "Only noise": when
 * the result does not carry the mark (a result from an older engine), it shows no grade at all. */
export function gradeFor(r: ReadResult, cellId: string): EvidenceNote | null {
  const ev = answerFor(r, cellId)?.evidence ?? null;
  if (!ev || !r.interim) return ev;
  const why = ev.why_none ?? r.cells.find((x) => x.id === cellId)?.evidence?.why_none;
  return why === "early" && ev.label !== "Only noise" ? ev : null;
}

/** Chart wording. In a national holdout the real line is the held-out markets and the twin shows them *with* the ads (§13.4). */
export const impactLabels = (holdout: boolean, crossover = false) => crossover
  ? { real: "Sales, both halves", twin: "Without the ads (estimated)", aria: "daily", twinAria: "the estimate without the ads" }
  : holdout
  ? { real: "Held-out markets (no ads)", twin: "Twin: what they'd have sold with the ads", aria: "the held-out markets' daily", twinAria: "their twin's estimate with ads" }
  : { real: "What happened", twin: "Twin: what would have happened without ads", aria: "daily", twinAria: "the twin's estimate without ads" };

export const levelKey = (r: ReadResult) => String(r.decision_level);
export const levelPct = (r: ReadResult) => pct(r.decision_level, 0);

const fmtUnit = (kpi: string, x: number | null | undefined, currency: string) =>
  kpi === "revenue" ? money(x, currency) : num(x);

export function rangeText(iv: Interval | undefined, f: (x: number | null) => string): string {
  if (!iv) return "–";
  const [lo, hi] = iv;
  if (lo == null && hi == null) return "not defined";
  if (hi == null) return `at least ${f(lo)}, no upper limit`;
  if (lo == null) return `up to ${f(hi)}`;
  return `${f(lo)} to ${f(hi)}`;
}

/** iCPA wording that stays honest when the incremental range includes zero (§6). */
export function icpaText(m: KpiResult, key: string, currency: string): { value: string; range: string } {
  const iv = m.intervals[key];
  const incLo = iv?.incremental[0];
  const range = iv?.icpa ? rangeText(iv.icpa, (x) => money(x, currency)) : "–";
  if (m.icpa == null || incLo == null || incLo <= 0) {
    const lo = iv?.icpa?.[0];
    return { value: lo != null ? `at least ${money(lo, currency)}` : "not defined", range: lo != null ? "no upper limit: we can't rule out zero extra orders" : "no extra orders detected" };
  }
  return { value: money(m.icpa, currency), range };
}

/** One sentence of numbers for a cell. "drove" claims proof, so only a firm, positive result gets it (§19). A result
 * that is a direction or noise says so in the same sentence. A test that lowered the spend reads as a drop (§21.3). */
export function cellSentence(cell: CellResult, r: ReadResult, currency: string): string {
  const k = levelKey(r);
  const lp = levelPct(r);
  const m = cell.kpis[r.primary_kpi];
  const unit = r.primary_kpi === "orders" ? "incremental orders" : "incremental revenue";
  const inc = fmtUnit(r.primary_kpi, m.incremental, currency);
  const range = rangeText(m.intervals[k].incremental, (x) => fmtUnit(r.primary_kpi, x, currency));
  const where = r.design === "national_holdout" ? ` in its ${num(cell.n_geos)} markets`
    : r.design === "crossover" ? " while each half had the ads" : "";
  const sofar = r.interim ? "So far, " : "";
  const ev = r.interim ? undefined : cell.evidence;
  const tail = !ev || ev.grade === "firm" ? "" : ev.grade === "directional" ? " This is a direction, not proof."
    : ev.why_none === "early" ? "" : ev.why_none === "unusable" ? " A check failed, so this is no result: do not read a direction into it."
    : " This is only noise: it has no direction.";
  if ((r.change === "cut" || r.change === "pause") && m.cut) {
    const f = (x: number | null) => fmtUnit(r.primary_kpi, x, currency);
    let s = `${sofar}${cell.label}: the drop in ${r.primary_kpi} with less spend is ${f(m.cut.lost)} (${lp} range: ${rangeText(m.cut.intervals[k]?.lost, f)})`;
    if (m.cut.saved_per_lost) s += `; spend saved per lost order ${money(m.cut.saved_per_lost, currency)} (range ${rangeText(m.cut.intervals[k]?.saved_per_lost, (x) => money(x, currency))})`;
    return `${s}.${tail}`;
  }
  const who = r.change === "heavy_up" ? `The extra spend on ${cell.label}` : r.change === "other" ? `The new approach in ${cell.label}` : cell.label;
  const proof = cell.verdict === "positive" && (!cell.evidence || cell.evidence.grade === "firm") && !r.interim;
  let s = proof ? `${who} drove ${inc} ${unit}${where} (${lp} range: ${range})` : `${sofar}${who}: the estimate is ${inc} ${unit}${where} (${lp} range: ${range})`;
  if (r.primary_kpi === "orders" && m.spend) {
    const t = icpaText(m, k, currency);
    s += t.value.startsWith("at least") || t.value === "not defined" ? `; iCPA ${t.value} (${t.range})` : ` at an iCPA of ${t.value} (range ${t.range})`;
  }
  if (r.primary_kpi === "revenue" && m.spend && m.iroas != null) {
    s += ` for an iROAS of ${m.iroas.toFixed(2)} (range ${rangeText(m.intervals[k].iroas, (x) => (x == null ? "–" : x.toFixed(2)))})`;
  }
  return `${s}.${tail}`;
}

/** §21.2: the money line of a cell. A test that changes the spend shows the change, not the spend. */
export function spendLine(cell: CellResult, currency: string): string {
  const sc = cell.spend_change;
  return sc
    ? `change in spend ${money(sc.delta, currency)}, planned ${money(cell.budget, currency)}; usual spend ${money(sc.usual, currency)}`
    : `spend ${money(cell.spend, currency)} of ${money(cell.budget, currency)} planned`;
}

/** §21.4: what the simple check says about a result, in the words of the command line's report. */
export const simpleCheckWords = (inside: boolean | undefined) => (inside ? "inside the range" : "OUTSIDE the range: ask an analyst to look");

export const H2H_LABEL: Record<string, string> = {
  delta_icpa: "Difference in iCPA",
  ratio_icpa: "iCPA ratio",
  delta_iroas: "Difference in iROAS",
  delta_incremental_per_1000: "Difference in incremental orders per 1,000 spent",
  delta_incremental: "Difference in incremental total",
};

export const h2hLabel = (name: string, kpi: string) =>
  name === "delta_incremental_per_1000" && kpi === "revenue" ? "Difference in incremental revenue per 1,000 spent" : H2H_LABEL[name] ?? name;

export function h2hValue(name: string, x: number | null, currency: string, kpi: string): string {
  if (x == null) return "–";
  if (name === "delta_icpa") return money(x, currency, 2);
  if (name === "ratio_icpa" || name === "delta_iroas") return x.toFixed(2);
  if (name === "delta_incremental_per_1000") return kpi === "revenue" ? money(x, currency) : num(x, 1);
  return kpi === "revenue" ? money(x, currency) : num(x);
}

export function h2hSentence(h: HeadToHead, name: string, m: H2HMetric, r: ReadResult, currency: string): string {
  const k = levelKey(r);
  const iv = m.intervals[k];
  const what = `${h2hLabel(name, h.kpi)} (${h.a_label} minus ${h.b_label})`;
  if (!iv) return `${what}: ${m.note}`;
  const range = rangeText(iv, (x) => h2hValue(name, x, currency, h.kpi));
  // An early read never calls a comparison (METHODOLOGY §8): the engine sends null, and an older results file sends a call
  const verdict = r.interim ? "Too early to compare: this is an early read"
    : m.distinguishable == null ? "Not defined" : m.distinguishable ? "Distinguishable from zero" : "Not distinguishable on this evidence";
  return `${what}: ${h2hValue(name, m.estimate, currency, h.kpi)} (${levelPct(r)} range: ${range}). ${verdict}.`;
}

/** The primary head-to-head metric for this plan, falling back to orders-per-1,000 when iCPA isn't defined. */
export function primaryH2H(h: HeadToHead, r: ReadResult): [string, H2HMetric] | null {
  const want = r.primary_metric in h.metrics ? r.primary_metric : "delta_incremental_per_1000";
  const m = h.metrics[want];
  if (m && m.intervals[levelKey(r)]) return [want, m];
  const fb = h.metrics.delta_incremental_per_1000;
  return fb ? ["delta_incremental_per_1000", fb] : null;
}
