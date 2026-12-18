"""Scores the agent on a gold set and writes evals/results.md.

Run:  python -m evals.run_eval            (mock mode, no AWS)
      AGENT_MODE=bedrock BEDROCK_MODEL_ID=... python -m evals.run_eval
      AGENT_MODE=azure AZURE_OPENAI_ENDPOINT=... AZURE_OPENAI_DEPLOYMENT=... python -m evals.run_eval
Metrics per question:
- source recall: share of the expected sources that the answer cites
- figure accuracy: share of the expected figures that appear in the answer
- released: the verifier passed the answer
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import settings  # noqa: E402
from app.agent import ask  # noqa: E402

HERE = Path(__file__).resolve().parent


def main() -> int:
    gold = [json.loads(line) for line in (HERE / "gold.jsonl").read_text().splitlines() if line.strip()]
    rows, totals = [], {"recall": 0.0, "figures": 0.0, "released": 0}
    for g in gold:
        r = ask(g["question"]).to_dict()
        cited = set(re.findall(r"[a-z_]+#\d+|ledger:\d{4}|driver:\d{4}", r["answer"]))
        recall = sum(s in cited for s in g["sources"]) / len(g["sources"])
        figs = (sum(f in r["answer"] for f in g["figures"]) / len(g["figures"])) if g["figures"] else 1.0
        released = r["status"] == "verified"
        totals["recall"] += recall
        totals["figures"] += figs
        totals["released"] += released
        rows.append((g["id"], g["question"], recall, figs, released))

    n = len(gold)
    lines = [
        f"# Eval results ({settings.mode()} mode, {settings.retriever()} retrieval)",
        "",
        f"- Questions: {n}",
        f"- Source recall: {totals['recall'] / n:.0%}",
        f"- Figure accuracy: {totals['figures'] / n:.0%}",
        f"- Released by the verifier: {totals['released']}/{n}",
        "",
        "| id | question | source recall | figures | released |",
        "|---|---|---|---|---|",
    ]
    lines += [f"| {i} | {q} | {rc:.0%} | {fg:.0%} | {'yes' if ok else 'held'} |" for i, q, rc, fg, ok in rows]
    out = "\n".join(lines) + "\n"
    (HERE / f"results_{settings.mode()}.md").write_text(out)
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
