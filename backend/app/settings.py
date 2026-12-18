"""Runtime settings, all from environment variables."""

from __future__ import annotations

import os


def mode() -> str:
    """'mock' (default; deterministic, no cloud), 'bedrock' (Claude on Amazon Bedrock) or 'azure' (Azure OpenAI)."""
    return os.getenv("AGENT_MODE", "mock").strip().lower()


def retriever() -> str:
    """'bm25' (default) or 'hybrid' (BM25 + embeddings: Titan on Bedrock, or Azure OpenAI in azure mode)."""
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


# ------------------------------------------------------------- Azure OpenAI


def azure_endpoint() -> str:
    """Your Azure OpenAI resource endpoint, e.g. https://my-resource.openai.azure.com/"""
    endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "").strip()
    if not endpoint:
        raise RuntimeError("Set AZURE_OPENAI_ENDPOINT to your Azure OpenAI resource endpoint, e.g. https://my-resource.openai.azure.com/")
    return endpoint


def azure_deployment() -> str:
    """The name you gave the chat model deployment in Azure AI Foundry (not the model name itself)."""
    name = os.getenv("AZURE_OPENAI_DEPLOYMENT", "").strip()
    if not name:
        raise RuntimeError("Set AZURE_OPENAI_DEPLOYMENT to the name of a chat model deployment (e.g. a gpt-4.1-mini deployment).")
    return name


def azure_api_version() -> str:
    return os.getenv("AZURE_OPENAI_API_VERSION", "2024-10-21")


def azure_temperature() -> float | None:
    """0 by default, for repeatable answers. Set AZURE_OPENAI_TEMPERATURE=none for reasoning models (o-series, gpt-5),
    which accept only their default temperature."""
    raw = os.getenv("AZURE_OPENAI_TEMPERATURE", "0").strip().lower()
    return None if raw in ("", "none", "default") else float(raw)


def azure_api_key() -> str | None:
    """API key auth. Leave unset to sign in with Microsoft Entra ID (DefaultAzureCredential) instead."""
    return os.getenv("AZURE_OPENAI_API_KEY", "").strip() or None


def azure_embedding_deployment() -> str:
    """Embedding deployment used when RETRIEVER=hybrid in azure mode, e.g. a text-embedding-3-small deployment."""
    name = os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "").strip()
    if not name:
        raise RuntimeError("Set AZURE_OPENAI_EMBEDDING_DEPLOYMENT to use RETRIEVER=hybrid in azure mode.")
    return name
