"""Runtime settings, all from environment variables."""

from __future__ import annotations

import os


def mode() -> str:
    """'mock' (default; deterministic, no cloud), 'bedrock' (Claude on Amazon Bedrock), 'azure' (Azure OpenAI)
    or 'local' (an open-weights model on your own OpenAI-compatible server, e.g. Ollama)."""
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


# ------------------------------------------- local open-weights model (offline)


def local_base_url() -> str:
    """OpenAI-compatible endpoint of a model server you run yourself: Ollama, vLLM or llama.cpp's server.

    Ollama's default is http://localhost:11434/v1; in docker-compose.offline.yml it is http://ollama:11434/v1.
    """
    return os.getenv("LOCAL_LLM_BASE_URL", "http://localhost:11434/v1").strip()


def local_model() -> str:
    """The model name as your server knows it, e.g. qwen2.5:7b-instruct or llama3.1:8b for Ollama."""
    name = os.getenv("LOCAL_LLM_MODEL", "").strip()
    if not name:
        raise RuntimeError("Set LOCAL_LLM_MODEL to a model your local server has pulled, e.g. qwen2.5:7b-instruct.")
    return name


def local_api_key() -> str:
    """Ollama ignores the key; vLLM can be started with --api-key."""
    return os.getenv("LOCAL_LLM_API_KEY", "").strip() or "not-needed"


def allow_remote_llm() -> bool:
    """local mode refuses an endpoint outside localhost and private networks unless this is set to 1."""
    return os.getenv("ALLOW_REMOTE_LLM", "0").strip() == "1"


def audit_log_path() -> str | None:
    """If set, every answer is appended to this hash-chained JSONL file (see app/audit.py)."""
    return os.getenv("AUDIT_LOG", "").strip() or None


def local_timeout() -> float:
    """Seconds to wait for one local model call; CPU-only laptops can take a minute or more."""
    return float(os.getenv("LOCAL_LLM_TIMEOUT", "300"))
