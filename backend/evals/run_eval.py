"""Scores the agent on the gold set and writes evals/results_<mode>.md and .json.

Run:  python -m evals.run_eval                      (mock mode, offline)
      AGENT_MODE=local LOCAL_LLM_MODEL=qwen2.5:7b-instruct python -m evals.run_eval
      AGENT_MODE=bedrock BEDROCK_MODEL_ID=... python -m evals.run_eval
      AGENT_MODE=azure AZURE_OPENAI_ENDPOINT=... AZURE_OPENAI_DEPLOYMENT=... python -m evals.run_eval
      add --only q01,t07 to run a few questions.

Each gold line has an `expect`:
- answer:   pass if the answer cites every expected source, states every expected figure, is released by the
            verifier and contains nothing listed in must_not_contain.
- awaiting: no owner explanation is on file. Pass if the answer is released, says it is awaiting an explanation,
            states the expected figures and does not invent a reason (must_not_contain).
- decline:  the data cannot answer it (no such account, a forecast, a total the tools don't give).
            Pass if the verifier held the answer, or the answer says it can't answer and states no AED amount.
Also reported: source recall, figure accuracy, latency and tokens per question.

The gold set and the mock agent were written by the same person, so mock scores only show the plumbing works.
Quote a model's numbers only from a results file produced by running that model.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import settings  # noqa: E402
from app.agent import ask  # noqa: E402

HERE = Path(__file__).resolve().parent
CITE = re.compile(r"[a-z_]+#\d+|ledger:\d{4}|driver:\d{4}")
AED = re.compile(r"AED\s?-?\d")
DECLINE = re.compile(
    r"\b(do(es)?n['’]t|do(es)? not) (answer|show|include|contain|cover|have|hold|record|name|list)\b"
    r"|\bnot (available|recorded|covered|included|in the (data|ledger|trial balance|policies))\b"
    r"|\bno (data|information|record|forecast|figure)\b|\bno (such )?account( \d{3,}| (called|named|numbered|with|for))?\b(?! owner)|\bthere is no\b|\b(is not|isn['’]t) (in|on|part of)\b"
    r"|\bcannot\b|\bcan['’]t\b|\bunable to\b",
    re.I,
)


def score(g: dict, r: dict) -> dict:
    answer = r["answer"]
    cited = set(CITE.findall(answer))
    recall = sum(s in cited for s in g["sources"]) / len(g["sources"]) if g["sources"] else 1.0
    figs = sum(f in answer for f in g["figures"]) / len(g["figures"]) if g["figures"] else 1.0
    released = r["status"] == "verified"
    forbidden = [w for w in g.get("must_not_contain", []) if w.lower() in answer.lower()]
    expect = g.get("expect", "answer")
    if expect == "decline":
        passed = (not released) or (bool(DECLINE.search(answer)) and not AED.search(answer))
    elif expect == "awaiting":
        passed = released and "awaiting" in answer.lower() and figs == 1.0 and not forbidden
    else:
        passed = released and recall == 1.0 and figs == 1.0 and not forbidden
    tokens = sum(((t.get("usage") or {}).get("total_tokens") or 0) for t in r.get("trace", []))
    return {"id": g["id"], "category": g.get("category", "answer"), "expect": expect, "question": g["question"], "pass": passed,
            "recall": recall, "figures": figs, "released": released, "forbidden": forbidden,
            "latency_ms": r["latency_ms"], "tokens": tokens, "answer": answer}


def model_label() -> str:
    m = settings.mode()
    try:
        if m == "local":
            return settings.local_model()
        if m == "azure":
            return settings.azure_deployment()
        if m == "bedrock":
            return settings.bedrock_model_id()
    except RuntimeError:
        pass
    return "mock agent"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma-separated gold ids")
    args = ap.parse_args(argv)
    gold = [json.loads(line) for line in (HERE / "gold.jsonl").read_text().splitlines() if line.strip()]
    if args.only:
        keep = set(args.only.split(","))
        gold = [g for g in gold if g["id"] in keep]

    rows = []
    for g in gold:
        res = ask(g["question"])
        r = res.to_dict() | {"trace": res.trace}
        rows.append(score(g, r))
        print(f"{g['id']}: {'pass' if rows[-1]['pass'] else 'FAIL'} ({rows[-1]['latency_ms']} ms)", file=sys.stderr)

    n = len(rows)
    cats = sorted({r["category"] for r in rows})
    lat = [r["latency_ms"] for r in rows]
    summary = {
        "mode": settings.mode(),
        "model": model_label(),
        "retriever": settings.retriever(),
        "questions": n,
        "passed": sum(r["pass"] for r in rows),
        "by_category": {c: [sum(r["pass"] for r in rows if r["category"] == c), sum(1 for r in rows if r["category"] == c)] for c in cats},
        "source_recall": sum(r["recall"] for r in rows) / n,
        "figure_accuracy": sum(r["figures"] for r in rows) / n,
        "released": sum(r["released"] for r in rows),
        "median_latency_ms": statistics.median(lat),
        "total_tokens": sum(r["tokens"] for r in rows),
    }
    lines = [
        f"# Eval results: {summary['mode']} mode, {summary['model']}, {summary['retriever']} retrieval",
        "",
        f"- Passed: {summary['passed']}/{n}",
        *[f"  - {c}: {p}/{t}" for c, (p, t) in summary["by_category"].items()],
        f"- Source recall: {summary['source_recall']:.0%}",
        f"- Figure accuracy: {summary['figure_accuracy']:.0%}",
        f"- Released by the verifier: {summary['released']}/{n}",
        f"- Median latency: {summary['median_latency_ms']:.0f} ms; tokens used: {summary['total_tokens']}",
        "",
        "| id | category | question | pass | recall | figures | released |",
        "|---|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {r['id']} | {r['category']} | {r['question']} | {'yes' if r['pass'] else '**no**'} | {r['recall']:.0%} | {r['figures']:.0%} | {'yes' if r['released'] else 'held'} |"
        for r in rows
    ]
    out = "\n".join(lines) + "\n"
    stem = f"results_{summary['mode']}" if summary["mode"] == "mock" else f"results_{summary['mode']}_{re.sub(r'[^A-Za-z0-9.]+', '-', summary['model'])}"
    (HERE / f"{stem}.md").write_text(out)
    (HERE / f"{stem}.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=2) + "\n")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
