// Look back (METHODOLOGY §22): the inputs as the engine wants them, the same as the command line's `lookback`.
import type { Change } from "../lib/plan";
import type { Check } from "../read/types";

/** Market ids from text that a person pasted: commas, spaces on a line of their own, or one id on each line. A header
 * `geo_id` is skipped, and each id counts one time. */
export function parseIds(text: string): string[] {
  const ids = text.split(/[\n,;\t]+/).map((x) => x.trim().replace(/^"|"$/g, "")).filter((x) => x && x.toLowerCase() !== "geo_id");
  return [...new Set(ids)];
}

/** One group of markets that got the change: one campaign, or one vendor. Most look backs have one group. */
export type LookbackGroup = { label: string; ids: string[]; usualSpend: number | null };

export type LookbackForm = {
  name: string; unit: "cbsa" | "state" | "custom"; groups: LookbackGroup[]; testStart: string; testEnd: string; cooldown: number;
  kpi: "orders" | "revenue"; currency: string; change: Change; maxDropPct: number | null; excluded: string[];
};

/** The name of each group as the engine and the spend file use it. A group with no name gets a default one. */
export const groupLabels = (groups: LookbackGroup[]): string[] =>
  groups.map((g, i) => g.label.trim() || (groups.length > 1 ? `Group ${i + 1}` : "Test markets"));

/** The config of api.lookback_plan and api.lookback_read (skill/fosit/scripts/fosit_cli.py, cmd_lookback). The command
 * line takes one `--group Label:ID,ID` for each group; here each group is one entry of `cells`. */
export function lookbackConfig(f: LookbackForm, coreSha256: string, createdAt: string): Record<string, unknown> {
  const labels = groupLabels(f.groups);
  const lower = f.change === "cut" || f.change === "pause";
  const usual = f.change === "launch" ? [] : f.groups.flatMap((g, i) => (g.usualSpend && g.usualSpend > 0 ? [[labels[i], g.usualSpend] as const] : []));
  return {
    cells: f.groups.map((g, i) => ({ label: labels[i], geo_ids: g.ids })), test_start: f.testStart, test_end: f.testEnd, cooldown_days: f.cooldown,
    control: null, excluded: f.excluded, kpi: f.kpi, currency: f.currency, unit: f.unit, name: f.name.trim() || "Look back",
    change: f.change, usual_spend: Object.fromEntries(usual),
    max_drop: lower && f.maxDropPct ? f.maxDropPct / 100 : null, seed: 0, core_sha256: coreSha256, created_at: createdAt,
  };
}

export function lookbackProblems(f: LookbackForm, known: Set<string>): string[] {
  const p: string[] = [];
  const date = /^\d{4}-\d{2}-\d{2}$/;
  const many = f.groups.length > 1;
  const labels = groupLabels(f.groups);
  const all = f.groups.flatMap((g) => g.ids);
  if (!all.length) p.push("Name the markets that got the change.");
  else if (many) f.groups.forEach((g, i) => { if (!g.ids.length) p.push(`"${labels[i]}" has no markets. Add its markets, or remove the group.`); });
  if (many && new Set(labels.map((x) => x.toLowerCase())).size < labels.length) p.push("Give each group its own name.");
  const twice = [...new Set(all.filter((id, i) => all.indexOf(id) !== i))];
  if (twice.length) p.push(`A market can be in one group only: ${twice.slice(0, 8).join(", ")}.`);
  const ids = [...new Set(all)];
  const missing = ids.filter((id) => !known.has(id));
  if (known.size && missing.length) p.push(`${missing.length} of these markets are not in the sales file: ${missing.slice(0, 8).join(", ")}.`);
  if (known.size && ids.length && ids.length - missing.length >= known.size - f.excluded.length) p.push("Some markets must stay without the change. FOSIT builds the twin from them.");
  if (!date.test(f.testStart) || !date.test(f.testEnd)) p.push("Give the first day and the last day of the change.");
  else if (f.testEnd < f.testStart) p.push("The last day must be after the first day.");
  if ((f.change === "cut" || f.change === "pause") && f.maxDropPct != null && !(f.maxDropPct > 0 && f.maxDropPct < 100)) p.push("The largest acceptable drop must be between 0% and 100%.");
  return p;
}

export type OtherChanges = { answer: "unanswered" | "none" | "changed"; note: string };

/** The checks that a look back adds around the engine's own (cmd_lookback): no plan was locked, and why these markets. */
export function lookbackChecks(note: string, engine: Check[], other: OtherChanges): Check[] {
  const others: Check = other.answer === "none"
    ? { id: "shocks", title: "Other changes", status: "pass", detail: "Confirmed: nothing else changed differently across markets." }
    : other.answer === "changed"
      ? { id: "shocks", title: "Other changes", status: "warn", detail: `Reported: ${other.note || "(no description)"}` }
      : { id: "shocks", title: "Other changes", status: "warn", detail: "Not confirmed. Ask why these markets got the change and the others did not. If the reason is linked to sales (a store opening, a local promotion, a strong market), the result is not about the ads." };
  return [{ id: "no_plan", title: "No locked plan", status: "warn", detail: note }, ...engine, others];
}
