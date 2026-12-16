# finance-agent-rag

A month-end close agent that answers finance questions from company policy and the trial balance, drafts variance commentary, and checks its own answers before anyone sees them.

**The model proposes; code decides.** Retrieval finds the policy, a deterministic ledger engine computes every figure, Claude (on Amazon Bedrock) writes the answer from tool results only, and a verifier holds any answer whose figures or citations it can't trace back to the evidence.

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
    Q[Question] --> A[Agent: Claude on Bedrock<br/>Converse API + tool use]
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
| Retrieval | `backend/app/retrieval.py` | BM25 in pure Python by default; `RETRIEVER=hybrid` fuses BM25 with Amazon Titan Text Embeddings V2 through reciprocal rank fusion |
| Ledger engine | `backend/app/ledger.py` | Variances, the materiality rules (10% and AED 50,000; revenue AED 100,000; CFO at AED 500,000; zero or sign-flip base) |
| Tools | `backend/app/tools.py` | What the model can call; each call is recorded as evidence |
| Agent | `backend/app/agent.py` | `bedrock` mode: Claude through the Bedrock Converse API with tool use. `mock` mode: deterministic and offline, for tests, CI and a key-free demo |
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

## Deploy to AWS Lambda

```bash
make deploy   # builds the UI, packages it with the API, runs sam build + sam deploy --guided
```

`template.yaml` creates one arm64 Lambda with a Function URL that serves both the UI and the API, with reserved concurrency of 2. It defaults to `mock` mode. If you switch to `bedrock` mode, set `UrlAuth=AWS_IAM` unless you accept that anyone with the URL can spend model tokens.

## Tests and evals

```bash
make test   # 33 tests
make eval   # gold set, writes backend/evals/results_<mode>.md
```

The tests include deliberate break tests. Each gate has to be shown failing:

- a wrong amount, a wrong percentage, a citation to a source that wasn't retrieved, and an uncited answer are all held (`tests/test_verifier.py`);
- a scripted fake Bedrock model that invents a figure or a driver is held (`tests/test_bedrock_agent.py`);
- the thresholds in `materiality.json` must match the numbers written in the policy text, so changing either one alone fails CI (`tests/test_policy_consistency.py`).

Mock-mode eval on 12 gold questions: 100% source recall, 100% figure accuracy, 12/12 released. **Read that number with care.** The gold set and the mock agent were written by the same person, so it shows the plumbing works, not that the agent generalises. The meaningful run is `AGENT_MODE=bedrock make eval` on questions the agent hasn't seen.

## Limits

- Synthetic data only. No real company, client or ledger is used.
- The Bedrock tool loop is unit-tested here against a scripted fake client. Run it against your own Bedrock account and commit `results_bedrock.md` before quoting live numbers.
- The verifier checks figures and citations. It does not judge whether the reasoning is good: a correct number attached to the wrong conclusion can still pass. In a real close, a person signs off.
- Retrieval is over 24 short sections. A real policy library would need chunking by clause, metadata filters and access control.

## License

MIT
