# finance-agent-rag

A month-end close agent that answers finance questions from company policy and the trial balance, drafts variance commentary, and checks its own answers before anyone sees them.

**The model proposes; code decides.** Retrieval finds the policy, a deterministic ledger engine computes every figure, the model writes the answer from tool results only, and a verifier holds any answer whose figures or citations it can't trace back to the evidence.

The model is switchable: Claude on Amazon Bedrock or a GPT model on Azure OpenAI, behind the same tools and the same verifier. The tools are also served over the **Model Context Protocol (MCP)**, so Claude Desktop, Claude Code, VS Code or any MCP agent can call them.

Everything here runs on a synthetic company (Meridian Trading FZE, November 2026 close). It is a demo, not a production system or accounting advice.

| Ask the agent | Variance review | Gate test |
|---|---|---|
| ![Ask](docs/ask.png) | ![Variance review](docs/variance-review.png) | ![Gate test](docs/gate-test.png) |

## What it does

- **Answers close questions with citations.** "Why is rent up this month?" returns the balances, the variance against the prior month and budget, the materiality decision, and the account owner's explanation. Every statement cites a policy section (`materiality#2`), a ledger line (`ledger:6100`) or an owner's note (`driver:6100`).
- **Runs the working-day-4 variance review.** It tests all 14 accounts against both bases (28 lines), applies the materiality policy, flags CFO escalations, and drafts commentary for the 9 lines that must be explained. When no owner has explained a variance, it says the line is awaiting an explanation. It never invents a business reason.
- **Fails closed.** An answer is released only when it cites at least one source, every citation points to evidence retrieved or computed in this run, and every amount and percentage matches the ledger or the cited policy. The **Test the gate** button changes one figure before the checks run, so you can watch the answer get held.

## How it works

```mermaid
flowchart LR
    Q[Question] --> A[Agent: Claude on Bedrock or<br/>GPT on Azure OpenAI, with tool use]
    M[MCP client] -->|MCP tools| A
    A -->|search_policies| R[Retrieval<br/>BM25, optional Titan embeddings]
    A -->|get_variance / list_material_variances| L[Ledger engine<br/>deterministic, policy-driven]
    R --> E[(Evidence for this run)]
    L --> E
    A --> D[Draft answer with citations]
    D --> V{Verifier}
    E --> V
    V -->|all checks pass| OK[Released]
    V -->|any check fails| H[Held for review, with reasons]
```

| Piece | File | Notes |
|---|---|---|
| Policies and ledger | `backend/data/` | 6 policy documents split into 24 citable sections; a 14-account trial balance; owners' notes |
| Retrieval | `backend/app/retrieval.py` | BM25 in pure Python by default; `RETRIEVER=hybrid` fuses BM25 with vector search through reciprocal rank fusion (Amazon Titan Text Embeddings V2, or an Azure OpenAI embedding deployment in `azure` mode) |
| Ledger engine | `backend/app/ledger.py` | Variances, the materiality rules (10% and AED 50,000; revenue AED 100,000; CFO at AED 500,000; zero or sign-flip base) |
| Tools | `backend/app/tools.py` | What the model can call; each call is recorded as evidence |
| Agent | `backend/app/agent.py` | `bedrock` mode: Claude through the Bedrock Converse API with tool use. `azure` mode: Azure OpenAI Chat Completions with function calling, API key or Microsoft Entra ID. `mock` mode: deterministic and offline, for tests, CI and a key-free demo |
| MCP server | `backend/app/mcp_server.py` | The same tools over MCP (stdio or Streamable HTTP), plus `ask_close_agent`, which returns an answer only with the verifier's status |
| Verifier | `backend/app/verifier.py` | Citation and figure checks; status `verified` or `held` |
| API | `backend/app/api.py` | FastAPI; `backend/app/lambda_handler.py` wraps it for Lambda with Mangum |
| UI | `frontend/` | React + TypeScript (Vite): ask, evidence panel with clickable citations, variance review, policies |

## Run it locally (no AWS needed)

```bash
make install          # Python deps + npm ci
make ui               # build the TypeScript UI
make dev              # http://localhost:8000 serves the API and the UI
```

For front-end work, run `npm run dev` in `frontend/` (it proxies `/api` to port 8000).

## Use Claude on Amazon Bedrock

1. In the Bedrock console, enable access to a Claude model in your region and copy its model ID or cross-region inference-profile ID.
2. Run with AWS credentials that allow `bedrock:InvokeModel`:

```bash
export AGENT_MODE=bedrock
export BEDROCK_MODEL_ID=<the ID you copied>
export AWS_REGION=us-east-1          # or the region where you enabled the model
export RETRIEVER=hybrid              # optional: adds Titan embeddings
make dev
```

## Use Azure OpenAI

1. Create an Azure OpenAI resource and deploy a chat model that supports function calling (step by step in [docs/deploy-azure.md](docs/deploy-azure.md)).
2. Run:

```bash
pip install -r backend/requirements-azure.txt
export AGENT_MODE=azure
export AZURE_OPENAI_ENDPOINT=https://<your-resource>.openai.azure.com/
export AZURE_OPENAI_DEPLOYMENT=<your deployment name>
# Either an API key, or nothing to sign in with Microsoft Entra ID (az login, or a managed identity in Azure):
export AZURE_OPENAI_API_KEY=<key>                      # optional
export RETRIEVER=hybrid AZURE_OPENAI_EMBEDDING_DEPLOYMENT=<embedding deployment>   # optional
make dev
```

For a reasoning model (o-series, gpt-5), also set `AZURE_OPENAI_TEMPERATURE=none`, since those accept only their default temperature.

## MCP server

The agent's tools are also an MCP server, so any MCP client can use them:

| Tool | What it returns |
|---|---|
| `search_policies` | Policy sections with citable ids |
| `find_accounts` | Trial-balance accounts matching a name or code |
| `get_variance` | Balances, variance, materiality decision, CFO flag, owner's note |
| `list_material_variances` | Every variance that must be explained |
| `ask_close_agent` | The agent's answer **with** the verifier's status (`verified` or `held`) and checks |
| `run_variance_review` | The working-day-4 review with verified commentary |

Policy sections are also MCP resources (`policy://index`, `policy://materiality/2`). Every tool is marked read-only.

```bash
make mcp        # stdio
make mcp-http   # Streamable HTTP on http://127.0.0.1:8001/mcp
```

Claude Desktop (`claude_desktop_config.json`), with the path to your clone:

```json
{
  "mcpServers": {
    "finance-agent-rag": {
      "command": "python",
      "args": ["-m", "app.mcp_server"],
      "cwd": "/path/to/finance-agent-rag/backend"
    }
  }
}
```

Claude Code: `claude mcp add finance-agent-rag -- python -m app.mcp_server` from `backend/`.

`ask_close_agent` uses whichever `AGENT_MODE` the server was started with, so an MCP client can get answers written by Claude on Bedrock, GPT on Azure, or the offline mock, all checked by the same verifier.

## Deploy to Azure Container Apps

See [docs/deploy-azure.md](docs/deploy-azure.md): Azure OpenAI with a model deployment capped by capacity, the `Dockerfile` built and run in Azure Container Apps, keyless access through a managed identity, scale to zero, and one command to remove it all.

## Deploy to AWS Lambda

```bash
make deploy   # builds the UI, packages it with the API, runs sam build + sam deploy --guided
```

`template.yaml` creates one arm64 Lambda with a Function URL that serves both the UI and the API, with reserved concurrency of 2. It defaults to `mock` mode. If you switch to `bedrock` mode, set `UrlAuth=AWS_IAM` unless you accept that anyone with the URL can spend model tokens.

## Tests and evals

```bash
make test   # 50 tests
make eval   # gold set, writes backend/evals/results_<mode>.md
```

The tests include deliberate break tests. Each gate has to be shown failing:

- a wrong amount, a wrong percentage, a citation to a source that wasn't retrieved, and an uncited answer are all held (`tests/test_verifier.py`);
- a scripted fake Bedrock model that invents a figure or a driver is held (`tests/test_bedrock_agent.py`), and so is a scripted fake Azure OpenAI model (`tests/test_azure_agent.py`, which also runs the real OpenAI SDK against a local fake endpoint to pin the request);
- a real MCP client calls every MCP tool and gets the same figures, and a held answer comes back over MCP marked `held` (`tests/test_mcp_server.py`);
- the thresholds in `materiality.json` must match the numbers written in the policy text, so changing either one alone fails CI (`tests/test_policy_consistency.py`).

Mock-mode eval on 12 gold questions: 100% source recall, 100% figure accuracy, 12/12 released. **Read that number with care.** The gold set and the mock agent were written by the same person, so it shows the plumbing works, not that the agent generalises. The meaningful run is `AGENT_MODE=bedrock make eval` on questions the agent hasn't seen.

## Limits

- Synthetic data only. No real company, client or ledger is used.
- The Bedrock and Azure OpenAI tool loops are unit-tested here against scripted fake clients. Run each against your own account and commit `results_bedrock.md` or `results_azure.md` before quoting live numbers.
- The verifier checks figures and citations. It does not judge whether the reasoning is good: a correct number attached to the wrong conclusion can still pass. In a real close, a person signs off.
- Retrieval is over 24 short sections. A real policy library would need chunking by clause, metadata filters and access control.

## License

MIT
