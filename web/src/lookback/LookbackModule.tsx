// Look back (METHODOLOGY §22): read a campaign that already ran in some markets, with no plan locked before it.
// The estimator and the ranges are the ones of a planned test. The result is a direction at most, and every part of
// this screen says so: no plan match, no "locked in the plan", and the note on top of the answer.
import { useMemo, useState } from "react";
import { InfoTip } from "../components/InfoTip";
import { IssueList, type Issue } from "../components/Issues";
import { coreManifest } from "../lib/core";
import { todayUtc } from "../lib/dates";
import { downloadText, slug } from "../lib/download";
import { num, pct } from "../lib/format";
import { CHANGE_NAMES, isLowerSpend, type Change, type LockedPlan } from "../lib/plan";
import { useLevel } from "../lib/level";
import { CHANGE_CHOICES } from "../lib/words";
import { ReadResults } from "../read/ReadResults";
import type { ReadResult } from "../read/types";
import { callPython } from "../worker/client";
import type { Progress } from "../worker/protocol";
import { groupLabels, lookbackChecks, lookbackConfig, lookbackProblems, parseIds, type LookbackForm, type LookbackGroup, type OtherChanges } from "./logic";

type Geo = { geo_id: string; name: string; share: number };
type Sales = { fileName: string; text: string; ok: boolean; issues: Issue[]; summary: { days: number; first_date: string; last_date: string; geos: number; kpis: string[] } | null; geos: Geo[] };

const UNITS = [["cbsa", "US metro areas"], ["state", "US states"], ["custom", "My own market ids"]] as const;

export function LookbackModule({ onPlan }: { onPlan: () => void }) {
  const { level } = useLevel();
  const [f, setForm] = useState<LookbackForm>({ name: "", unit: "state", groups: [{ label: "Test markets", ids: [], usualSpend: null }], testStart: "", testEnd: "", cooldown: 7,
    kpi: "orders", currency: "USD", change: "launch", maxDropPct: null, excluded: [] });
  const [active, setActive] = useState(0);                         // the group that the list and the paste box fill
  const [sales, setSales] = useState<Sales | null>(null);
  const [paste, setPaste] = useState("");
  const [query, setQuery] = useState("");
  const [spend, setSpend] = useState<{ name: string; text: string } | null>(null);
  const [spendIssues, setSpendIssues] = useState<Issue[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ReadResult | null>(null);
  const [other, setOther] = useState<OtherChanges>({ answer: "unanswered", note: "" });
  const set = (p: Partial<LookbackForm>) => { setForm((prev) => ({ ...prev, ...p })); setResult(null); };

  const loadSales = async (text: string, fileName: string, unit: LookbackForm["unit"]) => {
    setBusy("Checking your sales file…");
    setError(null); setResult(null);
    try {
      const out = await callPython<{ ok: boolean; issues: Issue[]; summary: Sales["summary"]; geos: Geo[] }>("load_history", { csv_text: text, geo_unit: unit });
      setSales({ fileName, text, ok: out.ok, issues: out.issues, summary: out.summary, geos: out.geos });
      if (out.ok && !out.summary?.kpis.includes("revenue")) setForm((prev) => ({ ...prev, kpi: "orders" }));
    } catch (e) { setError(`FOSIT could not read the file: ${e instanceof Error ? e.message : String(e)}`); }
    finally { setBusy(null); }
  };
  const changeUnit = (unit: LookbackForm["unit"]) => { set({ unit }); if (sales) void loadSales(sales.text, sales.fileName, unit); };

  const geos = sales?.ok ? sales.geos : [];
  const known = useMemo(() => new Set(geos.map((g) => g.geo_id)), [geos]);
  const names = useMemo(() => Object.fromEntries(geos.map((g) => [g.geo_id, g.name])), [geos]);
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (q ? geos.filter((g) => g.name.toLowerCase().includes(q) || g.geo_id.toLowerCase().includes(q)) : geos).slice(0, 200);
  }, [geos, query]);
  // One group of markets is the usual case. With two or more (two campaigns, two vendors), a market is in one group only.
  const many = f.groups.length > 1;
  const labels = groupLabels(f.groups);
  const at = Math.min(active, f.groups.length - 1);
  const group = f.groups[at];
  const setGroup = (i: number, p: Partial<LookbackGroup>) => set({ groups: f.groups.map((g, k) => (k === i ? { ...g, ...p } : g)) });
  const chosen = new Set(group.ids);
  const taken = new Map(f.groups.flatMap((g, i) => (i === at ? [] : g.ids.map((id) => [id, labels[i]] as const))));
  const allIds = new Set(f.groups.flatMap((g) => g.ids));
  const toggle = (id: string, on: boolean) => setGroup(at, { ids: on ? [...group.ids, id] : group.ids.filter((x) => x !== id) });
  const pastedTaken = parseIds(paste).filter((id) => taken.has(id));
  const addPasted = () => { setGroup(at, { ids: [...new Set([...group.ids, ...parseIds(paste).filter((id) => !taken.has(id))])] }); setPaste(""); };
  const addGroup = () => { set({ groups: [...f.groups, { label: `Group ${f.groups.length + 1}`, ids: [], usualSpend: null }] }); setActive(f.groups.length); };
  const removeGroup = (i: number) => { set({ groups: f.groups.filter((_, k) => k !== i) }); setActive(Math.max(0, i - 1)); };
  const problems = sales?.ok ? lookbackProblems(f, known) : ["Load your sales file."];
  const testShare = geos.filter((g) => allIds.has(g.geo_id)).reduce((a, g) => a + g.share, 0);
  const lower = isLowerSpend(f.change);

  const run = async () => {
    setBusy("Reading these markets…");
    setError(null); setResult(null); setSpendIssues(null); setOther({ answer: "unanswered", note: "" });
    try {
      const core = await coreManifest();
      const cfg = lookbackConfig(f, core.sha256, new Date().toISOString().replace(/\.\d{3}Z$/, "Z"));
      // the engine holds the sales file that was checked last: load it again, so the read uses this file and this unit
      await callPython("load_history", { csv_text: sales!.text, geo_unit: f.unit });
      const c = await callPython<LockedPlan["commitment"]>("lookback_plan", { config: cfg });
      if (spend) {
        const info = await callPython<{ ok: boolean; issues: Issue[] }>("load_spend", { csv_text: spend.text, commitment: c });
        setSpendIssues(info.issues);
        if (!info.ok) { setError("The spend file has errors. Fix them, or remove the file."); return; }
      } else await callPython("clear_spend", {});
      const out = await callPython<ReadResult>("lookback_read", { config: cfg, today: todayUtc() }, setProgress);
      if (!out.ok) setError(`FOSIT cannot read these markets with this data: ${(out.errors ?? []).join(" ")}`);
      else setResult(out);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(null); setProgress(null); }
  };

  const note = result?.lookback_note ?? "";
  const checks = useMemo(() => (result ? lookbackChecks(note, result.checks, other) : []), [result, note, other]);
  // No plan was locked, so there is no fingerprint to match: the plan object only carries the settings that FOSIT used.
  const plan = useMemo(() => (result?.commitment
    ? ({ fosit_plan_version: "1.0", commitment: result.commitment, hash: { algorithm: "none", value: "" }, appendix: {} } as unknown as LockedPlan) : null), [result]);
  // On screen the note stands on top, one time. A reported change is a warning in the checks; it is not a ceiling (§19.1).
  const shownResult = useMemo(() => (result?.summary
    ? { ...result, summary: { ...result.summary, notes: result.summary.notes.filter((n) => n !== note) } } : result), [result, note]);
  const title = f.name.trim() || "Look back";

  return (
    <div>
      <h1 style={{ fontSize: "1.8rem" }}>Look back<InfoTip term="lookback" /></h1>
      <p className="muted">The campaign already ran in some markets, and no plan was locked before it. FOSIT can read what happened. Everything stays in this browser.</p>
      <div className="callout warn" data-testid="lookback-warning">
        <strong>A look back gives a direction at most. It is never proof.</strong> Nobody chose these markets at random, and the dates were not fixed before the campaign.
        For proof, <button type="button" className="link-btn" onClick={onPlan}>plan a test</button> and lock it before the next flight.
      </div>

      <section className="card">
        <h2>1 · Your sales</h2>
        <div className="grid-2">
          <div className="field"><label htmlFor="lb-unit">Type of market<InfoTip term="geoUnit" /></label>
            <select id="lb-unit" value={f.unit} onChange={(e) => changeUnit(e.target.value as LookbackForm["unit"])}>{UNITS.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></div>
          <div>
            <p className="small muted" style={{ marginTop: 0 }}>Sales by market and day: date, geo_id, orders (and revenue). Include at least 8 weeks before the change, and the days of the change.</p>
            <label className="btn btn-primary">Choose sales file
              <input type="file" accept=".csv,text/csv" className="sr-only" data-testid="lookback-sales" disabled={!!busy}
                onChange={async (e) => { const x = e.target.files?.[0]; if (x) await loadSales(new TextDecoder().decode(await x.arrayBuffer()), x.name, f.unit); e.target.value = ""; }} />
            </label>
          </div>
        </div>
        {sales && <div style={{ marginTop: 10 }}><p className="small">{sales.fileName}</p><IssueList issues={sales.issues}
          ok={sales.ok && sales.summary ? [`${num(sales.summary.days)} days, ${sales.summary.first_date} to ${sales.summary.last_date}, ${num(sales.summary.geos)} markets`] : []} /></div>}
      </section>

      {sales?.ok && (
        <>
          <section className="card" aria-labelledby="lb-markets">
            <h2 id="lb-markets">2 · The markets that got the change</h2>
            <div className="row" role="group" aria-label="Groups of markets" style={{ marginBottom: 10 }}>
              {many && f.groups.map((g, i) => (
                <button key={i} type="button" className={i === at ? "btn-primary" : ""} aria-pressed={i === at} data-testid={`lookback-group-${i + 1}`} onClick={() => setActive(i)}>{labels[i]} ({g.ids.length})</button>
              ))}
              <button type="button" className="btn-ghost" data-testid="lookback-add-group" disabled={f.groups.length >= 6} onClick={addGroup}>+ Add another group of markets</button>
            </div>
            {many ? (
              <div className="row" style={{ alignItems: "flex-end", marginBottom: 10 }}>
                <div className="field" style={{ flex: 1, margin: 0 }}><label htmlFor="lb-group-name">Name of this group <span className="hint">(a campaign or a vendor)</span></label>
                  <input id="lb-group-name" type="text" value={group.label} onChange={(e) => setGroup(at, { label: e.target.value })} /></div>
                <button type="button" className="btn-ghost" onClick={() => removeGroup(at)}>Remove this group</button>
              </div>
            ) : level !== "brief" && <p className="small muted" style={{ marginTop: 0 }}>Did two campaigns or two vendors run in different markets? Add a group for each one, and FOSIT reads each group by itself.</p>}
            <div className="field">
              <label htmlFor="lb-paste">Paste the market ids <span className="hint">(separated by commas, or one on each line)</span></label>
              <textarea id="lb-paste" rows={2} value={paste} onChange={(e) => setPaste(e.target.value)} placeholder={f.unit === "state" ? "e.g. CA, TX, FL" : "e.g. 35620, 31080"} />
              <div className="row" style={{ marginTop: 6 }}>
                <button type="button" disabled={!parseIds(paste).length} onClick={addPasted}>Add these markets</button>
                {group.ids.length > 0 && <button type="button" className="btn-ghost" onClick={() => setGroup(at, { ids: [] })}>Clear all</button>}
              </div>
              {pastedTaken.length > 0 && <span className="hint">{pastedTaken.length} of these markets are in another group already, and stay there: {pastedTaken.slice(0, 8).join(", ")}.</span>}
            </div>
            <div className="field">
              <label htmlFor="lb-search">Or choose them from your file</label>
              <input id="lb-search" type="search" placeholder={`Search ${geos.length} markets by name or code`} value={query} onChange={(e) => setQuery(e.target.value)} />
            </div>
            <div className="geo-list" role="group" aria-label={many ? `Markets of ${labels[at]}` : "Markets that got the change"}>
              {shown.map((g) => (
                <div key={g.geo_id} className="geo-item">
                  <input type="checkbox" id={`lb-${g.geo_id}`} checked={chosen.has(g.geo_id)} disabled={taken.has(g.geo_id)} onChange={(e) => toggle(g.geo_id, e.target.checked)} />
                  <label htmlFor={`lb-${g.geo_id}`} style={{ fontWeight: 400, margin: 0, flex: 1 }}>{g.name} <span className="muted small">{g.geo_id !== g.name ? g.geo_id : ""} · {pct(g.share, 2)} of sales{taken.has(g.geo_id) ? ` · in ${taken.get(g.geo_id)}` : ""}</span></label>
                </div>
              ))}
            </div>
            <p className="small muted" data-testid="lookback-count">{allIds.size
              ? `${many ? `${labels[at]}: ${group.ids.length} markets. In all groups, ` : ""}${allIds.size} markets got the change (${pct(testShare)} of sales). The other ${Math.max(0, geos.length - allIds.size)} markets are the comparison.`
              : "No market chosen yet."}
              {geos.length > 200 && !query ? " The list shows the 200 largest markets. Search to find others." : ""}</p>
            {group.ids.some((id) => !known.has(id)) && <div className="chips">{group.ids.filter((id) => !known.has(id)).map((id) => (
              <button key={id} type="button" className="chip" onClick={() => toggle(id, false)} aria-label={`Remove ${id}, which is not in the sales file`}>{id} ✕</button>))}</div>}
          </section>

          <section className="card">
            <h2>3 · What changed, and when</h2>
            <div className="field"><label htmlFor="lb-change">What changed in these markets?</label>
              <select id="lb-change" value={f.change} onChange={(e) => set({ change: e.target.value as Change })}>
                {CHANGE_CHOICES.map((c) => <option key={c.id} value={c.id}>{c.title}: {CHANGE_NAMES[c.id].replace("test markets", "these markets")}</option>)}
              </select></div>
            <div className="grid-3">
              <div className="field"><label htmlFor="lb-start">First day of the change</label><input id="lb-start" type="date" value={f.testStart} onChange={(e) => set({ testStart: e.target.value })} /></div>
              <div className="field"><label htmlFor="lb-end">Last day of the change</label><input id="lb-end" type="date" value={f.testEnd} onChange={(e) => set({ testEnd: e.target.value })} /></div>
              {level !== "brief" && <div className="field"><label htmlFor="lb-cool">Days after it that still count<InfoTip term="cooldown" /></label>
                <input id="lb-cool" type="number" min={0} max={60} value={f.cooldown} onChange={(e) => set({ cooldown: Math.max(0, Math.round(Number(e.target.value))) })} /></div>}
            </div>
            <div className="grid-2">
              <div className="field"><label htmlFor="lb-name">Name of this look back <span className="hint">(optional)</span></label><input id="lb-name" type="text" value={f.name} onChange={(e) => set({ name: e.target.value })} /></div>
              {!many && <div className="field"><label htmlFor="lb-label">Name of the campaign or the group</label><input id="lb-label" type="text" value={f.groups[0].label} onChange={(e) => setGroup(0, { label: e.target.value })} /></div>}
            </div>
            <div className="grid-2">
              <div className="field"><label htmlFor="lb-kpi">What do you count?</label>
                <select id="lb-kpi" value={f.kpi} onChange={(e) => set({ kpi: e.target.value as LookbackForm["kpi"] })}>
                  <option value="orders">Orders (or sign-ups, leads)</option>
                  {sales.summary?.kpis.includes("revenue") && <option value="revenue">Revenue</option>}
                </select></div>
              <div className="field"><label htmlFor="lb-cur">Currency</label>
                <select id="lb-cur" value={f.currency} onChange={(e) => set({ currency: e.target.value })}>{["USD", "CAD", "EUR", "GBP", "AUD"].map((x) => <option key={x}>{x}</option>)}</select></div>
            </div>
            {f.change !== "launch" && (
              <div className="grid-2">
                {f.groups.map((g, i) => (
                  <div className="field" key={i}><label htmlFor={`lb-usual-${i}`}>Usual spend of {many ? `the markets of ${labels[i]}` : "these markets"} in these dates, with no change ({f.currency}) <span className="hint">(optional)</span>{i === 0 && <InfoTip term="usualSpend" />}</label>
                    <input id={`lb-usual-${i}`} type="number" min={0} value={g.usualSpend ?? ""} onChange={(e) => setGroup(i, { usualSpend: e.target.value ? Number(e.target.value) : null })} /></div>
                ))}
                {lower && <div className="field"><label htmlFor="lb-drop">Largest drop in sales that the business accepts (%) <span className="hint">(optional)</span></label>
                  <input id="lb-drop" type="number" min={0.1} max={99} step={0.5} value={f.maxDropPct ?? ""} onChange={(e) => set({ maxDropPct: e.target.value ? Number(e.target.value) : null })} /></div>}
              </div>
            )}
            <h3>Spend <span className="hint">(optional)</span></h3>
            <p className="small muted">date, cell, geo_id, impressions, spend. {many ? "Use the name of each group as the cell." : "Use the name of the campaign or the group above as the cell."} Without it, FOSIT shows no cost figures.</p>
            <div className="row">
              <label className="btn">Choose spend file
                <input type="file" accept=".csv,text/csv" className="sr-only" data-testid="lookback-spend" disabled={!!busy}
                  onChange={async (e) => { const x = e.target.files?.[0]; if (x) { setSpend({ name: x.name, text: new TextDecoder().decode(await x.arrayBuffer()) }); setSpendIssues(null); setResult(null); } e.target.value = ""; }} />
              </label>
              {spend && <><span className="small">{spend.name}</span><button type="button" className="link-btn small" onClick={() => { setSpend(null); setSpendIssues(null); setResult(null); }}>Remove</button></>}
            </div>
            {spendIssues && spendIssues.length > 0 && <IssueList issues={spendIssues} />}
            <div className="row" style={{ marginTop: 16 }}>
              <button className="btn-primary" disabled={problems.length > 0 || !!busy} onClick={run}>Read these markets</button>
              {busy && <span className="muted small" aria-live="polite">⏳ {busy}{progress ? ` (${progress.done}/${progress.total})` : ""}</span>}
            </div>
            {problems.length > 0 && <ul className="small muted" aria-live="polite">{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
            {error && <div className="callout err" role="alert">{error}</div>}
          </section>
        </>
      )}

      {result && shownResult && plan && (
        <>
          <div className="callout warn" data-testid="lookback-note"><strong>A look back, not a test.</strong> {note}</div>
          <section className="card" aria-labelledby="lb-checks">
            <h2 id="lb-checks">4 · Honesty checks</h2>
            <div className="check-tiles">
              {checks.filter((ch) => level !== "brief" || ch.status !== "pass").map((ch) => (
                <div key={ch.id} className={`check-tile ${ch.status}`}>
                  <strong>{ch.status === "pass" ? "✓" : ch.status === "warn" ? "!" : "✕"} {ch.title}</strong>
                  <span className="small">{ch.detail}</span>
                </div>
              ))}
            </div>
            <fieldset style={{ border: 0, padding: 0, marginTop: 16 }}>
              <legend style={{ fontWeight: 600 }}>In these dates, did anything else change differently in these markets? (a store opening, a promotion, prices, another channel)<InfoTip term="shocks" /></legend>
              <label className="check"><input type="radio" name="lb-other" checked={other.answer === "none"} onChange={() => setOther({ answer: "none", note: "" })} /><span>No, nothing else changed differently</span></label>
              <label className="check"><input type="radio" name="lb-other" checked={other.answer === "changed"} onChange={() => setOther({ ...other, answer: "changed" })} /><span>Yes, something changed</span></label>
              {other.answer === "changed" && <input type="text" aria-label="What changed" placeholder="What changed, where and when? (goes into the report)" value={other.note} onChange={(e) => setOther({ ...other, note: e.target.value })} />}
            </fieldset>
          </section>
          <ReadResults r={shownResult} plan={plan} names={names} lookback />
          <section className="card">
            <h2>Export</h2>
            <p className="small muted">The report is one HTML file. It works offline and sends no data. It says on every page that this is a look back.</p>
            <div className="row">
              <button className="btn-primary" data-testid="lookback-report" onClick={async () => downloadText(await callPython<string>("results_html", { plan, result, names, checks, level, plan_ok: true }), `${slug(title)}-report.html`, "text/html")}>Download interactive report (HTML)</button>
              <button onClick={() => downloadText(result.csv, `${slug(title)}-results.csv`, "text/csv")}>Results (CSV)</button>
              <button onClick={() => downloadText(JSON.stringify({ ...result, all_checks: checks }, null, 1), `${slug(title)}-results.json`)}>Results (JSON)</button>
            </div>
            <p className="small" style={{ marginBottom: 0 }}>Next: <button type="button" className="link-btn" onClick={onPlan}>plan a test</button> with these markets in mind, and lock it before the next flight. A locked plan can give proof.</p>
          </section>
        </>
      )}
    </div>
  );
}
