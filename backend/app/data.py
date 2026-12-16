"""Loads the synthetic company's policies, trial balance and variance drivers."""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

PERIOD = "Nov 2026"
PRIOR_PERIOD = "Oct 2026"


@dataclass(frozen=True)
class Chunk:
    id: str  # e.g. "materiality#2"
    doc: str  # e.g. "materiality"
    doc_title: str
    heading: str
    text: str


@dataclass(frozen=True)
class Account:
    code: str
    name: str
    category: str  # revenue | expense | asset | liability
    actual: float
    prior: float
    budget: float


@dataclass(frozen=True)
class Driver:
    account: str
    basis: str  # prior | budget
    explanation: str
    source: str


def _chunk_markdown(doc: str, raw: str) -> list[Chunk]:
    title_match = re.search(r"^#\s+(.+)$", raw, re.M)
    title = title_match.group(1).strip() if title_match else doc
    chunks: list[Chunk] = []
    for match in re.finditer(r"^##\s+(\d+)\.\s+(.+?)\n(.*?)(?=^##\s|\Z)", raw, re.M | re.S):
        number, heading, body = match.group(1), match.group(2).strip(), match.group(3).strip()
        chunks.append(Chunk(id=f"{doc}#{number}", doc=doc, doc_title=title, heading=heading, text=body))
    return chunks


@lru_cache(maxsize=1)
def load_chunks() -> tuple[Chunk, ...]:
    chunks: list[Chunk] = []
    for path in sorted((DATA_DIR / "policies").glob("*.md")):
        chunks.extend(_chunk_markdown(path.stem, path.read_text(encoding="utf-8")))
    return tuple(chunks)


def chunk_by_id(chunk_id: str) -> Chunk | None:
    return next((c for c in load_chunks() if c.id == chunk_id), None)


@lru_cache(maxsize=1)
def load_accounts() -> tuple[Account, ...]:
    with open(DATA_DIR / "ledger" / "trial_balance.csv", newline="", encoding="utf-8") as f:
        return tuple(
            Account(
                code=row["account"],
                name=row["name"],
                category=row["category"],
                actual=float(row["actual_2026_11"]),
                prior=float(row["actual_2026_10"]),
                budget=float(row["budget_2026_11"]),
            )
            for row in csv.DictReader(f)
        )


def account_by_code(code: str) -> Account | None:
    return next((a for a in load_accounts() if a.code == code), None)


@lru_cache(maxsize=1)
def load_drivers() -> tuple[Driver, ...]:
    with open(DATA_DIR / "ledger" / "drivers.csv", newline="", encoding="utf-8") as f:
        return tuple(
            Driver(account=r["account"], basis=r["basis"], explanation=r["explanation"], source=r["source"])
            for r in csv.DictReader(f)
        )


def driver_for(code: str, basis: str) -> Driver | None:
    return next((d for d in load_drivers() if d.account == code and d.basis == basis), None)


@lru_cache(maxsize=1)
def load_materiality() -> dict:
    return json.loads((DATA_DIR / "config" / "materiality.json").read_text(encoding="utf-8"))
