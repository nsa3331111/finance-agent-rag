import type { Check } from "../api";

const LABELS: Record<string, string> = {
  cites_sources: "Cites its sources",
  citations_exist: "Every citation was retrieved in this run",
  figures_match_ledger: "Every figure re-derived from the ledger or policy",
};

export function Verdict({ status, checks, compact = false }: { status: "verified" | "held"; checks: Check[]; compact?: boolean }) {
  const ok = status === "verified";
  return (
    <div className={`verdict ${ok ? "verdict--ok" : "verdict--held"}${compact ? " verdict--compact" : ""}`}>
      <div className="verdict__head">
        <span className="verdict__dot" aria-hidden />
        {ok ? "Released: passed all checks" : "Held for review: failed a check"}
      </div>
      {!compact && (
        <ul className="verdict__checks">
          {checks.map((c) => (
            <li key={c.name} className={c.passed ? "pass" : "fail"}>
              <span className="mark" aria-hidden>{c.passed ? "✓" : "✕"}</span>
              <span>
                <strong>{LABELS[c.name] ?? c.name}</strong>
                <span className="detail">{c.detail}</span>
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
