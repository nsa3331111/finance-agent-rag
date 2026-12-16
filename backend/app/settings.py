"""Runtime settings, all from environment variables."""

from __future__ import annotations

import os


def mode() -> str:
    """'mock' (default; deterministic, no AWS) or 'bedrock' (Claude on Amazon Bedrock)."""
    return os.getenv("AGENT_MODE", "mock").strip().lower()


def retriever() -> str:
    """'bm25' (default) or 'hybrid' (BM25 + Titan embeddings via Bedrock)."""
    return os.getenv("RETRIEVER", "bm25").strip().lower()


def aws_region() -> str:
    return os.getenv("AWS_REGION", "us-east-1")


def bedrock_model_id() -> str:
    """The Claude model ID or inference profile ID enabled in your Bedrock account.

    Copy it from the Bedrock console (Model catalog or Cross-region inference); IDs differ by region.
    """
    model_id = os.getenv("BEDROCK_MODEL_ID", "").strip()
    if not model_id:
        raise RuntimeError("Set BEDROCK_MODEL_ID to a Claude model or inference-profile ID enabled in your Bedrock account.")
    return model_id


def embedding_model_id() -> str:
    return os.getenv("EMBEDDING_MODEL_ID", "amazon.titan-embed-text-v2:0")


def max_agent_turns() -> int:
    return int(os.getenv("MAX_AGENT_TURNS", "6"))
