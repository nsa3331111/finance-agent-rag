# Deploy on Azure (Azure OpenAI + Azure Container Apps)

This runs the same app as the AWS Lambda deployment, with the model on Azure OpenAI and the app in Azure Container Apps. The container reaches Azure OpenAI with a managed identity, so no API key is stored anywhere.

You need the Azure CLI (`az`), signed in with `az login`, and a subscription where you can create resources. Everything goes into one resource group, so one command removes it all at the end.

## 1. Pick names and a region

```bash
RG=rg-finance-agent-rag
LOC=swedencentral            # any region where your chosen model is offered; see step 3
AOAI=aoai-finance-agent-$RANDOM
APP=finance-agent-rag
az group create --name $RG --location $LOC
```

## 2. Create the Azure OpenAI resource

```bash
az cognitiveservices account create --name $AOAI --resource-group $RG --location $LOC \
  --kind OpenAI --sku S0 --custom-domain $AOAI
ENDPOINT=$(az cognitiveservices account show --name $AOAI --resource-group $RG --query properties.endpoint -o tsv)
```

## 3. Deploy a chat model

List what the region offers and pick a chat model that supports function calling (a small one, such as a `-mini` model, is plenty for this demo):

```bash
az cognitiveservices account list-models --name $AOAI --resource-group $RG \
  --query "[?format=='OpenAI'].{name:name, version:version}" -o table
```

```bash
az cognitiveservices account deployment create --name $AOAI --resource-group $RG \
  --deployment-name chat --model-format OpenAI \
  --model-name <model name from the list> --model-version <its version> \
  --sku-name GlobalStandard --sku-capacity 10
```

`--sku-capacity 10` caps the deployment at 10,000 tokens a minute, which also caps what a public demo can spend.

For `RETRIEVER=hybrid`, also deploy an embedding model (e.g. `text-embedding-3-small`) as `--deployment-name embed`.

## 4. Try it locally first

```bash
az role assignment create --assignee $(az ad signed-in-user show --query id -o tsv) \
  --role "Cognitive Services OpenAI User" \
  --scope $(az cognitiveservices account show --name $AOAI --resource-group $RG --query id -o tsv)

pip install -r backend/requirements-azure.txt
export AGENT_MODE=azure AZURE_OPENAI_ENDPOINT=$ENDPOINT AZURE_OPENAI_DEPLOYMENT=chat
make eval          # writes backend/evals/results_azure.md
make dev           # http://localhost:8000
```

With no `AZURE_OPENAI_API_KEY` set, the app signs in through `az login` (Microsoft Entra ID). A role assignment can take a few minutes to apply.

## 5. Deploy the container

`az containerapp up` builds the `Dockerfile` in Azure Container Registry and creates the app:

```bash
az containerapp up --name $APP --resource-group $RG --location $LOC --source . \
  --ingress external --target-port 8000 \
  --env-vars AGENT_MODE=azure AZURE_OPENAI_ENDPOINT=$ENDPOINT AZURE_OPENAI_DEPLOYMENT=chat

az containerapp identity assign --name $APP --resource-group $RG --system-assigned
az role assignment create \
  --assignee-object-id $(az containerapp identity show --name $APP --resource-group $RG --query principalId -o tsv) \
  --assignee-principal-type ServicePrincipal --role "Cognitive Services OpenAI User" \
  --scope $(az cognitiveservices account show --name $AOAI --resource-group $RG --query id -o tsv)

az containerapp update --name $APP --resource-group $RG --min-replicas 0 --max-replicas 1
echo "https://$(az containerapp show --name $APP --resource-group $RG --query properties.configuration.ingress.fqdn -o tsv)"
```

Open the printed URL. The header pill should read **Azure OpenAI**. Scaling to zero means an idle demo costs close to nothing, and the first request after a quiet spell takes a few seconds.

The URL is public. Anyone who has it can spend model tokens, up to the deployment's capacity cap. To keep it public at no model cost, set `AGENT_MODE=mock` and switch to `azure` only for a live demo:

```bash
az containerapp update --name $APP --resource-group $RG --set-env-vars AGENT_MODE=mock
```

## 6. Remove everything

```bash
az group delete --name $RG --yes
```
