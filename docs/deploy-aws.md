# Deploy to AWS (ECS Fargate, Terraform)

Step by step, on your own AWS account, from AWS CloudShell or your laptop. It uses the Terraform in
[`infra/aws`](../infra/aws): one Fargate task behind an Application Load Balancer, with an ECR repository,
least-privilege IAM, CloudWatch logs and VPC flow logs.

Start in **mock mode** (no model, no token cost), check it works, then switch to **Claude on Bedrock** if you want.
The whole run takes about 20-30 minutes. It creates resources that cost money by the hour until you destroy them:
about **$45 a month** in Frankfurt, see [Cost](#cost).

Contents: [0 Before you start](#0-before-you-start) · [1 Tools](#1-tools) · [2 Sign in and IAM](#2-sign-in-and-which-iam-identity-to-use) ·
[3 Settings](#3-settings) · [4 ECR and the image](#4-create-the-ecr-repository-and-push-the-image) · [5 Deploy](#5-plan-and-apply) ·
[6 Check it](#6-check-the-live-url) · [7 Bedrock](#7-switch-to-claude-on-bedrock-optional) · [8 Secrets and state](#8-secrets-and-terraform-state) ·
[Cost](#cost) · [9 Release a new version](#9-release-a-new-version) · [10 Destroy](#10-destroy)

## 0. Before you start

- The AWS account is active and has a payment method (Billing and Cost Management > Account).
- Set a budget alert first: Billing and Cost Management > Budgets > Create budget > "Monthly cost budget", for example $50,
  with your email. It takes two minutes and catches a forgotten stack.
- Pick one region and use it everywhere. This guide uses `eu-central-1` (Frankfurt), the stack's default. Bedrock mode needs
  a region where the Claude model you want is offered.

## 1. Tools

| | CloudShell | Laptop |
|---|---|---|
| AWS CLI v2, git, Docker | preinstalled (Docker depends on the region; check "Supported AWS Regions for AWS CloudShell") | install them |
| Terraform 1.9 or newer | install into `$HOME` (below) | [install](https://developer.hashicorp.com/terraform/install) |
| Where the state file lives | `$HOME`, which CloudShell deletes after 120 days without a session; copy it off (step 8) | on your disk |
| Limits | 1 vCPU, 2 GiB, 1 GB persistent `$HOME`, limited Docker disk; session ends after 20-30 idle minutes | none that matter |

Either works. The laptop is simpler for keeping the state file; CloudShell needs no local setup and no keys.

**Terraform in CloudShell.** Packages installed with `dnf` vanish when the session ends, so put the binary in `$HOME/bin`,
and keep Terraform's provider download (about 700 MB unzipped) out of the 1 GB `$HOME`:

```bash
TF_VERSION=1.9.8
mkdir -p ~/bin && cd /tmp
curl -fsSLO https://releases.hashicorp.com/terraform/${TF_VERSION}/terraform_${TF_VERSION}_linux_amd64.zip
curl -fsSLO https://releases.hashicorp.com/terraform/${TF_VERSION}/terraform_${TF_VERSION}_SHA256SUMS
sha256sum --check --ignore-missing terraform_${TF_VERSION}_SHA256SUMS      # must print: OK
unzip -o terraform_${TF_VERSION}_linux_amd64.zip terraform -d ~/bin
grep -q 'HOME/bin' ~/.bashrc || echo 'export PATH="$HOME/bin:$PATH"' >> ~/.bashrc
grep -q TF_DATA_DIR ~/.bashrc || echo 'export TF_DATA_DIR=/tmp/tf-data' >> ~/.bashrc   # providers outside $HOME; re-run terraform init each session
source ~/.bashrc && terraform version
```

## 2. Sign in, and which IAM identity to use

**No access keys.** In CloudShell you are already signed in as your console identity. On a laptop use IAM Identity Center
(SSO) so the CLI gets short-lived credentials:

```bash
aws configure sso --profile far          # once: your SSO start URL, region, account and permission set
aws sso login --profile far              # each day
export AWS_PROFILE=far
```

**Which identity.** Two options:

1. **Quickest, personal account:** your administrator role. Fine for a demo in an account that holds nothing else.
2. **Least privilege (recommended, and the one to describe in an interview):** a role or Identity Center permission set with
   [`infra/aws/deployer-policy.json`](../infra/aws/deployer-policy.json). It can only create and delete this stack: IAM roles
   named `finance-agent-rag-*` (and hand them only to ECS tasks and flow logs), this one ECR repository, this stack's log
   groups, and network, load-balancer and ECS resources in one region. Fill in your account and region, then attach it:

   ```bash
   REGION=eu-central-1
   ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
   sed "s/REGION/${REGION}/g; s/ACCOUNT_ID/${ACCOUNT_ID}/g" infra/aws/deployer-policy.json > /tmp/far-deployer.json
   aws iam create-policy --policy-name finance-agent-rag-deployer --policy-document file:///tmp/far-deployer.json
   ```

   Then add that customer managed policy to a permission set (IAM Identity Center > Permission sets) or to a role you
   sign in to. Run the `create-policy` step as an administrator; after that, deploy as the new identity.
   Keep the default `name = "finance-agent-rag"`: the policy is scoped to that prefix.

Check who you are before anything else:

```bash
aws sts get-caller-identity
```

## 3. Settings

```bash
git clone https://github.com/nsa3331111/finance-agent-rag
cd finance-agent-rag/infra/aws
export AWS_REGION=eu-central-1
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
TAG=$(git rev-parse --short HEAD)        # image tag = commit; tags are immutable, so every release gets a new one
cp terraform.tfvars.example terraform.tfvars
```

If a CloudShell session ends, run `source ~/.bashrc` and the `export AWS_REGION`, `ACCOUNT_ID` and `TAG` lines again, from `infra/aws`.

Edit `terraform.tfvars` (it is git-ignored). For the first run:

```hcl
region              = "eu-central-1"
agent_mode          = "mock"
container_insights  = false     # saves CloudWatch metric cost for a demo
force_delete_images = true      # lets terraform destroy remove the ECR repository with its images
# allowed_cidrs     = ["203.0.113.10/32"]   # optional: only your address (curl -s https://checkip.amazonaws.com)
```

The image tag is passed on the command line (`-var image_tag=$TAG`) so it always matches what you pushed.

## 4. Create the ECR repository and push the image

The service can't start until its image exists, so create the repository first:

```bash
terraform init
terraform validate
terraform apply -target=aws_ecr_repository.app -target=aws_ecr_lifecycle_policy.app -var image_tag=$TAG
```

Terraform warns that `-target` is for exceptional use; this is one. Then build and push from the repository root:

```bash
cd ../..
ECR="${ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"
aws ecr get-login-password | docker login --username AWS --password-stdin "$ECR"
docker build --platform linux/amd64 -t "$ECR/finance-agent-rag:$TAG" .    # --platform matters on Apple Silicon
docker push "$ECR/finance-agent-rag:$TAG"
aws ecr describe-images --repository-name finance-agent-rag --query 'imageDetails[].imageTags' --output text
cd infra/aws
```

ECR scans the image on push; see the result with
`aws ecr describe-image-scan-findings --repository-name finance-agent-rag --image-id imageTag=$TAG --query 'imageScanFindings.findingSeverityCounts'`.

In CloudShell, if the build fails with "no space left on device", run `docker system prune -af` and build again, or build on
your laptop.

## 5. Plan and apply

```bash
terraform plan -var image_tag=$TAG -out tfplan     # read it: about 30 resources to add, nothing to change or destroy
terraform apply tfplan
aws ecs wait services-stable --cluster finance-agent-rag --services finance-agent-rag   # a few minutes
```

If `wait` times out, the service's events say why:
`aws ecs describe-services --cluster finance-agent-rag --services finance-agent-rag --query 'services[0].events[:5]'`.
A release that fails its health checks is rolled back by the deployment circuit breaker. [runbook.md](runbook.md) lists the
usual causes.

## 6. Check the live URL

```bash
URL=$(terraform output -raw url)
curl -s "$URL/api/health"                          # {"ok":true,...,"mode":"mock",...}
curl -s -X POST "$URL/api/ask" -H 'content-type: application/json' \
  -d '{"question":"Why is rent up this month?"}' | python3 -c "import json,sys; r=json.load(sys.stdin); print(r['status'])"   # verified
aws logs tail /ecs/finance-agent-rag --since 10m   # one JSON trace line per answer
echo "$URL"                                        # open it in a browser for the UI
```

The URL is plain HTTP unless you set `certificate_arn` (an ACM certificate for a domain you own, in the same region); then port
80 redirects to HTTPS. Use HTTPS for anything beyond a short demo.

## 7. Switch to Claude on Bedrock (optional)

The task role gets `bedrock:InvokeModel` on the exact ARNs you list and nothing else.

1. **Anthropic's use-case form.** For Anthropic models older than Claude Opus 4.7, AWS requires a one-time "first time use"
   form per account (Bedrock console > Model catalog > the Claude model). It can sit in a pending state for a while.
2. **Pick the model and find its ARNs.** In Frankfurt, Claude is usually called through an EU cross-region inference profile.
   List them, then get the ARNs the profile routes to:

   ```bash
   aws bedrock list-inference-profiles \
     --query "inferenceProfileSummaries[?contains(inferenceProfileId,'anthropic')].inferenceProfileId" --output text
   PROFILE="<paste one of the IDs printed>"
   aws bedrock get-inference-profile --inference-profile-identifier "$PROFILE" \
     --query '[inferenceProfileArn, models[].modelArn]' --output json
   ```

3. **Call it once yourself.** The first call in an account subscribes it to the model through AWS Marketplace, which needs
   `aws-marketplace:Subscribe`; your identity has it (the deployer policy includes it), the app's task role deliberately
   doesn't. AWS's docs say that first use also accepts the model's end user licence agreement.

   ```bash
   aws bedrock-runtime converse --model-id "$PROFILE" \
     --messages '[{"role":"user","content":[{"text":"Reply with OK"}]}]' \
     --query 'output.message.content[0].text'
   ```

   An `AccessDeniedException` here usually means the form is still pending; AWS says setup can take up to 15 minutes.
4. **Deploy in bedrock mode.** In `terraform.tfvars`:

   ```hcl
   agent_mode         = "bedrock"
   bedrock_model_id   = "<PROFILE>"
   bedrock_model_arns = [
     "<inferenceProfileArn from step 2>",
     "<each modelArn from step 2>",
   ]
   allowed_cidrs      = ["<your address>/32"]   # anyone who can reach the URL can spend your tokens
   ```

   ```bash
   terraform plan -var image_tag=$TAG -out tfplan && terraform apply tfplan
   aws ecs wait services-stable --cluster finance-agent-rag --services finance-agent-rag
   curl -s "$URL/api/health"                      # "mode":"bedrock"
   ```

   Then ask a question as in step 6. The per-client rate limit (`rate_limit_per_min`, 10 by default) caps spend per address.

## 8. Secrets and Terraform state

- **The app needs no secrets on AWS.** It calls Bedrock with its task role's temporary credentials, so there is no API key to
  store. Never put AWS access keys in `terraform.tfvars`, a `.env` file or the repository; `terraform.tfvars`, `*.tfstate` and
  `.env` are git-ignored.
- If you later add a real secret (for example an Azure OpenAI key), keep it in SSM Parameter Store as a `SecureString`,
  reference it from the container definition's `secrets` field, and give the execution role `ssm:GetParameters` on that one
  parameter. The stack doesn't do this today.
- **State.** `terraform.tfstate` is how Terraform knows what to destroy. It holds resource IDs and settings, no passwords.
  Lose it and you have to delete the resources by hand. In CloudShell, download a copy after every apply
  (Actions > Download file > `finance-agent-rag/infra/aws/terraform.tfstate`). For a team, use the S3 backend noted in
  `versions.tf`.

## Cost

On-demand prices for `eu-central-1` from AWS's public price list API
(`pricing.us-east-1.amazonaws.com`, offer files published 10-14 Dec 2026, read 1 Jan 2027), 730 hours a month, before tax,
credits or free tier:

| Item | Rate | Per month |
|---|---|---|
| Load balancer, hours | $0.027 per ALB-hour | $19.71 |
| Load balancer, capacity units | $0.008 per LCU-hour; a quiet demo uses a fraction of one | about $1 |
| Public IPv4 addresses: at least 2 for the ALB, 1 for the task | $0.005 per address-hour | $10.95 |
| Fargate, 0.25 vCPU and 0.5 GB, x86 | $0.04656 per vCPU-hour, $0.00511 per GB-hour | $10.36 |
| CloudWatch logs (app and flow logs) | $0.63 per GB ingested, $0.0324 per GB-month stored | under $1 at demo traffic |
| ECR storage, up to 10 images of about 90 MB | $0.10 per GB-month | about $0.10 |
| Container Insights (if left on) | $0.30 per metric-month | a few dollars (my estimate) |
| **Total, mock mode** | | **about $43-45** |

That is about $1.50 a day. Bedrock mode adds the model's token charges on top (see the Bedrock pricing page for the model you
pick). Data transfer out is not included; a demo's traffic is usually a few cents. Check against the AWS Pricing Calculator
before you rely on it.

**Keeping it low:**

- **Destroy it when you're not showing it** (step 10). That is the only way to $0: the load balancer and its addresses bill
  by the hour even with no tasks. Rebuilding takes about 10 minutes, including pushing the image again.
- **Pause the task:** `terraform apply -var image_tag=$TAG -var desired_count=0` saves the Fargate cost and one address
  (about $14 a month); the rest (about $31) keeps billing.
- Keep one task (`desired_count = 1`), 0.25 vCPU and 512 MB; keep `container_insights = false`.
- Fargate on ARM (Graviton) is about 20% cheaper on the Fargate line only; it needs an ARM image build, which this repo
  doesn't do yet.
- For a long-running public demo, Render's free plan (`render.yaml`) already runs the same image at no cost.

## 9. Release a new version

```bash
git pull && TAG=$(git rev-parse --short HEAD)
# build and push as in step 4, then:
terraform plan -var image_tag=$TAG -out tfplan && terraform apply tfplan
```

Roll back by applying the previous tag: `terraform apply -var image_tag=<previous tag>`.

## 10. Destroy

```bash
cd finance-agent-rag/infra/aws
terraform apply -var image_tag=$TAG -var force_delete_images=true   # only needed if it wasn't set in terraform.tfvars
terraform destroy -var image_tag=$TAG
```

Then confirm nothing billable is left in the region:

```bash
aws elbv2 describe-load-balancers --query 'LoadBalancers[?starts_with(LoadBalancerName, `finance-agent-rag`)].LoadBalancerName'   # []
aws ecs describe-clusters --clusters finance-agent-rag --query 'clusters[].status'   # [] or ["INACTIVE"]
aws ecr describe-repositories --repository-names finance-agent-rag   # RepositoryNotFoundException
```

The customer managed policy `finance-agent-rag-deployer` from step 2 costs nothing; delete it in IAM if you no longer need it.
