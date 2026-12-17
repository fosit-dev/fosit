// "Find your test": a short interview that ends in one recommended test (METHODOLOGY §18).
// One question at a time; a tap answers and moves on. After the first round the recommendation shows at once, and
// each further answer runs it again. Every question and every sentence of advice comes from the engine
// (core/fosit/explore.py); this file only lays them out.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BUILT_CORE_SHA256 } from "../lib/core";
import { useLevel } from "../lib/level";
import { scrollToTop } from "../embed";
import { callPython, onEngineStatus } from "../worker/client";
import { EXPECT, answerLabel, isAnswered, nextFirst, nextMore, startFor, startLabel } from "./logic";
import type { Answers, Question, Recommendation, Start, TestRow } from "./types";

type Loaded = { questions: Question[]; firstRound: string[] | null };

/** The questions: from the file that the build wrote from the engine (so the first one shows before the engine has
 * loaded), or from the engine itself when the file is missing or belongs to another build. */
async function loadQuestions(): Promise<Loaded> {
  try {
    const r = await fetch(new URL("./fosit-explore.json", document.baseURI), { cache: "no-cache" });
    if (r.ok) {
      const j = (await r.json()) as { core_sha256?: string; first_round?: string[]; questions?: Question[] };
      if (Array.isArray(j.questions) && j.questions.length && Array.isArray(j.first_round)
        && (!BUILT_CORE_SHA256 || j.core_sha256 === BUILT_CORE_SHA256)) return { questions: j.questions, firstRound: j.first_round };
    }
  } catch {
    /* no file, or not JSON: ask the engine */
  }
  const [questions, firstRound] = await Promise.all([callPython<Question[]>("explore_questions", {}), callPython<string[]>("explore_first_round", {})]);
  return { questions, firstRound };
}

const sentences = (xs: string[]) => xs.join(" ");

/** One test of a recommendation: what it is, what to expect from it, and what stands between the business and it. */
function TestCard({ t, kind, onStart }: { t: TestRow; kind: "best" | "other" | "nearest"; onStart?: () => void }) {
  const { level } = useLevel();
  const e = EXPECT[t.expect];
  const Name = kind === "best" ? "h3" : "h4";
  return (
    <div className={`fit-test ${kind}`} data-testid={`test-${t.design}`}>
      <Name className="fit-name">{t.name}</Name>
      <p style={{ margin: "0 0 8px" }}>{t.how}</p>
      <p className="expect-line">
        <span className={`expect ${e.tone}`}><span className="sr-only">What to expect: </span>{e.label}</span>{" "}
        <span className="small">{t.expect_why}{t.expect === "directional" ? " A direction is not proof." : ""}</span>
      </p>
      <dl className="fit-facts">
        {t.why.length > 0 && (kind !== "other" || level !== "brief") && <><dt>Why it fits</dt><dd>{sentences(t.why)}</dd></>}
        {t.gives_up.length > 0 && <><dt>What you give up</dt><dd>{sentences(t.gives_up)}</dd></>}
        {t.first.length > 0 && <><dt>Do first</dt><dd>{t.first.length > 1 ? <ul>{t.first.map((x) => <li key={x}>{x}</li>)}</ul> : t.first[0]}</dd></>}
        {t.blocked.length > 0 && <><dt>In the way</dt><dd>{sentences(t.blocked)}</dd></>}
      </dl>
      {level === "full" && !t.blocked.length && <p className="tiny">Command line: <code>fosit_cli.py {t.run} ...</code></p>}
      {onStart && <button type="button" className={kind === "best" ? "btn-primary" : ""} onClick={onStart}>{kind === "best" ? startLabel(t) : `Use "${t.name}" →`}</button>}
    </div>
  );
}

export function Explore({ onStart, onSkip }: { onStart: (s: Start) => void; onSkip: () => void }) {
  const { level } = useLevel();
  const [qs, setQs] = useState<Loaded | null>(null);
  const [answers, setAnswers] = useState<Answers>({});
  const [asking, setAsking] = useState<string | null>(null);      // the question on screen; null = none
  const [trail, setTrail] = useState<string[]>([]);               // the questions before it, for "Back"
  const [mode, setMode] = useState<"first" | "more" | "change">("first");
  const [more, setMore] = useState({ total: 0, done: 0 });        // progress of the questions after the first round
  const [skipped, setSkipped] = useState<string[]>([]);
  const [draft, setDraft] = useState<string[]>([]);               // a question with several answers, before "Next"
  const [rec, setRec] = useState<Recommendation | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const run = useRef(0);
  const onScreen = useRef<string | null>(null);                   // the question on screen now, for an answer that is still running
  onScreen.current = asking;
  const heading = useRef<HTMLHeadingElement>(null);
  const resultHeading = useRef<HTMLHeadingElement>(null);

  useEffect(() => onEngineStatus(setStatus), []);
  useEffect(() => {
    let live = true;
    loadQuestions().then((x) => {
      if (!live) return;
      setQs(x);
      setAsking(x.firstRound?.[0] ?? x.questions[0]?.id ?? null);
    }).catch((e) => { if (live) setError(e instanceof Error ? e.message : String(e)); });
    return () => { live = false; };
  }, []);

  const order = useMemo(() => qs?.questions.map((q) => q.id) ?? [], [qs]);
  const byId = useMemo(() => Object.fromEntries((qs?.questions ?? []).map((q) => [q.id, q])), [qs]);
  const q = asking ? byId[asking] : null;
  // While a later answer runs, the last recommendation stays on screen under the question.
  const showResult = !!rec?.ready && (asking === null || mode !== "first");

  // A new question: move the keyboard and the screen reader to it. The result: the same, when it first shows.
  useEffect(() => {
    if (asking) { setDraft(Array.isArray(answers[asking]) ? (answers[asking] as string[]) : []); heading.current?.focus(); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [asking]);
  useEffect(() => { if (showResult && asking === null) resultHeading.current?.focus(); }, [showResult, asking]);

  const recommend = useCallback(async (a: Answers): Promise<Recommendation | null> => {
    const mine = ++run.current;
    setBusy(true);
    setError(null);
    try {
      const r = await callPython<Recommendation>("explore_recommend", { answers: a });
      if (mine !== run.current) return null;
      setRec(r);
      return r;
    } catch (e) {
      if (mine === run.current) setError(e instanceof Error ? e.message : String(e));
      return null;
    } finally {
      if (mine === run.current) setBusy(false);
    }
  }, []);

  const go = (id: string | null) => {
    if (asking && id) setTrail((t) => [...t, asking]);
    if (!id) setTrail([]);
    setAsking(id);
    if (!id) scrollToTop();
  };

  /** Take an answer, then ask the next question or run the recommendation. */
  const submit = async (id: string, value: string | string[]) => {
    const next = { ...answers, [id]: value };
    setAnswers(next);
    if (mode === "first" && qs?.firstRound) {
      const open = nextFirst(qs.firstRound, next);
      if (open) return go(open);
    }
    const r = await recommend(next);
    if (!r) return;
    if (mode === "more") setMore((m) => ({ ...m, done: m.done + 1 }));
    if (onScreen.current !== id) return;      // the person stopped, skipped or went back while the answer ran: stay there
    if (mode === "first" && !r.ready) return go(order.find((x) => r.missing.includes(x)) ?? null);
    if (mode === "more") return go(nextMore(order, r.missing, skipped));
    setMode("more");
    go(null);
  };

  const skip = (id: string) => {
    const s = [...skipped, id];
    setSkipped(s);
    setMore((m) => ({ ...m, done: m.done + 1 }));
    go(rec ? nextMore(order, rec.missing, s) : null);
  };

  const back = () => {
    const prev = trail[trail.length - 1];
    setTrail((t) => t.slice(0, -1));
    setAsking(prev ?? null);
  };

  const sharpen = () => {
    if (!rec) return;
    const open = rec.missing.filter((x) => order.includes(x));
    setSkipped([]);
    setMode("more");
    setMore({ total: open.length, done: 0 });
    setTrail([]);
    setAsking(nextMore(order, rec.missing, []));
  };

  const change = (id: string) => { setMode("change"); setTrail([]); setAsking(id); scrollToTop(); };
  const restart = () => {
    run.current++;
    setAnswers({}); setRec(null); setMode("first"); setSkipped([]); setTrail([]); setBusy(false); setError(null);
    setAsking(qs?.firstRound?.[0] ?? order[0] ?? null);
    scrollToTop();
  };

  // Keys 1 to 9 choose an answer, so a person at a keyboard moves as fast as a person who taps.
  const onKey = (e: React.KeyboardEvent) => {
    if (!q || busy || e.altKey || e.ctrlKey || e.metaKey || (e.target as HTMLElement).tagName === "INPUT") return;
    const o = q.options[Number(e.key) - 1];
    if (!o || !/^[1-9]$/.test(e.key)) return;
    e.preventDefault();
    if (q.multi) setDraft((d) => (d.includes(o.id) ? d.filter((x) => x !== o.id) : [...d, o.id]));
    else void submit(q.id, o.id);
  };

  const first = qs?.firstRound;
  const progress = !q ? "" : mode === "first"
    ? first ? `Question ${first.indexOf(q.id) + 1} of ${first.length}` : `Question ${Object.keys(answers).filter((k) => k !== q.id).length + 1}`
    : mode === "more" ? `Question ${Math.min(more.done + 1, more.total)} of ${more.total} more` : "Change an answer";
  const openCount = rec ? rec.missing.filter((x) => order.includes(x)).length : 0;
  const best = rec?.recommended ?? null;
  const answered = (qs?.questions ?? []).filter((x) => isAnswered(answers, x.id));

  return (
    <div className="interview">
      <h1 style={{ fontSize: "1.8rem" }}>Find your test</h1>
      {mode === "first" && !rec?.ready && (
        <p className="muted">Answer {first?.length ?? "a few"} short questions. FOSIT shows the test that fits your business. No data is needed for this step.</p>
      )}

      {!qs && !error && <p className="muted" aria-live="polite">⏳ {status && status !== "Ready" ? status : "Loading the questions…"}</p>}
      {error && (
        <div className="callout err" role="alert">
          FOSIT could not continue: {error}{" "}
          <button type="button" className="link-btn" onClick={() => (qs ? void recommend(answers) : window.location.reload())}>Try again</button>
        </div>
      )}

      {q && !(busy && mode === "first") && (
        <section className="card question" aria-labelledby="question" onKeyDown={onKey}>
          <div className="row small muted" style={{ marginBottom: 8 }}>
            <span aria-live="polite" data-testid="progress">{progress}</span>
            <span className="spacer" />
            {(trail.length > 0 || mode !== "first") && <button type="button" className="link-btn small" onClick={back}>← Back</button>}
          </div>
          <h2 id="question" ref={heading} tabIndex={-1}>{q.ask}</h2>
          <div className="options" role="group" aria-labelledby="question">
            {q.options.map((o, i) => {
              const on = q.multi ? draft.includes(o.id) : answers[q.id] === o.id;
              return (
                <button key={o.id} type="button" className="option" aria-pressed={on} disabled={busy}
                  onClick={() => (q.multi ? setDraft((d) => (d.includes(o.id) ? d.filter((x) => x !== o.id) : [...d, o.id])) : void submit(q.id, o.id))}>
                  <span className="key" aria-hidden>{q.multi ? (on ? "✓" : "") : i + 1}</span>
                  <span>{o.label}</span>
                </button>
              );
            })}
          </div>
          {q.multi && (
            <div className="row" style={{ marginTop: 14 }}>
              <button type="button" className="btn-primary" disabled={!draft.length || busy} onClick={() => void submit(q.id, q.options.map((o) => o.id).filter((id) => draft.includes(id)))}>Next →</button>
              {!draft.length && <span className="small muted">Choose one answer or more.</span>}
            </div>
          )}
          {mode === "more" && <p style={{ margin: "14px 0 0" }}><button type="button" className="link-btn small" onClick={() => skip(q.id)}>Skip this question</button>
            {" · "}<button type="button" className="link-btn small" onClick={() => go(null)}>Stop here</button></p>}
        </section>
      )}

      {busy && <p className="muted" aria-live="polite">⏳ {status && status !== "Ready" ? status : "Finding the test that fits…"}</p>}

      {showResult && rec && (
        <>
          <section className="card" aria-labelledby="fit" data-testid="recommendation">
            <h2 id="fit" ref={resultHeading} tabIndex={-1}>{best ? "The test that fits" : "No test fits yet"}</h2>
            {best ? (
              <>
                <TestCard t={best} kind="best" onStart={() => onStart(startFor(best, rec.answers))} />
                {rec.gap && (
                  <div className="callout warn" data-testid="gap">
                    <strong>The gap.</strong> {rec.gap}
                    {rec.nearest && <> The nearest test that can give a firm result: <strong>{rec.nearest.name}</strong>. In the way: {sentences(rec.nearest.blocked.length ? rec.nearest.blocked : rec.nearest.first)}</>}
                  </div>
                )}
              </>
            ) : (
              <>
                <div className="callout warn" data-testid="nothing-fits">{rec.nothing_fits ?? "FOSIT needs more answers to find a test."}</div>
                {rec.nearest && (
                  <>
                    <p className="small muted" style={{ marginBottom: 6 }}>The nearest test. It cannot run until the points under "In the way" change.</p>
                    <TestCard t={rec.nearest} kind="nearest" />
                  </>
                )}
              </>
            )}
            {openCount > 0 && asking === null && (
              <p style={{ margin: "16px 0 0" }}>
                <button type="button" onClick={sharpen} data-testid="sharpen">Answer {openCount} more {openCount === 1 ? "question" : "questions"} to make this sharper</button>
              </p>
            )}
          </section>

          {rec.brief.advice.length > 0 && (
            <section className="card" aria-labelledby="advice">
              <h3 id="advice">For the people who decide</h3>
              <ul className="plain-list">{rec.brief.advice.map((x) => <li key={x}>{x}</li>)}</ul>
            </section>
          )}

          {rec.alternatives.length > 0 && (
            <section className="card" aria-labelledby="others">
              <h3 id="others">Other tests that can work</h3>
              {rec.alternatives.slice(0, 2).map((t) => <TestCard key={t.design} t={t} kind="other" onStart={() => onStart(startFor(t, rec.answers))} />)}
            </section>
          )}

          {rec.ruled_out.length > 0 && (
            <section className="card">
              <details open={level === "full"}>
                <summary>Tests that cannot work, and why ({rec.ruled_out.length})</summary>
                <ul className="plain-list">{rec.ruled_out.map((t) => <li key={t.design}><strong>{t.name}.</strong> {sentences(t.blocked)}</li>)}</ul>
              </details>
            </section>
          )}

          <section className="card">
            <details>
              <summary>Your answers ({answered.length})</summary>
              <ul className="plain-list">
                {answered.map((x) => (
                  <li key={x.id}>{x.ask} <strong>{answerLabel(x, answers)}</strong>{" "}
                    <button type="button" className="link-btn small" aria-label={`Change the answer to: ${x.ask}`} onClick={() => change(x.id)}>Change</button></li>
                ))}
              </ul>
              <button type="button" className="link-btn small" onClick={restart}>Start again</button>
            </details>
          </section>
        </>
      )}

      <p className="small" style={{ marginTop: 18 }}>
        <button type="button" className="link-btn" onClick={onSkip}>Skip, I know which test I want</button>
      </p>
    </div>
  );
}
