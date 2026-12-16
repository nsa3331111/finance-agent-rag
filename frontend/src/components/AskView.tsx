import { useState } from "react";
import { api, type AskResponse } from "../api";
import { AnswerText } from "./AnswerText";
import { Verdict } from "./Verdict";

const EXAMPLES = [
  "Why is rent up this month?",
  "Which variances must be explained this month?",
  "How is marketing tracking against budget?",
  "What is the materiality threshold for explaining a variance?",
  "When is the trial balance frozen?",
  "Which rate is used to revalue foreign currency balances?",
];

export function AskView() {
  const [question, setQuestion] = useState(EXAMPLES[0]);
  const [result, setResult] = useState<AskResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [active, setActive] = useState<string | null>(null);

  const [tampered, setTampered] = useState(false);

  async function run(q: string, tamper = false) {
    setQuestion(q);
    setLoading(true);
    setError(null);
    setActive(null);
    setTampered(tamper);
    try {
      setResult(await api.ask(q, tamper));
    } catch (e) {
      setError((e as Error).message);
      setResult(null);
    } finally {
      setLoading(false);
    }
  }

  const ledgerById = (id: string) => result?.ledger.filter((l) => `ledger:${l.account}` === id || `driver:${l.account}` === id) ?? [];

  return (
    <div className="ask">
      <form
        className="ask__form"
        onSubmit={(e) => {
          e.preventDefault();
          if (question.trim().length >= 3) run(question.trim());
        }}
      >
        <label htmlFor="q" className="eyebrow">Ask about the November close</label>
        <div className="ask__row">
          <input id="q" value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={500} placeholder="e.g. Why is rent up this month?" />
          <button type="submit" className="primary" disabled={loading}>{loading ? "Working…" : "Ask"}</button>
          <button
            type="button"
            className="secondary"
            disabled={loading || question.trim().length < 3}
            onClick={() => run(question.trim(), true)}
            title="Changes one figure in the answer before the verifier runs, to show the answer being held"
          >
            Test the gate
          </button>
        </div>
        <div className="chips">
          {EXAMPLES.map((ex) => (
            <button type="button" key={ex} className="chip" onClick={() => run(ex)} disabled={loading}>
              {ex}
            </button>
          ))}
        </div>
      </form>

      {error && <div className="error">{error}</div>}

      {result && (
        <div className="ask__result">
          <section className="card answer">
            <div className="card__head">
              <h2>Answer</h2>
              <span className="muted small">{result.mode} mode · {result.latency_ms} ms · {result.tool_calls.length} tool calls</span>
            </div>
            {tampered && <div className="note">Gate test: one figure in this answer was changed by AED 5,000 before the checks ran.</div>}
            <AnswerText text={result.answer} active={active} onCite={setActive} />
            <Verdict status={result.status} checks={result.checks} />
          </section>

          <aside className="card evidence">
            <div className="card__head">
              <h2>Evidence</h2>
              <span className="muted small">click a citation to highlight</span>
            </div>
            {result.ledger.length > 0 && (
              <>
                <h3 className="eyebrow">Ledger (computed in code)</h3>
                {result.ledger.map((l) => (
                  <div key={`${l.account}-${l.basis}`} className={`fact${ledgerById(active ?? "").includes(l) ? " fact--active" : ""}`}>
                    <div className="fact__title">
                      {l.account} {l.name} <span className="muted">vs {l.basis === "prior" ? "prior month" : "budget"}</span>
                    </div>
                    <div className="fact__nums">
                      <span>{l.current_period_amount}</span>
                      <span className="muted">vs {l.comparison_amount}</span>
                      <span className={l.material ? "tag tag--warn" : "tag"}>{l.variance_amount} {l.variance_pct !== "n/a" && `(${l.variance_pct})`}</span>
                    </div>
                    <div className="small muted">{l.driver}</div>
                  </div>
                ))}
              </>
            )}
            {result.sources.length > 0 && (
              <>
                <h3 className="eyebrow">Policy sections retrieved</h3>
                {result.sources.map((s) => (
                  <div key={s.id} className={`source${active === s.id ? " source--active" : ""}`}>
                    <div className="source__title">
                      <code>{s.id}</code> {s.document} · {s.section}
                    </div>
                    <p>{s.text}</p>
                  </div>
                ))}
              </>
            )}
            <details className="trace">
              <summary>Tool calls</summary>
              <ol>
                {result.tool_calls.map((c, i) => (
                  <li key={i}>
                    <code>{c.tool}</code> <span className="muted">{JSON.stringify(c.input)}</span>
                  </li>
                ))}
              </ol>
            </details>
          </aside>
        </div>
      )}
    </div>
  );
}
