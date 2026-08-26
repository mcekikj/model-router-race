# model-router-race

I had a routing table. Three rows, benchmarked and priced by hand: a nano-class model for
extraction, a mid-tier model for policy questions, the frontier model reserved for the one
place where judgment lives. It worked. It also had a maintenance cost, and the maintenance
cost was me.

Then Microsoft Foundry's model router grew to twenty-seven models behind a single endpoint,
choosing per request instead of per design review. So I put the two against each other on
the same workload, on the same day, with a golden set as referee - and kept every receipt.

This repository is that race. Six contenders, sixty prompts, three hundred and sixty
requests, and every number reconciled against the settled Azure invoice.

## What the race found

**My table lost.** Cost mode returned a score indistinguishable from my hand-built mix at
roughly a quarter of the cost per task. Quality mode tied frontier-everywhere for about
sixty percent of the price. Both ends of the router beat the thing I had tuned myself.

**The default was the weak spot.** Balanced - the mode you get by deploying and walking
away - was dominated by Cost mode on this workload: more expensive per task, and lower
scoring on both bands where the two differed. It is the one square in the results table
with nothing to recommend it.

**The router has its own meter, and it hides under a different service name.** Every model
meter bills under `Foundry Models`. The routing fee bills under `Foundry Tools`, as
`Model Routers GL 1M Tokens`, at $0.14 per million tokens - charged on input prompts only.
The invoice and the arithmetic agreed to three millionths of a dollar. If you filter a cost
query by your models, you will not see this line at all.

**And one thing I could not explain.** The inference behind the routed requests never
appeared on the invoice. Not within Microsoft's seventy-two hour settlement window, not
after it, not under actual cost or amortized, not in the resource group and not anywhere
else in the subscription. The routing fee settled to the millionth of a dollar. The pinned
deployments settled to a hundredth of a percent. That one line never arrived. I report it
as an open observation, not a finding - see `results/settled-costs-FINAL-2026-08-26.json`
for all four checks. If your own ledger tells a different story, I would like to hear it.

## How it works

![The measurement harness](docs/measurement-harness.png)

Sixty synthetic claims prompts in three bands of twenty - extraction, policy questions,
adjudication decisions - because a router's whole value proposition is traffic diversity.
Feeding it one shape of prompt would be testing a knife on soup.

Six contenders see all sixty, same day, same region, same parameters:

| Contender | What it is |
|---|---|
| `pinned-nano` | The floor. Cheapest defensible configuration. |
| `pinned-frontier` | The ceiling. What teams default to when nobody prices it. |
| `hand-mix` | My table. Nano for extraction, mini for policy, frontier for adjudication. |
| `router-cost` | Model router, Cost mode. |
| `router-balanced` | Model router, Balanced mode - the default. |
| `router-quality` | Model router, Quality mode. |

Routing mode is a property of the deployment, not a parameter on the request. That is why
there are three router deployments rather than one called three ways.

Scoring is mechanical. Extraction is graded on required-field exactness, policy and
adjudication on outcome correctness and clause citation, all against golden expectations
attached to each prompt when the workload is generated. Sixty checks, no vibes.

Cost comes from the `usage` block of every response, priced from the Azure Retail Prices
API on the day of the run and stamped with the meter names it matched. The router names
the model that served each request in the standard `model` field, so the distribution is
observed rather than assumed.

![Model router architecture](docs/router-architecture.png)

## Running it yourself

You need an Azure subscription with quota in a
[model-router region](https://learn.microsoft.com/en-us/azure/foundry/openai/concepts/model-router#supported-regions),
the Azure CLI, and Python 3.11 or newer.

```bash
# 1. Infrastructure: one Foundry account, three pinned models, a budget standing guard
az group create -n rg-model-router -l swedencentral
az deployment group create -g rg-model-router -f infra.bicep -p alertEmail=you@example.com

# 2. The three router deployments, one per routing mode
./deploy.sh <subscription-id> rg-model-router <account-name>

# 3. Configure and freeze the workload
cp .env.example .env      # fill in the endpoint; the key is optional, Entra ID works
pip install openai python-dotenv azure-identity
python workload.py

# 4. The race
python run_matrix.py --dry-run    # see who would be called with what
python run_matrix.py              # about 25 minutes, paced to stay inside the rate limits

# 5. The numbers
python build_pricing.py results/runs-<stamp>.jsonl
python costs.py         results/runs-<stamp>.jsonl results/pricing-<date>.json
python score.py         results/runs-<stamp>.jsonl
```

Wait five minutes after `deploy.sh` before running the matrix. Routing mode changes take
that long to propagate, and a race against a half-applied setting is not a race.

Two data-plane roles are needed on the account before anything answers: **Foundry User**
and **Cognitive Services OpenAI User**. Subscription Owner alone is not enough, and the
first role by itself is not either.

## One run is not enough

A single campaign cannot tell you whether a score difference is a finding or the
instrument breathing. Mine could not either, and I only learned how badly by looking:
pinned nano and Cost mode's adjudication band ran the *same model over the same twenty
prompts* and scored 0.983 and 0.933. A one-case gap, from sampling alone.

So `aggregate.py` takes several runs and reports mean and range per contender, plus the
widest spread any single contender shows across runs - the instrument's own noise floor.
Any difference between two contenders smaller than that floor is not resolvable, and
should not be argued about.

```bash
python aggregate.py results/runs-*.jsonl
```

The cost column is different in kind. Tokens are counted rather than sampled and the
prices are published, so the fortyfold spread between the cheapest and dearest
configuration is not an artifact of anything.

## What is in here

```
infra.bicep        Foundry account, three pinned models, $20 budget with alerts
deploy.sh          The three router deployments, one per routing mode
workload.py        Generates the frozen sixty-prompt corpus with its golden expectations
workload.jsonl     That corpus, frozen - the instrument, not a sample
run_matrix.py      The race: six contenders x sixty prompts, receipts recorded
score.py           The referee. Mechanical grading against the golden set
build_pricing.py   Retail price capture, stamped, with the matched meter names
costs.py           Cost per task, cached-token share, latency percentiles
aggregate.py       Mean and range across runs, and the noise floor
results/           Stamped outputs, including the settled invoice reconciliation
```

## What it costs

The measurement campaign cost about fifty-five cents by the meter math. There is no idle
floor worth naming - nothing here is provisioned capacity - and the Bicep sets a $20
monthly budget with alerts at fifty and ninety percent, because a reference architecture
that quietly costs money is a bad citizen.

Tear it down when you are finished:

```bash
az group delete -n rg-model-router --yes
```

## Honest limits

I would not trust a repository that only told me what worked, so here is where this stands.

- **The corpus is small and synthetic.** Sixty prompts, a fictional insurer, fictional
  policies, fictional claimants. Nothing here touches a real claim or a real person. The
  cost findings scale; the quality findings are bounded by the noise floor above.
- **The pool moves under you.** Model router version `2025-11-18` is updated in place, so
  the models available on the day you run this will not be the models I raced. That is the
  feature working as designed, and it is also why every result file carries a date stamp.
- **Prompt caching went unmeasured.** I built the harness to observe the caching tax that
  routing variance is supposed to cause, and the prompts turned out to sit below the
  caching floor - every contender returned zero cached tokens, pinned baselines included.
  The edge is documented by Microsoft but unpriced here. A long-prefix probe is the
  obvious follow-up.
- **The pool was OpenAI-only.** Claude models route only if you deploy them yourself, and
  I did not, so the cross-provider billing path is described rather than measured.
- **This is a measurement harness, not a product.** No security review beyond its author.

## Licence

MIT. Use it, fork it, argue with it. If you run the race on your own traffic and your
router beats your table - or loses to it - I would genuinely like to hear by how much, and
on which band.
