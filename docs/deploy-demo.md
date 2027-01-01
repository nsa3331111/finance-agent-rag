# Put the demo online

The demo runs in `mock` mode: no model, no API keys, no token cost. Questions are answered by the
deterministic mock agent and checked by the real verifier, guard, tracing and rate limit. Three ways to
host it, cheapest first. None of them is set up yet; each needs an account and a click or a command from
the account owner.

| | Render (free plan) | AWS Lambda (`template.yaml`) | Azure Container Apps |
|---|---|---|---|
| Cost | Free plan: 0.1 CPU, 512 MB, 750 instance hours a month per workspace (Render's docs, Dec 2026) | Per request; a demo's traffic is usually inside Lambda's free allowance (check your account's free tier) | Consumption plan; scale to zero |
| Cold start | Sleeps after 15 minutes idle; the first visit wakes it | About a second | A few seconds from zero |
| Setup | Dashboard: New > Blueprint > this repo | `make deploy` (AWS SAM CLI) | [deploy-azure.md](deploy-azure.md) |
| Rate limit | `RATE_LIMIT_PER_MIN=10`, real client address from `X-Forwarded-For` | Reserved concurrency 2, plus the in-app limit | In-app limit |

## Render

1. Sign in at render.com with GitHub and allow it to read this repository.
2. New > Blueprint, pick `finance-agent-rag`. Render reads [`render.yaml`](../render.yaml): one Docker web
   service on the free plan in Frankfurt, health check `/api/health`, mock mode.
3. Deploy Blueprint. The URL is `https://finance-agent-rag-demo.onrender.com` or similar, shown on the
   service page. Put it at the top of the README and on LinkedIn.

`autoDeployTrigger: checksPass` redeploys after each push to `main` whose CI passes. Render's docs
didn't say whether a card is required for a Blueprint that has only free resources; the sign-up page will.

## AWS ECS Fargate (Terraform)

A load-balanced container with least-privilege IAM, about $45 a month: [deploy-aws.md](deploy-aws.md).

## AWS Lambda

```bash
make deploy        # builds the UI, then sam build + sam deploy --guided; keep AgentMode=mock, UrlAuth=NONE
```

The stack is one arm64 function with a Function URL and reserved concurrency 2. `sam delete` removes it.

## A custom address

If nevtos.com's DNS is on Cloudflare, a CNAME such as `demo.nevtos.com` pointing at the Render address
(and the same domain added under the service's Custom Domains in Render) gives a cleaner link. That is a
DNS change on a live domain, so it's yours to make.

## Before you share the link

- Open it once to wake it; the free plan's first load after a sleep is slow.
- Click **Test the gate** and ask the injection example; both should show what the README describes.
- The data is synthetic. Keep `AGENT_MODE=mock` on a public link: any other mode spends model tokens for
  anyone who finds the URL.
