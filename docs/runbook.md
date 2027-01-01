# Runbook: finance-agent-rag on AWS ECS

For the stack in `infra/aws`. Names below use the default prefix `finance-agent-rag` and region `eu-central-1`.
The same steps apply to the Render demo, where the logs and the "Manual deploy > rollback" button are on the service page.

## First five minutes

1. **Is it down, slow or wrong?** `curl -s https://<url>/api/health` returns `{"ok":true,...}` with the mode and
   settings. No answer = down. An answer but slow or held replies = degraded. Wrong figures = stop and read "Wrong answers".
2. **What changed?** The last deploy (`aws ecs describe-services --cluster finance-agent-rag --services finance-agent-rag
   --query 'services[0].deployments'`), the last merged pull request, and any change to Bedrock model access.
3. **Tell people** what you see and when you will update them, before you start fixing.

## Logs and signals

- App logs: CloudWatch log group `/ecs/finance-agent-rag` (`aws logs tail /ecs/finance-agent-rag --follow`). Each answer
  logs one JSON trace line with its trace ID, duration and span count; question text is not logged. The guard, tool,
  model and verifier steps of each trace go to an OpenTelemetry collector if `OTEL_EXPORTER_OTLP_ENDPOINT` is set and the SDK is installed
  (`backend/requirements-otel.txt`; the image leaves it out, so add it to the image first).
- Load balancer: target group health in the EC2 console; `HTTPCode_Target_5XX_Count` and `TargetResponseTime` in CloudWatch.
- Network: VPC flow logs in `/vpc/finance-agent-rag/flow`.
- Container Insights on the cluster shows CPU and memory per task.

## Common failures

| What you see | Likely cause | What to do |
|---|---|---|
| New release never turns healthy, service rolls back | Image fails its health check (bad config, missing env var) | The circuit breaker already rolled back. Read the stopped task's reason (`aws ecs describe-tasks`) and the log group, fix, push a new tag |
| `CannotPullContainerError` | Tag not in ECR (tags are immutable, so a typo never matches) or the task can't reach ECR | Check `image_tag` against `aws ecr list-images`; check the task SG still allows 443 out |
| 503 from the load balancer | No healthy targets | `aws ecs describe-services` events; scale `desired_count` back up if it was set to 0 |
| Many 429s | The per-client rate limit (`RATE_LIMIT_PER_MIN`) | Expected under abuse. If real users share one address (office NAT), raise the limit. It is per task |
| Answers all come back "held" | Model change or a retrieval problem; the verifier is doing its job | Don't loosen the verifier. Run `make eval` in the same mode and compare with the last results file |
| `AccessDeniedException` from Bedrock | Model ARN not in `bedrock_model_arns`, or model access not granted in the account | Add the exact ARN (for inference profiles, also the foundation-model ARN per region) and apply |
| `ThrottlingException` from Bedrock | Account quota | Lower traffic with the rate limit, request a quota increase, or switch to mock mode while waiting |

## Wrong answers (figures or citations)

Treat a wrong figure that was released as a Sev-1 for this app: it is what the verifier exists to stop.

1. Switch to mock mode at once if the model is the suspect: `terraform apply -var agent_mode=mock` (no model calls, the
   deterministic agent answers).
2. Find the trace line for the answer and keep it.
3. Add the question and the right answer to the gold set, make the verifier hold it, then release.

## Roll back

Tags are immutable, so the previous tag is exactly the previous build:

```bash
terraform apply -var image_tag=<previous tag>
```

Or, without Terraform, point the service at the previous task definition revision:
`aws ecs update-service --cluster finance-agent-rag --service finance-agent-rag --task-definition finance-agent-rag:<revision>`.

## Suspected key leak or abuse

The stack has no long-lived keys: the app uses its task role. If the load balancer is being abused, narrow
`allowed_cidrs`, lower `rate_limit_per_min`, or set `desired_count = 0` to take the service offline, then review the flow logs.

## After the incident

Write down what happened, when it was noticed, what fixed it, and the test or check that would have caught it. Add that
test before closing.
