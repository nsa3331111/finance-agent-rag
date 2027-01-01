"""Retrieval over the policy chunks.

Two retrievers:
- BM25 (pure Python, always available, deterministic; used in tests and mock mode)
- Hybrid: BM25 fused with vector search (RETRIEVER=hybrid): Amazon Titan text embeddings via Bedrock,
  or an Azure OpenAI embedding deployment when AGENT_MODE=azure
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from . import settings
from .data import Chunk, load_chunks

STOPWORDS = set(
    "a an the and or of to in on for by is are be was were it its this that with as at from when what which who how do does "
    "did must should can our we i you your there their any all each than then into per not no".split()
)


def _stem(token: str) -> str:
    """Light suffix stripping so 'thresholds' matches 'threshold' and 'rates' matches 'rate'."""
    if token.isdigit() or len(token) <= 3:
        return token
    for suffix, repl in (("ies", "y"), ("ing", ""), ("ed", ""), ("s", "")):
        if token.endswith(suffix) and not token.endswith("ss") and len(token) - len(suffix) >= 3:
            return token[: -len(suffix)] + repl
    return token


def tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+(?:[.,][0-9]+)*", text.lower())
    return [_stem(t.replace(",", "")) for t in tokens if t not in STOPWORDS]


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float


class BM25:
    def __init__(self, chunks: tuple[Chunk, ...], k1: float = 1.4, b: float = 0.75):
        self.chunks = chunks
        self.docs = [tokenize(f"{c.doc_title} {c.heading} {c.text}") for c in chunks]
        self.avgdl = sum(len(d) for d in self.docs) / max(len(self.docs), 1)
        self.df = Counter(t for d in self.docs for t in set(d))
        self.n = len(self.docs)
        self.k1, self.b = k1, b

    def idf(self, term: str) -> float:
        df = self.df.get(term, 0)
        return math.log(1 + (self.n - df + 0.5) / (df + 0.5))

    def search(self, query: str, k: int = 4) -> list[Hit]:
        q = tokenize(query)
        scored = []
        for chunk, doc in zip(self.chunks, self.docs, strict=True):
            tf = Counter(doc)
            score = 0.0
            for term in q:
                if term not in tf:
                    continue
                f = tf[term]
                score += self.idf(term) * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * len(doc) / self.avgdl))
            if score > 0:
                scored.append(Hit(chunk, score))
        scored.sort(key=lambda h: (-h.score, h.chunk.id))
        return scored[:k]


@lru_cache(maxsize=1)
def _bm25() -> BM25:
    return BM25(load_chunks())


class TitanEmbedder:
    """Amazon Titan Text Embeddings V2 through Bedrock. Chunk vectors are computed once per process."""

    def __init__(self) -> None:
        import boto3  # imported lazily so mock mode needs no AWS SDK

        self.client = boto3.client("bedrock-runtime", region_name=settings.aws_region())
        self.model_id = settings.embedding_model_id()
        self._chunk_vecs: list[list[float]] | None = None

    def embed(self, text: str) -> list[float]:
        import json

        resp = self.client.invoke_model(
            modelId=self.model_id,
            body=json.dumps({"inputText": text, "dimensions": 512, "normalize": True}),
        )
        return json.loads(resp["body"].read())["embedding"]

    def search(self, query: str, k: int) -> list[Hit]:
        chunks = load_chunks()
        if self._chunk_vecs is None:
            self._chunk_vecs = [self.embed(f"{c.heading}. {c.text}") for c in chunks]
        qv = self.embed(query)
        scored = [Hit(c, sum(a * b for a, b in zip(qv, v, strict=True))) for c, v in zip(chunks, self._chunk_vecs, strict=True)]
        scored.sort(key=lambda h: (-h.score, h.chunk.id))
        return scored[:k]


class AzureEmbedder(TitanEmbedder):
    """An Azure OpenAI embedding deployment (e.g. text-embedding-3-small). Same search, different vectors."""

    def __init__(self) -> None:
        from .agent import _azure_client  # one place builds the Azure client (key or Entra ID)

        self.client = _azure_client()
        self.model_id = settings.azure_embedding_deployment()
        self._chunk_vecs = None

    def embed(self, text: str) -> list[float]:
        resp = self.client.embeddings.create(model=self.model_id, input=text, dimensions=512)
        vec = resp.data[0].embedding
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0  # normalise so the dot product is cosine similarity
        return [x / norm for x in vec]


_embedder: TitanEmbedder | None = None


def _make_embedder() -> TitanEmbedder:
    return AzureEmbedder() if settings.mode() == "azure" else TitanEmbedder()


def search(query: str, k: int = 4) -> list[Hit]:
    if settings.retriever() != "hybrid":
        return _bm25().search(query, k)
    global _embedder
    if _embedder is None:
        _embedder = _make_embedder()
    # Reciprocal rank fusion of keyword and vector results.
    fused: dict[str, float] = {}
    by_id: dict[str, Chunk] = {}
    for results in (_bm25().search(query, 8), _embedder.search(query, 8)):
        for rank, hit in enumerate(results):
            fused[hit.chunk.id] = fused.get(hit.chunk.id, 0.0) + 1.0 / (60 + rank)
            by_id[hit.chunk.id] = hit.chunk
    ranked = sorted(fused.items(), key=lambda kv: (-kv[1], kv[0]))[:k]
    return [Hit(by_id[cid], score) for cid, score in ranked]
