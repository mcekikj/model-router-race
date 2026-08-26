// Minimal environment for the model-router race - article demo only.
// One AIServices account, three pinned baseline models, a budget standing guard.
// The three router deployments are created by deploy.sh (routing mode needs the
// preview management API); everything else lives here.
//
//   az group create -n rg-model-router -l swedencentral \
//       --tags purpose=model-router-article-demo teardown-by=2026-09-15
//   az deployment group create -g rg-model-router -f infra.bicep \
//       -p alertEmail=you@example.com

param location string = 'swedencentral' // router-supported region, same as August
param alertEmail string

var suffix = uniqueString(resourceGroup().id)

resource account 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: 'routerrace${suffix}'
  location: location
  kind: 'AIServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  properties: {
    customSubDomainName: 'routerrace${suffix}'
    publicNetworkAccess: 'Enabled'
  }
  tags: {
    purpose: 'model-router-article-demo'
    'teardown-by': '2026-09-15'
  }
}

// The pinned contenders. batchSize(1) serializes creation - concurrent deployment
// writes on one account race into RequestConflict (learned in August).
var models = [
  { name: 'gpt-5.4-nano', version: '2026-03-17' }
  { name: 'gpt-5.4-mini', version: '2026-03-17' }
  { name: 'gpt-5.5', version: '2026-04-24' }
]

@batchSize(1)
resource deployments 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = [
  for m in models: {
    parent: account
    name: m.name
    sku: { name: 'GlobalStandard', capacity: 10 } // 10K TPM cap - measurement, not scale
    properties: {
      model: { format: 'OpenAI', name: m.name, version: m.version }
    }
  }
]

// $20 monthly ceiling with alerts at 50% and 90%. The campaign should cost about a
// dollar; the budget exists so that a mistake cannot cost more than a lesson.
resource budget 'Microsoft.Consumption/budgets@2023-05-01' = {
  name: 'budget-model-router'
  properties: {
    category: 'Cost'
    amount: 20
    timeGrain: 'Monthly'
    timePeriod: {
      startDate: '2026-08-01'
      endDate: '2027-08-01'
    }
    notifications: {
      at50: {
        enabled: true
        operator: 'GreaterThan'
        threshold: 50
        contactEmails: [alertEmail]
      }
      at90: {
        enabled: true
        operator: 'GreaterThan'
        threshold: 90
        contactEmails: [alertEmail]
      }
    }
  }
}

output accountName string = account.name
output endpoint string = account.properties.endpoint
