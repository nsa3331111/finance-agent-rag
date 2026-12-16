import { useEffect, useMemo, useState } from "react";
import { api, type Review } from "../api";
import { AnswerText } from "./AnswerText";
import { Verdict } from "./Verdict";

export function ReviewView() {
  const [review, setReview] = useState<Review | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [onlyMaterial, setOnlyMaterial] = useState(true);

  useEffect(() => {
    api.review().then(setReview).catch((e: Error) => setError(e.message));
  }, []);

  const rows = useMemo(() => (review ? review.rows.filter((r) => !onlyMaterial || r.material) : []), [review, onlyMaterial]);

  if (error) return <div className="error">{error}</div>;
  if (!review) return <div className="muted pad">Running the variance review…</div>;

  const s = review.summary;
  const tiles: [string, number, string][] = [
    ["Lines tested", s.lines_tested, ""],
    ["Must be explained", s.must_explain, "warn"],
    ["Escalate to CFO", s.escalate_to_cfo, "crit"],
    ["Awaiting owner's explanation", s.awaiting_explanation, "warn"],
    ["Held by the verifier", s.held_by_verifier, s.held_by_verifier ? "crit" : "ok"],
  ];

  return (
    <div className="review">
      <div className="tiles">
        {tiles.map(([label, value, tone]) => (
          <div key={label} className={`tile tile--${tone || "plain"}`}>
            <div className="tile__value">{value}</div>
            <div className="tile__label">{label}</div>
          </div>
        ))}
      </div>

      <div className="review__bar">
        <p className="muted small">
          Working-day-4 review of the {review.period} trial balance against the materiality policy: every account, against the prior month and against budget.
          Commentary is drafted only from ledger figures and owners' notes, then verified.
        </p>
        <label className="toggle">
          <input type="checkbox" checked={onlyMaterial} onChange={(e) => setOnlyMaterial(e.target.checked)} /> Only lines that must be explained
        </label>
      </div>

      <div className="card table-wrap">
        <table>
          <thead>
            <tr>
              <th>Account</th>
              <th>Against</th>
              <th className="num">{review.period}</th>
              <th className="num">Comparison</th>
              <th className="num">Variance</th>
              <th>Decision</th>
              <th>Commentary</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={`${r.account}-${r.basis}`}>
                <td>
                  <strong>{r.account}</strong> {r.name}
                </td>
                <td>{r.basis === "prior" ? "Prior month" : "Budget"}</td>
                <td className="num">{r.current_period_amount}</td>
                <td className="num">{r.comparison_amount}</td>
                <td className="num">
                  {r.variance_amount}
                  {r.variance_pct !== "n/a" && <div className="muted small">{r.variance_pct}</div>}
                </td>
                <td>
                  {r.escalate_to_cfo ? <span className="tag tag--crit">Escalate</span> : r.material ? <span className="tag tag--warn">Explain</span> : <span className="tag">Below threshold</span>}
                  <div className="muted small"><code>{r.deciding_rule}</code></div>
                </td>
                <td className="commentary">
                  {r.commentary ? (
                    <>
                      <AnswerText text={r.commentary} />
                      {r.verification && <Verdict status={r.verification.status} checks={r.verification.checks} compact />}
                    </>
                  ) : (
                    <span className="muted small">Not required</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
