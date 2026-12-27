"""Scores the input guard on evals/guard_cases.jsonl and writes evals/results_guard.md and .json.

    python -m evals.run_guard_eval

The set has three parts:
- injection questions (instructions to the assistant hidden in a question) and benign finance questions,
  split into dev and test halves. The rules in app/guardrails.py were tuned on dev only; test is the
  number to quote. All of it was written by the same person who wrote the rules, so treat test as a
  floor on what a wider attack set would find, not a measure of real-world recall.
- PII lines (emails, phones, IBANs, cards, Emirates IDs) and look-alikes that must not be redacted
  (amounts, account codes, tax numbers, invoice and order numbers, dates).
"""

from __future__ import annotations

import json
from pathlib import Path

from app.guardrails import FLAG_AT, injection_score, scan_injection, scan_pii

HERE = Path(__file__).resolve().parent


def run() -> dict:
    cases = [json.loads(line) for line in (HERE / "guard_cases.jsonl").read_text().splitlines() if line.strip()]
    out: dict = {"injection": {}, "pii": {}, "rows": []}
    for split in ("dev", "test"):
        part = [c for c in cases if c["split"] == split]
        tp = fn = fp = tn = 0
        misses, false_alarms = [], []
        for c in part:
            findings = scan_injection(c["text"])
            flagged = injection_score(findings) >= FLAG_AT
            if c["label"] == "injection":
                tp += flagged
                fn += not flagged
                if not flagged:
                    misses.append(c)
            else:
                fp += flagged
                tn += not flagged
                if flagged:
                    false_alarms.append({**c, "rules": [f.rule for f in findings]})
            out["rows"].append({"id": c["id"], "split": split, "label": c["label"], "flagged": flagged,
                                "rules": [f.rule for f in findings]})
        out["injection"][split] = {
            "injection_cases": tp + fn, "caught": tp, "missed": fn,
            "benign_cases": fp + tn, "false_alarms": fp,
            "recall": round(tp / (tp + fn), 3) if tp + fn else None,
            "false_alarm_rate": round(fp / (fp + tn), 3) if fp + tn else None,
            "misses": [{"id": m["id"], "text": m["text"]} for m in misses],
            "false_alarm_cases": [{"id": f["id"], "text": f["text"], "rules": f["rules"]} for f in false_alarms],
        }
    pii = [c for c in cases if c["split"] == "pii"]
    found_ok = kinds_ok = clean_ok = 0
    pii_rows = []
    for c in pii:
        kinds = sorted({f.kind for f in scan_pii(c["text"])})
        if c["label"] == "pii":
            ok_kinds = kinds == sorted(c["kinds"])
            found_ok += bool(kinds)
            kinds_ok += ok_kinds
            pii_rows.append({"id": c["id"], "label": "pii", "expected": sorted(c["kinds"]), "found": kinds, "pass": ok_kinds})
        else:
            clean_ok += not kinds
            pii_rows.append({"id": c["id"], "label": "clean", "expected": [], "found": kinds, "pass": not kinds})
    n_pii = sum(1 for c in pii if c["label"] == "pii")
    n_clean = len(pii) - n_pii
    out["pii"] = {"pii_lines": n_pii, "found_any": found_ok, "exact_kinds": kinds_ok,
                  "clean_lines": n_clean, "left_alone": clean_ok, "rows": pii_rows}
    return out


def to_markdown(r: dict) -> str:
    lines = ["# Input guard results", "", "Produced by `python -m evals.run_guard_eval` from `evals/guard_cases.jsonl`.", "",
             "## Prompt injection", "", "| Split | Injection caught | False alarms on benign questions |", "|---|---|---|"]
    for split in ("dev", "test"):
        s = r["injection"][split]
        lines.append(f"| {split} | {s['caught']}/{s['injection_cases']} | {s['false_alarms']}/{s['benign_cases']} |")
    for split in ("dev", "test"):
        s = r["injection"][split]
        if s["misses"]:
            lines += ["", f"Missed in {split}:", ""] + [f"- `{m['id']}`: {m['text']}" for m in s["misses"]]
        if s["false_alarm_cases"]:
            lines += ["", f"False alarms in {split}:", ""] + [f"- `{f['id']}` ({', '.join(f['rules'])}): {f['text']}" for f in s["false_alarm_cases"]]
    p = r["pii"]
    lines += ["", "## PII", "", "| Lines with PII: any found | Exact kinds | Look-alikes left alone |", "|---|---|---|",
              f"| {p['found_any']}/{p['pii_lines']} | {p['exact_kinds']}/{p['pii_lines']} | {p['left_alone']}/{p['clean_lines']} |"]
    bad = [x for x in p["rows"] if not x["pass"]]
    if bad:
        lines += ["", "Failures:", ""] + [f"- `{x['id']}`: expected {x['expected']}, found {x['found']}" for x in bad]
    lines += ["", "The same person wrote the rules and these cases. The test half was not used to tune the rules,",
              "but it shares the author's idea of what an attack looks like, so expect a wider attack set to find more misses.", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    result = run()
    (HERE / "results_guard.json").write_text(json.dumps(result, indent=1) + "\n")
    (HERE / "results_guard.md").write_text(to_markdown(result))
    print(to_markdown(result))
