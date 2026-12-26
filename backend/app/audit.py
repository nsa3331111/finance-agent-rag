"""A tamper-evident record of every answer: one JSON line per answer, each line chained to the one before.

Each record holds the question, the answer as released or held, the verifier's verdict, the tools called,
the mode and model, and two hashes: `prev` (the previous record's hash) and `hash` (SHA-256 of this record
without its own hash). Editing, deleting or reordering any line breaks every hash after it, which
`python -m app.audit verify <file>` reports with the line number.

This shows that the log was not changed after the fact. It does not prove who wrote it: for that, sign the
head hash or ship the file to write-once storage. Nothing here is encrypted, so keep the file where the
questions are allowed to be.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import settings

GENESIS = "0" * 64


def _digest(record: dict) -> str:
    body = {k: v for k, v in record.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def _last_hash(path: Path) -> tuple[str, int]:
    if not path.exists() or path.stat().st_size == 0:
        return GENESIS, 0
    lines = path.read_text(encoding="utf-8").splitlines()
    last = json.loads(lines[-1])
    return last["hash"], len(lines)


def _model_name(mode: str) -> str | None:
    try:
        if mode == "local":
            return settings.local_model()
        if mode == "azure":
            return settings.azure_deployment()
        if mode == "bedrock":
            return settings.bedrock_model_id()
    except RuntimeError:
        return None
    return None


def append(path: str | os.PathLike, entry: dict) -> dict:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    prev, seq = _last_hash(p)
    record = {"seq": seq + 1, "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), **entry, "prev": prev}
    record["hash"] = _digest(record)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    return record


def append_answer(path: str | os.PathLike, result) -> dict:
    return append(
        path,
        {
            "mode": result.mode,
            "model": _model_name(result.mode),
            "question": result.question,
            "answer": result.answer,
            "status": result.verdict["status"],
            "failed_checks": [c["name"] for c in result.verdict["checks"] if not c["passed"]],
            "tool_calls": result.evidence.calls,
            "latency_ms": result.latency_ms,
        },
    )


def verify_file(path: str | os.PathLike) -> tuple[bool, str]:
    p = Path(path)
    if not p.exists():
        return False, f"{p} does not exist"
    prev = GENESIS
    lines = p.read_text(encoding="utf-8").splitlines()
    for n, line in enumerate(lines, start=1):
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            return False, f"line {n} is not valid JSON"
        if record.get("seq") != n:
            return False, f"line {n} has sequence number {record.get('seq')}: a line was removed or moved"
        if record.get("prev") != prev:
            return False, f"line {n} does not follow line {n - 1}: the chain is broken"
        if record.get("hash") != _digest(record):
            return False, f"line {n} was changed after it was written"
        prev = record["hash"]
    return True, f"{len(lines)} record(s) intact; head hash {prev}"


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] != "verify":
        print("usage: python -m app.audit verify <audit.jsonl>")
        return 2
    ok, msg = verify_file(argv[1])
    print(("OK: " if ok else "BROKEN: ") + msg)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
