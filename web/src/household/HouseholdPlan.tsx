// Size a household test and lock its plan (the command line's household-size and household-plan).
import { useEffect, useMemo, useRef, useState } from "react";
import { InfoTip } from "../components/InfoTip";
import { APP_VERSION } from "../config";
import { coreManifest } from "../lib/core";
import { nextMonday, pretty, todayUtc } from "../lib/dates";
import { downloadText, slug } from "../lib/download";
import { num, pct } from "../lib/format";
import { groupHash, shortCode } from "../lib/hash";
import { useLevel } from "../lib/level";
import { callPython } from "../worker/client";
import { initialForm, lockHouseholdPlan, mdBlocks, planConfig, planDates, planProblems, sizeConfig, type PlanForm } from "./logic";
import type { HouseholdCommitment, HouseholdDesign, HouseholdPlan, SizeResult } from "./types";

const DESIGNS: { id: HouseholdDesign; title: string; text: string; good: string }[] = [
  { id: "household_holdout", title: "Household holdout", text: "A random part of the households gets no ads. FOSIT compares all households in the two groups.",
    good: "Good when the ads reach most of the households." },
  { id: "ghost_bidding", title: "Ghost bidding", text: "The vendor also records each control household that it had an opportunity to show an ad to. FOSIT compares only those households.",
    good: "Good when the ads reach a small part of the households. The vendor must log the ghost ads." },
];

/** The sizing table, with the same columns as the command line (_sizing_md). The person chooses the control share in it. */
export function SizingTable({ z, chosenPct, onChoose }: { z: SizeResult; chosenPct?: number; onChoose?: (pct: number) => void }) {
  const reach = z.chosen.reach;
  const c = z.chosen;
  return (
    <>
      <p className="small">{num(c.households)} households; {pct(z.baseline_rate, 2)} of them buy during the test with no ads{reach ? `; the ads reach ${pct(reach, 0)} of households` : ""}.</p>
      <div className="table-wrap">
        <table data-testid="sizing-table">
          <thead><tr>
            <th>Control share</th><th>Buyers expected in control</th><th>Holdout: lift for a firm result</th><th>Holdout: lift for a direction</th>
            {reach ? <><th>Ghost bidding: lift for a firm result</th><th>Ghost bidding: lift for a direction</th></> : null}
          </tr></thead>
          <tbody>
            {z.table.map((t) => {
              const p = Math.round(t.control_share * 100);
              return (
                <tr key={p} className={chosenPct === p ? "row-chosen" : ""}>
                  <td>{onChoose
                    ? <label className="check" style={{ margin: 0 }}><input type="radio" name="control-share" checked={chosenPct === p} onChange={() => onChoose(p)} /><span>{pct(t.control_share, 0)}</span></label>
                    : pct(t.control_share, 0)}</td>
                  <td>{num(t.expected_buyers.control)}{t.too_few_buyers ? " ⚠ too few buyers" : ""}</td>
                  <td>{pct(t.all.mde)}</td><td>{pct(t.all.mde_directional)}</td>
                  {reach ? <><td>{pct(t.reached?.mde)}</td><td>{pct(t.reached?.mde_directional)}</td></> : null}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="small muted">Lift for a firm result: the smallest lift that the test finds 80% of the time on its 90% range. Lift for a direction: the same on the 80% range. A smaller true lift will probably show as "only noise".</p>
      {reach && c.reached && (
        <p className="small muted">Holdout lifts are for all households. Ghost bidding lifts are for the households that the ads reach. With a {pct(c.control_share, 0)} control group,
          a holdout needs a lift of {pct(c.all.holdout_needs_on_reached)} among reached households, and ghost bidding needs {pct(c.reached.mde)}.</p>
      )}
    </>
  );
}

function PlanPage({ md }: { md: string }) {
  return (
    <div className="md">
      {mdBlocks(md).map((b, i) => b.kind === "ul" ? <ul key={i}>{b.items.map((x) => <li key={x}>{x}</li>)}</ul>
        : b.kind === "h1" ? null : b.kind === "h2" ? <h3 key={i}>{b.text}</h3> : <p key={i} style={{ overflowWrap: "anywhere" }}>{b.text}</p>)}
    </div>
  );
}

export function HouseholdPlanTab({ design, locked, onLocked, onRead }: {
  design: HouseholdDesign; locked: HouseholdPlan | null; onLocked: (p: HouseholdPlan | null) => void; onRead: () => void;
}) {
  const { level } = useLevel();
  const [f, setForm] = useState<PlanForm>(() => initialForm(design, nextMonday(todayUtc(), 7)));
  const [sizing, setSizing] = useState<SizeResult | null>(null);
  const [sizeError, setSizeError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [page, setPage] = useState<string | null>(null);        // the plan in plain words, from the engine
  const [copied, setCopied] = useState(false);
  const set = (p: Partial<PlanForm>) => setForm((prev) => ({ ...prev, ...p }));
  const ghost = f.design === "ghost_bidding";
  const cfg = useMemo(() => sizeConfig(f), [f]);
  const key = JSON.stringify(cfg);
  const run = useRef(0);

  // Size the test again a moment after the last change. The engine does the arithmetic (METHODOLOGY §20.4).
  useEffect(() => {
    const mine = ++run.current;
    if (!cfg) { setSizing(null); setSizeError(null); return; }
    const t = setTimeout(() => {
      callPython<SizeResult>("household_size", { config: cfg })
        .then((z) => { if (mine === run.current) { setSizing(z); setSizeError(null); } })
        .catch((e) => { if (mine === run.current) { setSizing(null); setSizeError(e instanceof Error ? e.message : String(e)); } });
    }, 350);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const problems = planProblems(f, sizing);
  const dates = planDates(f);
  const chosen = sizing?.chosen;

  const lock = async () => {
    setBusy(true);
    setError(null);
    try {
      const core = await coreManifest();
      const fresh = cfg ? await callPython<SizeResult>("household_size", { config: cfg }) : null;
      const commitment = await callPython<HouseholdCommitment>("household_commitment", {
        config: planConfig(f, fresh), tool: { name: "FOSIT", version: APP_VERSION, core_sha256: core.sha256 },
        created_at: new Date().toISOString().replace(/\.\d{3}Z$/, "Z"),
      });
      const plan = await lockHouseholdPlan(commitment, fresh, `FOSIT web app ${APP_VERSION}`);
      setPage(await callPython<string>("household_plan_markdown", { commitment, fingerprint: plan.hash.value }));
      onLocked(plan);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  if (locked) {
    const c = locked.commitment;
    const h = locked.hash.value;
    const base = `${slug(c.test_name)}-${h.slice(0, 8)}`;
    const isGhost = c.design.type === "ghost_bidding";
    const email = `Subject: Locked test plan: ${c.test_name} (fingerprint ${shortCode(h)})\n\nHi all,\n\nAttached is the locked plan for "${c.test_name}" ` +
      `(plan file and summary). Ads run ${c.dates.test_start} to ${c.dates.test_end}. ${pct(c.design.control_share, 0)} of households, ` +
      `chosen at random, get no ads until ${c.dates.cooldown_end}.\n\nPlan fingerprint (SHA-256):\n${h}\n\nPlease confirm that you can ` +
      `keep the control households without the ads${isGhost ? " and log the ghost ads" : ""}. When we read the results, this fingerprint is checked to show the plan wasn't changed.\n\n` +
      "Open plan.html (attached) for the plan on one page.\n";
    return (
      <section className="card" data-testid="household-locked">
        <h2>🔒 Plan locked</h2>
        <p>Plan fingerprint<InfoTip term="hash" />, short code <span className="short-code">{shortCode(h)}</span></p>
        <div className="hash" data-testid="plan-hash">{groupHash(h)}</div>
        <div className="callout ok" style={{ marginTop: 16 }}>
          <strong>Send the plan file, the plan page and this fingerprint to the advertiser and the vendor before the first ad ({pretty(c.dates.test_start)}).</strong>{" "}
          That email is the proof that the plan came first. FOSIT has no server, so it cannot be your witness.
        </div>
        {locked.appendix?.sizing?.chosen.too_few_buyers && (
          <p className="callout warn">The control group is expected to have under 30 buyers. A test this small will most likely show only noise. Use a larger control share, a longer test, or more households.</p>
        )}
        <div className="row">
          <button className="btn-primary" onClick={() => downloadText(JSON.stringify(locked, null, 2), `${base}.fosit-plan.json`)}>Download plan file (JSON)</button>
          <button data-testid="household-plan-html" onClick={async () => downloadText(await callPython<string>("household_plan_html", { commitment: c, fingerprint: h }), `${base}.html`, "text/html")}>Download plan page (HTML)</button>
          <button onClick={async () => { try { await navigator.clipboard.writeText(email); setCopied(true); } catch { setCopied(false); } }}>{copied ? "✓ Copied" : "Copy email text"}</button>
        </div>
        <details><summary>Email text</summary><pre className="small" style={{ whiteSpace: "pre-wrap" }}>{email}</pre></details>
        {page && <><h3 style={{ marginTop: 18 }}>The plan on one page</h3><PlanPage md={page} /></>}
        {locked.appendix?.sizing && level !== "brief" && <><h3>What the test can see</h3><SizingTable z={locked.appendix.sizing} chosenPct={Math.round(c.design.control_share * 100)} /></>}
        <div className="callout" style={{ marginTop: 16 }}>
          <strong>When the test is over</strong> (after {pretty(c.dates.cooldown_end)}), come back with the plan file and the vendor's counts.{" "}
          <button type="button" onClick={onRead}>Go to "Read the results" with this plan →</button>
        </div>
        <p className="small muted" style={{ marginTop: 16 }}>Need to change something? Unlock and edit. A new lock makes a new plan with a new fingerprint.</p>
        <button className="link-btn small" onClick={() => { onLocked(null); setPage(null); }}>Unlock and edit</button>
      </section>
    );
  }

  return (
    <>
      <section className="card" aria-labelledby="hh-kind">
        <h2 id="hh-kind">Which test?</h2>
        <div className="choice-grid" role="group" aria-labelledby="hh-kind">
          {DESIGNS.map((d) => (
            <button key={d.id} type="button" className="choice" aria-pressed={f.design === d.id} onClick={() => set({ design: d.id })}>
              <strong>{d.title}{d.id === "ghost_bidding" && <InfoTip term="ghostBidding" />}</strong>
              <span className="muted small">{d.text}</span>
              <span className="good">{d.good}</span>
            </button>
          ))}
        </div>
      </section>

      <section className="card">
        <h2>Your test</h2>
        <div className="grid-2">
          <div className="field"><label htmlFor="hh-name">Test name</label>
            <input id="hh-name" type="text" value={f.name} placeholder="e.g. Spring household test" onChange={(e) => set({ name: e.target.value })} /></div>
          {level !== "brief" && <div className="field"><label htmlFor="hh-adv">Advertiser <span className="hint">(optional, appears on the plan)</span></label>
            <input id="hh-adv" type="text" value={f.advertiser} onChange={(e) => set({ advertiser: e.target.value })} /></div>}
        </div>
        <div className="grid-2">
          <div className="field"><label htmlFor="hh-start">First day of the ads</label>
            <input id="hh-start" type="date" value={f.testStart} onChange={(e) => set({ testStart: e.target.value })} /></div>
          <div className="field"><label htmlFor="hh-weeks">Weeks of ads</label>
            <select id="hh-weeks" value={f.weeks} onChange={(e) => set({ weeks: Number(e.target.value) })}>{[2, 3, 4, 6, 8, 12].map((w) => <option key={w} value={w}>{w}</option>)}</select></div>
        </div>
        {level !== "brief" && (
          <div className="grid-2">
            <div className="field"><label htmlFor="hh-cool">Days after the ads in which purchases still count<InfoTip term="cooldown" /></label>
              <input id="hh-cool" type="number" min={0} max={60} value={f.cooldown} onChange={(e) => set({ cooldown: Math.max(0, Math.round(Number(e.target.value))) })} /></div>
            <div className="field"><label htmlFor="hh-cur">Currency</label>
              <select id="hh-cur" value={f.currency} onChange={(e) => set({ currency: e.target.value })}>{["USD", "CAD", "EUR", "GBP", "AUD"].map((x) => <option key={x}>{x}</option>)}</select></div>
          </div>
        )}
        {/^\d{4}-\d{2}-\d{2}$/.test(f.testStart) && <p className="small muted">Ads {pretty(dates.test_start)} – {pretty(dates.test_end)}. Purchases count to {pretty(dates.cooldown_end)}.</p>}
      </section>

      <section className="card" aria-labelledby="hh-size">
        <h2 id="hh-size">What can the test see?</h2>
        <div className="grid-2">
          <div className="field"><label htmlFor="hh-n">Households in the test (both groups)</label>
            <input id="hh-n" type="number" min={0} step={1000} value={f.households ?? ""} onChange={(e) => set({ households: e.target.value ? Number(e.target.value) : null })} /></div>
          <div className="field">
            <label htmlFor="hh-rate">{f.rateKind === "weekly" ? "Share of households that buy in one week (%)" : "Share of households that buy during the test, with no ads (%)"}</label>
            <input id="hh-rate" type="number" min={0} max={100} step={0.1} value={f.ratePct ?? ""} onChange={(e) => set({ ratePct: e.target.value ? Number(e.target.value) : null })} />
            <span className="hint">
              <button type="button" className="link-btn small" onClick={() => set({ rateKind: f.rateKind === "weekly" ? "test" : "weekly" })}>
                {f.rateKind === "weekly" ? "I know the share for the whole test" : "I know the share for one week"}
              </button>{f.rateKind === "weekly" ? " FOSIT works out the share for the whole test." : ""}
            </span>
          </div>
        </div>
        <div className="grid-2">
          <div className="field"><label htmlFor="hh-reach">Share of households that the ads reach (%) <span className="hint">{ghost ? "(needed to size ghost bidding)" : "(optional)"}</span></label>
            <input id="hh-reach" type="number" min={0} max={100} step={1} value={f.reachPct ?? ""} onChange={(e) => set({ reachPct: e.target.value ? Number(e.target.value) : null })} /></div>
          {level === "full" && <div className="field"><label htmlFor="hh-rrate">Purchase rate of reached households with no ads (%) <span className="hint">(if it differs)</span></label>
            <input id="hh-rrate" type="number" min={0} max={100} step={0.1} value={f.reachedRatePct ?? ""} onChange={(e) => set({ reachedRatePct: e.target.value ? Number(e.target.value) : null })} /></div>}
        </div>
        {sizeError && <div className="callout err">{sizeError}</div>}
        {!cfg && <p className="small muted">Give the households and the share that buys. FOSIT then shows the smallest lift that the test can see.</p>}
        {cfg && !sizing && !sizeError && <p className="small muted" aria-live="polite">⏳ Sizing the test…</p>}
        {sizing && (
          <>
            <h3>Choose the control share</h3>
            <SizingTable z={sizing} chosenPct={f.controlPct} onChoose={(p) => set({ controlPct: p })} />
            {ghost && !sizing.chosen.reach && <p className="callout warn small">Give the share of households that the ads reach. Without it, FOSIT cannot size ghost bidding.</p>}
            {chosen?.too_few_buyers && <p className="callout warn small">With a {pct(chosen.control_share, 0)} control group, the control group is expected to have under 30 buyers. A test this small will most likely show only noise.</p>}
          </>
        )}
        {(level === "full" || !sizing) && (
          <div className="field" style={{ maxWidth: 260, marginTop: 10 }}><label htmlFor="hh-share">Control share (%)</label>
            <input id="hh-share" type="number" min={1} max={99} value={f.controlPct} onChange={(e) => set({ controlPct: Number(e.target.value) })} /></div>
        )}
      </section>

      <section className="card">
        <h2>What counts as success?</h2>
        <div className="grid-2">
          <div className="field"><label htmlFor="hh-basis">What would make the ads worth it?</label>
            <select id="hh-basis" value={f.basis} onChange={(e) => set({ basis: e.target.value as PlanForm["basis"], target: null })}>
              <option value="planned_mde">I'm not sure yet</option>
              <option value="min_lift">I know the smallest lift that matters</option>
              <option value="target_icpa">I know the most I can pay for one extra buyer</option>
            </select></div>
          {f.basis !== "planned_mde" && (
            <div className="field"><label htmlFor="hh-target">{f.basis === "min_lift" ? "Smallest lift that matters (%)" : `The most you can pay for one extra buyer (${f.currency})`}</label>
              <input id="hh-target" type="number" min={0} step={f.basis === "min_lift" ? 0.5 : 1} value={f.target ?? ""} onChange={(e) => set({ target: e.target.value ? Number(e.target.value) : null })} /></div>
          )}
        </div>
        {f.basis === "planned_mde" && level !== "brief" && <p className="small muted">That is fine. FOSIT then compares the result with the smallest lift that the test can see.</p>}
        {level !== "brief" && (
          <div className="field"><label htmlFor="hh-seg">Segments named before the test <span className="hint">(optional, separated by commas)</span></label>
            <input id="hh-seg" type="text" value={f.segments} placeholder="e.g. new customers, past customers" onChange={(e) => set({ segments: e.target.value })} />
            <span className="hint">A segment that is not in the plan can give a direction at most.</span></div>
        )}
      </section>

      <section className="card">
        <h2>Lock the plan</h2>
        <label className="check">
          <input type="checkbox" checked={f.confirmed} onChange={(e) => set({ confirmed: e.target.checked })} />
          <span>The vendor confirmed that it can put households in two groups at random, and keep the control households without the ads{ghost ? ". It also confirmed that it can log ghost ads" : ""}.</span>
        </label>
        {error && <div className="callout err" role="alert">{error}</div>}
        <button className="btn-primary" disabled={problems.length > 0 || busy} onClick={lock}>{busy ? "Locking…" : "Lock plan"}</button>
        {problems.length > 0 && <ul className="small muted" aria-live="polite">{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
      </section>
    </>
  );
}
