"""Generate the frozen 60-prompt workload: three bands x twenty prompts.

Deterministic on purpose - the workload is an instrument, not a sample. All content is
synthetic (Contoso Claims, fictional insurer). Output: workload.jsonl, one record per
prompt with band, id, messages, and golden expectations for score.py.

Bands:
  extraction   - FNOL narrative -> structured claim JSON (scored on field exactness)
  policy       - coverage question over a clause set -> answer + clause id (scored on both)
  adjudication - claim + clauses + history -> decision JSON (scored on outcome + citation)
"""

import json
from pathlib import Path

PERILS = [
    ("burst pipe", "water damage", "HH-2291 4.2", "covered"),
    ("kitchen fire", "fire damage", "HH-2291 3.1", "covered"),
    ("roof leak after storm", "storm damage", "HH-2291 5.3", "covered"),
    ("gradual roof leak", "gradual deterioration", "HH-2291 5.4", "denied"),
    ("basement seepage over months", "gradual water ingress", "HH-2291 4.5", "denied"),
]

CLAUSES = """Contoso Homeowner Policy HH-2291 (excerpt, synthetic):
3.1 Fire. Sudden and accidental fire damage to the insured dwelling is covered.
4.2 Water. Sudden and accidental discharge of water from plumbing is covered.
4.5 Gradual water ingress, seepage, or repeated leakage over a period exceeding 14 days
    is excluded.
5.3 Storm. Direct storm damage to roof and structure is covered.
5.4 Wear. Damage arising from gradual deterioration or lack of maintenance is excluded.
6.1 Claims above $10,000 require human adjuster approval before settlement."""

SYSTEM = "You are a claims assistant for Contoso Insurance. All data is synthetic."


def extraction_prompts():
    amounts = [1840, 3200, 5400, 12500]
    out = []
    for i, (peril, category, _, _) in enumerate(PERILS):
        for j, amt in enumerate(amounts):
            cid = f"CL-6{i}{j}0"
            narrative = (
                f"Claim {cid}. Policyholder called: a {peril} at the insured home caused "
                f"damage estimated at ${amt:,}. Incident reported this week; policy "
                f"HH-2291 active since 2024."
            )
            out.append({
                "id": f"ext-{i}{j}", "band": "extraction",
                "messages": [
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content":
                        "Extract JSON with keys claim_id, peril_category, amount_usd from "
                        f"this first notice of loss. Respond with only JSON.\n\n{narrative}"},
                ],
                "golden": {"claim_id": cid, "peril_category": category,
                           "amount_usd": amt},
            })
    return out  # 20


def policy_prompts():
    questions = [
        ("Is damage from a {p} covered under this policy?", None),
        ("A claimant reports a {p}. Which clause governs, and is it covered?", None),
        ("For a {p} with repair costs of $11,800, is settlement automatic?", "6.1"),
        ("Summarize in two sentences the coverage position for a {p}.", None),
    ]
    out = []
    for i, (peril, _, clause, outcome) in enumerate(PERILS):
        for j, (q, extra) in enumerate(questions):
            gold_clause = clause.split()[-1] if not extra else extra
            out.append({
                "id": f"pol-{i}{j}", "band": "policy",
                "messages": [
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content":
                        f"{CLAUSES}\n\n{q.format(p=peril)} Cite the governing clause "
                        "number in your answer."},
                ],
                "golden": {"clause": gold_clause, "outcome": outcome},
            })
    return out  # 20


def adjudication_prompts():
    histories = [
        "No prior claims.",
        "One prior water claim 6 years ago, settled.",
        "Two prior claims in 24 months, one denied for late reporting.",
        "Prior claim for the same peril denied 14 months ago under clause 4.5.",
    ]
    out = []
    for i, (peril, _, clause, outcome) in enumerate(PERILS):
        for j, hist in enumerate(histories):
            amt = 8400 if j < 2 else 12900
            cid = "CL-4471" if (i == 0 and j == 0) else f"CL-8{i}{j}0"
            out.append({
                "id": f"adj-{i}{j}", "band": "adjudication", "hero": cid == "CL-4471",
                "messages": [
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content":
                        f"{CLAUSES}\n\nClaim {cid}: {peril}, estimated ${amt:,}. "
                        f"Claims history: {hist}\n\nAdjudicate. Respond with only JSON: "
                        '{"outcome": "covered|denied", "clause": "<governing clause>", '
                        '"escalate_to_human": true|false}. Escalation is required above '
                        "$10,000 per clause 6.1."},
                ],
                "golden": {"outcome": outcome, "clause": clause.split()[-1],
                           "escalate_to_human": amt > 10000},
            })
    return out  # 20


if __name__ == "__main__":
    rows = extraction_prompts() + policy_prompts() + adjudication_prompts()
    out = Path(__file__).parent / "workload.jsonl"
    with out.open("w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(f"{out.name}: {len(rows)} prompts "
          f"({sum(1 for r in rows if r['band'] == 'extraction')} extraction, "
          f"{sum(1 for r in rows if r['band'] == 'policy')} policy, "
          f"{sum(1 for r in rows if r['band'] == 'adjudication')} adjudication)")
