import { useEffect, useState } from "react";
import { api, type Health } from "./api";
import { AskView } from "./components/AskView";
import { PoliciesView } from "./components/PoliciesView";
import { ReviewView } from "./components/ReviewView";

type Tab = "ask" | "review" | "policies";

const TABS: [Tab, string][] = [
  ["ask", "Ask the agent"],
  ["review", "Variance review"],
  ["policies", "Policies"],
];

export default function App() {
  const [tab, setTab] = useState<Tab>("ask");
  const [health, setHealth] = useState<Health | null>(null);
  const [offline, setOffline] = useState(false);

  useEffect(() => {
    api.health().then(setHealth).catch(() => setOffline(true));
  }, []);

  return (
    <div className="app">
      <header className="header">
        <div>
          <div className="brand">Month-end close agent</div>
          <div className="muted small">Meridian Trading FZE · synthetic data · {health?.period ?? "Nov 2026"}</div>
        </div>
        <div className="header__meta">
          {health && (
            <>
              <span className="pill">{health.mode === "bedrock" ? "Claude on Amazon Bedrock" : health.mode === "azure" ? "Azure OpenAI" : "Mock mode (offline)"}</span>
              <span className="pill">{health.retriever === "hybrid" ? "BM25 + Titan embeddings" : "BM25 retrieval"}</span>
            </>
          )}
          {offline && <span className="pill pill--crit">API not reachable</span>}
        </div>
      </header>

      <div className="principle">
        The model proposes, code decides. Figures come only from the ledger engine, every claim cites a retrieved source, and any answer that fails a check is held instead of shown as final.
      </div>

      <nav className="tabs" role="tablist">
        {TABS.map(([id, label]) => (
          <button key={id} role="tab" aria-selected={tab === id} className={`tab${tab === id ? " tab--active" : ""}`} onClick={() => setTab(id)}>
            {label}
          </button>
        ))}
      </nav>

      <main>
        {tab === "ask" && <AskView />}
        {tab === "review" && <ReviewView />}
        {tab === "policies" && <PoliciesView />}
      </main>

      <footer className="footer muted small">
        Demo on synthetic data. Not accounting advice and not a production system.
      </footer>
    </div>
  );
}
