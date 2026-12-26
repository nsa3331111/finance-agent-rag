# Run it offline on an open-weights model

`AGENT_MODE=local` points the agent at a model server you run yourself: Ollama, vLLM or llama.cpp's
server, through the OpenAI-compatible Chat Completions API with function calling. The tools, the verifier
and the eval are the same as in Bedrock and Azure mode. Nothing is sent to a cloud model.

What makes it a sovereign setup rather than just a different provider:

- **Endpoint guard.** Local mode refuses a model endpoint that is not localhost, a private address
  (10/8, 172.16/12, 192.168/16) or a bare service name such as `ollama`. Sending prompts elsewhere needs
  `ALLOW_REMOTE_LLM=1`, set on purpose. Tested in `backend/tests/test_local_agent.py`.
- **Tamper-evident audit log.** With `AUDIT_LOG=/path/audit.jsonl`, every answer is appended with the
  question, the answer, the verifier's verdict, the tools called, the mode and model, and a SHA-256 hash
  chained to the previous record. `python -m app.audit verify audit.jsonl` reports the first line that was
  edited, removed or moved. Tested in `backend/tests/test_audit.py`. It proves the log wasn't changed
  afterwards; it does not prove who wrote it, and it is not encrypted.
- **Pinned model.** The model name is recorded in every audit record and in every eval results file.
- **No internet for the model server** in `docker-compose.offline.yml`: Ollama sits on an internal
  Docker network.

## On a laptop with Ollama (the quickest path)

1. Install Ollama from ollama.com and start it.
2. Pull a model that supports tool calling. 16 GB RAM: `ollama pull qwen2.5:7b` (about 4.7 GB).
   8 GB RAM: `ollama pull qwen2.5:3b`. Others that call tools: `llama3.1:8b`, `mistral-nemo`.
3. From the repo:

```bash
pip install -r backend/requirements-dev.txt
cd backend
AGENT_MODE=local LOCAL_LLM_MODEL=qwen2.5:7b python -m evals.run_eval
```

Windows PowerShell:

```powershell
pip install -r backend/requirements-dev.txt
cd backend
$env:AGENT_MODE="local"; $env:LOCAL_LLM_MODEL="qwen2.5:7b"; python -m evals.run_eval
```

This writes `backend/evals/results_local_qwen2.5-7b.md` and `.json`. On CPU only, expect tens of seconds
per question; set `LOCAL_LLM_TIMEOUT=600` if calls time out.

To use the UI instead: `make ui`, then `AGENT_MODE=local LOCAL_LLM_MODEL=qwen2.5:7b AUDIT_LOG=audit.jsonl make dev`.

## With Docker Compose

```bash
docker compose -f docker-compose.offline.yml --profile pull run --rm pull     # once, needs internet
docker compose -f docker-compose.offline.yml up --build                       # then offline
```

Set `LOCAL_LLM_MODEL` before both commands to use another model. The compose file was checked with
`docker compose config`; Ollama inside Docker on a laptop has no GPU unless you add one, so the native
Ollama path above is faster.

## vLLM on a GPU server

```bash
vllm serve Qwen/Qwen2.5-7B-Instruct --enable-auto-tool-choice --tool-call-parser hermes --port 8000
AGENT_MODE=local LOCAL_LLM_BASE_URL=http://10.0.0.5:8000/v1 LOCAL_LLM_MODEL=Qwen/Qwen2.5-7B-Instruct make eval
```

## What is and isn't tested here

Tested in CI: the tool loop over real HTTP with the real OpenAI SDK against an OpenAI-compatible fake
server on 127.0.0.1, the endpoint guard, held answers when a local model invents a figure or cites a tool
it never called, and the audit chain. Not tested in CI: a real open-weights model. Its scores are whatever
`results_local_*.md` says once someone runs it, and none are quoted until that file is committed.
