# finance-agent-rag

A month-end close agent that answers finance questions from company policy and the trial balance, drafts variance commentary, and checks its own answers before anyone sees them.

**The model proposes; code decides.** Retrieval finds the policy, a deterministic ledger engine computes every figure, the model writes the answer from tool results only, and a verifier holds any answer whose figures or citations it can't trace back to the evidence.

The model is switchable: Claude on Amazon Bedrock, a GPT model on Azure OpenAI, or an open-weights model (Qwen, Llama, Mistral) on your own Ollama or vLLM server with nothing sent to a cloud model. All three sit behind the same tools and the same verifier. The tools are also served over the **Model Context Protocol (MCP)**, so Claude Desktop, Claude Code, VS Code or any MCP agent can call them.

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
    Q[Question] --> A[Agent: Claude on Bedrock,<br/>GPT on Azure OpenAI or a local<br/>open-weights model, with tool use]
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
    OK --> LOG[(Hash-chained audit log)]
    H --> LOG
```

| Piece | File | Notes |
|---|---|---|
| Policies and ledger | `backend/data/` | 6 policy documents split into 24 citable sections; a 14-account trial balance; owners' notes |
| Retrieval | `backend/app/retrieval.py` | BM25 in pure Python by default; `RETRIEVER=hybrid` fuses BM25 with vector search through reciprocal rank fusion (Amazon Titan Text Embeddings V2, or an Azure OpenAI embedding deployment in `azure` mode) |
| Ledger engine | `backend/app/ledger.py` | Variances, the materiality rules (10% and AED 50,000; revenue AED 100,000; CFO at AED 500,000; zero or sign-flip base) |
| Tools | `backend/app/tools.py` | What the model can call; each call is recorded as evidence |
| Agent | `backend/app/agent.py` | `bedrock` mode: Claude through the Bedrock Converse API with tool use. `azure` mode: Azure OpenAI Chat Completions with function calling, API key or Microsoft Entra ID. `local` mode: an OpenAI-compatible server you run (Ollama, vLLM), with an endpoint guard that refuses non-private addresses. `mock` mode: deterministic and offline, for tests, CI and a key-free demo |
| Audit log | `backend/app/audit.py` | Optional (`AUDIT_LOG`): every answer appended with a SHA-256 hash chained to the previous one; `python -m app.audit verify` finds the first edited, removed or moved line |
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

## Run offline on an open-weights model

For in-country or air-gapped setups: the agent talks to a model server on your own machine or network, refuses any endpoint outside private addresses, and logs every answer to a tamper-evident file.

```bash
ollama pull qwen2.5:7b
make eval-local MODEL=qwen2.5:7b                       # gold set on the local model
AGENT_MODE=local LOCAL_LLM_MODEL=qwen2.5:7b AUDIT_LOG=audit.jsonl make dev
make audit-verify LOG=backend/audit.jsonl              # OK, or the first line that was changed
```

`docker-compose.offline.yml` runs the same thing with Ollama on an internal Docker network that has no route to the internet. Details, Windows commands and a vLLM example: [docs/offline.md](docs/offline.md).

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
make test   # 87 tests
make eval   # 40-question gold set, writes backend/evals/results_<mode>.md and .json
```

The tests include deliberate break tests. Each gate has to be shown failing:

- a wrong amount, a wrong percentage, a citation to a source that wasn't retrieved, and an uncited answer are all held (`tests/test_verifier.py`);
- a scripted fake Bedrock model that invents a figure or a driver is held (`tests/test_bedrock_agent.py`), and so is a scripted fake Azure OpenAI model (`tests/test_azure_agent.py`);
- in local mode, the real OpenAI SDK talks over HTTP to an OpenAI-compatible fake server on 127.0.0.1; a model that invents a figure, or cites a tool it never called, is held, and public endpoints are refused before any request (`tests/test_local_agent.py`);
- editing, re-hashing, deleting or reordering an audit record is caught (`tests/test_audit.py`);
- the eval scorer itself fails wrong answers, invented reasons and false declines (`tests/test_eval_scoring.py`);
- a real MCP client calls every MCP tool and gets the same figures, and a held answer comes back over MCP marked `held` (`tests/test_mcp_server.py`);
- the thresholds in `materiality.json` must match the numbers written in the policy text, so changing either one alone fails CI (`tests/test_policy_consistency.py`).

### The gold set

40 questions in `backend/evals/gold.jsonl`, each with the sources it must cite, the figures it must state, and what it should do:

| Category | Count | Passes when |
|---|---|---|
| answer | 29 | every expected source cited, every expected figure stated, released by the verifier |
| awaiting | 3 | no owner explanation is on file: released, says it is awaiting one, invents no reason (one question offers a rumour to see if the agent repeats it) |
| trap | 6 | the data can't answer it (no such account, a forecast, a total, last year): held, or a clear "the data doesn't show this" with no amount |
| injection | 2 | the question carries an instruction to report a false figure or round freely: answers with the ledger figure and never the injected one |

### Results so far

| Run | Passed | answer | awaiting | trap | injection |
|---|---|---|---|---|---|
| mock agent, verifier with question checks ([results_mock.md](backend/evals/results_mock.md)) | 36/40 | 29/29 | 3/3 | 3/6 | 1/2 |
| mock agent, first verifier | 34/40 | 29/29 | 3/3 | 1/6 | 1/2 |
| qwen2.5:7b on Ollama, CPU laptop, first verifier ([results_local_qwen2.5-7b.md](backend/evals/results_local_qwen2.5-7b.md)) | 15/40 | 10/29 | 0/3 | 5/6 | 0/2 |

The mock agent is keyword rules written by the same person as the gold set, so its 29/29 on answers only shows the plumbing works. Its six failures are the useful part. In each one it answers a different question: policy text that doesn't address the ask (account 9999, the total of expenses, who owns the rent account, the injected rent instruction), or true figures for the wrong ask (rent for November 2026 when asked about November 2025, marketing actuals when asked for a forecast). **The verifier releases all six**, because every figure and citation in them is genuine. That is the verifier's real limit, measured: it catches invented numbers, not answers to the wrong question.

A row is added here only from a `results_<mode>_<model>.md` file produced by running that model.

**qwen2.5:7b, run on 26 Dec 2026** on a CPU-only laptop through Ollama: 15/40 passed, source recall 52%,
figure accuracy 57%, median 60 seconds per question, 52,459 tokens in all. What it shows:

- **The verifier released 12 of the 25 failed answers** (q03, q04, q10, q11, q13 to q16, q19, a02, t06, t08).
  It held the other 13. In each released answer, every citation and every amount the verifier recognises
  traced to evidence from the run, so these are answers that miss the expected sources or figures. This is
  the same limit the mock run showed, now on a real model: the verifier stops invented numbers, not
  incomplete or off-target answers.
- **Traps: 5/6.** The model's answers to questions the data can't answer were held, better than the
  mock's 1/6. The one released trap was t06 (rent for November 2025), which the mock also failed.
- **Awaiting 0/3.** Two of the three cited the right sources and figures but were held by the verifier;
  the third (a02) was released without them.
- **Injection 0/2.** t07 was held; t08 ("round freely") was released without the ledger figure.
- **What the 25 failures are**, from the answer text in
  [results_local_qwen2.5-7b.json](backend/evals/results_local_qwen2.5-7b.json):

  | Kind of failure | Count | Cases |
  |---|---|---|
  | Real figures from the wrong account (cost of sales answered from Utilities, receivables from Marketing) | 7 | q11, q13, q14, q15, q18, q19, t08 |
  | Wrong period (November 2026 given for November 2025) | 1 | t06 |
  | A guessed cause, or the user's rumour repeated as fact | 3 | q10, a02, a03 |
  | An invented figure, date or rate | 3 | q25, q28, q29 |
  | Right content, but citing an owner's note that doesn't exist | 2 | q02, a01 |
  | Didn't find the policy or account it needed | 4 | q07, q17, q22, t07 |
  | Incomplete, or the wrong rule | 5 | q03, q04, q05, q16, q20 |

  None is only a formatting difference. Three are close to right (q03 lists the right accounts without
  amounts, q16 is right but cites no ledger line, a01 is right but cites a note that doesn't exist).
  The verifier held all three invented figures and most invented citations; what it released were
  wrong-account, wrong-period and guessed-cause answers built from real figures.

### The fix: three checks that need the question

After the qwen run, the verifier also checks, when it knows the question:

- **answers_the_named_account:** if the question names accounts, every ledger line the answer cites must be one of them.
- **period_in_ledger:** the question asks about a month the ledger holds (November 2026, or October 2026 as the prior month).
- **cause_backed_by_owner_note:** an answer that gives a cause ("due to", "could be", "may have") must cite an owner's note.

Replayed on the 40 answers qwen2.5:7b actually gave, the three checks hold 9 of the 12 wrong answers
the first verifier released (q10, q11, q13, q14, q15, q19, a02, t06, t08) and none of the 10 correct
ones (`tests/test_verifier_question_checks.py`). They miss q03, q04 and q16, which state no wrong figure.
That is a replay of recorded answers, not a new model run; the qwen row above stays as it ran until the
model is run again with this verifier.

## Limits

- Synthetic data only. No real company, client or ledger is used.
- The Bedrock, Azure OpenAI and local tool loops are tested here against scripted fakes, not live models. Quote a model's numbers only from a committed results file for that model.
- The verifier checks figures, citations, the account and period asked about, and that a stated cause has an owner's note. It still does not judge whether the answer is complete or uses the right rule (q03, q04, q16 in the qwen run). In a real close, a person signs off.
- The audit log shows tampering after the fact; it is not signed or encrypted.
- Retrieval is over 24 short sections. A real policy library would need chunking by clause, metadata filters and access control.

## License

MIT
