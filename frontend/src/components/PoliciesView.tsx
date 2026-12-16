import { useEffect, useMemo, useState } from "react";
import { api, type Source } from "../api";

export function PoliciesView() {
  const [chunks, setChunks] = useState<Source[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.policies().then(setChunks).catch((e: Error) => setError(e.message));
  }, []);

  const docs = useMemo(() => {
    const map = new Map<string, Source[]>();
    for (const c of chunks) map.set(c.document, [...(map.get(c.document) ?? []), c]);
    return [...map.entries()];
  }, [chunks]);

  if (error) return <div className="error">{error}</div>;

  return (
    <div className="policies">
      <p className="muted small">
        The agent retrieves from these synthetic policies. Each section is one retrievable unit with the id the agent cites.
      </p>
      <div className="policy-grid">
        {docs.map(([doc, sections]) => (
          <section key={doc} className="card">
            <h2>{doc}</h2>
            {sections.map((s) => (
              <div key={s.id} className="source">
                <div className="source__title">
                  <code>{s.id}</code> {s.section}
                </div>
                <p>{s.text}</p>
              </div>
            ))}
          </section>
        ))}
      </div>
    </div>
  );
}
