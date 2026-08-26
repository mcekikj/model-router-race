#!/usr/bin/env bash
# Deploy the three router contenders onto the existing Foundry account.
# The three deployments differ only in routing mode - that is the experiment.
#
# Usage: ./deploy.sh <subscription-id> <resource-group> <account-name>
# Requires: az login with a role that can write deployments (Owner works).
# Mode/subset changes take up to 5 minutes to propagate - deploy, then wait, then run.
set -euo pipefail

SUB="${1:?subscription id}" ; RG="${2:?resource group}" ; ACCT="${3:?account name}"
TOKEN=$(az account get-access-token --resource https://management.azure.com \
        --query accessToken -o tsv)
BASE="https://management.azure.com/subscriptions/$SUB/resourceGroups/$RG/providers/Microsoft.CognitiveServices/accounts/$ACCT/deployments"
API="api-version=2025-10-01-preview"

deploy () { # name mode
  echo "deploying $1 (mode: $2)"
  curl -sS -X PUT "$BASE/$1?$API" \
    -H "Content-Type: application/json" -H "Authorization: Bearer $TOKEN" \
    -d "{
      \"sku\": {\"name\": \"GlobalStandard\", \"capacity\": 10},
      \"properties\": {
        \"model\": {\"format\": \"OpenAI\", \"name\": \"model-router\", \"version\": \"2025-11-18\"},
        \"routing\": {\"mode\": \"$2\"}
      }
    }" | python3 -c "import sys,json; d=json.load(sys.stdin); print(' ', d.get('properties',{}).get('provisioningState', d))"
}

deploy router-cost cost
deploy router-balanced balanced
deploy router-quality quality

echo "Done. Wait 5 minutes before running run_matrix.py (mode propagation)."
echo "Teardown after the campaign:"
echo "  for d in router-cost router-balanced router-quality; do"
echo "    az cognitiveservices account deployment delete -g $RG -n $ACCT --deployment-name \$d; done"
