"""Capture retail prices for every model family the campaign actually served.

Fetches all 'Foundry Models' consumption meters for the region once, then selects,
per family, the standard global pay-as-you-go token meters: shortest meter name that
contains the family fragment and Inp/Opt + 'Gl 1M Tokens', excluding Batch, Priority
(PP/pp), cached (cd/Cd), write (Wr), LongCo and DataZone variants. Chosen meter names
are recorded next to every price - the audit trail is the point.

Output: results/pricing-<date>.json  (prices are per 1M tokens)

Usage: python build_pricing.py results/runs-<stamp>.jsonl [--region swedencentral]
"""

import argparse
import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

RETAIL = "https://prices.azure.com/api/retail/prices"
EXCLUDE = ("Batch", "PP", "pp", "cd", "Cd", "Wr", "LongCo", "DataZone", "Regional",
           "Priority", "Data Zone")

# Families whose standard global meters are absent from the retail API listing
# (only priority-processing meters remain). Prices from the published pricing page;
# flagged in the output and cross-checked against the settled invoice (M34 window).
DOCUMENTED_FALLBACK = {
    "gpt-5-mini": {"input_per_1M": 0.25, "output_per_1M": 2.00,
                   "meters": ["documented list price - standard Gl meters absent "
                              "from retail API on capture date"]},
}


def family(served_by: str) -> str:
    parts = served_by.split("-")
    while parts and parts[-1].isdigit() and len(parts[-1]) in (2, 4, 8):
        parts.pop()
    return "-".join(parts)


def fragment(fam: str) -> str:
    """gpt-5.4-nano -> '5.4 nano'; gpt-5.5 -> '5.5'; gpt-5-mini -> '5 mini'."""
    return fam.removeprefix("gpt-").replace("-", " ")


def pick(meters, frag, kind):
    """kind: 'inp' or 'opt'. Prefer the shortest qualifying standard meter."""
    rx = re.compile(rf"(^|\s){re.escape(frag)}(\s|$)", re.I)
    cands = []
    for m in meters:
        n = m["meterName"]
        if "Gl 1M Tokens" not in n or not rx.search(n):
            continue
        if any(x in n.split() for x in EXCLUDE):
            continue
        if not re.search(rf"\b{kind}\b", n, re.I):
            continue
        cands.append(m)
    if not cands:
        return None
    return min(cands, key=lambda m: len(m["meterName"]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("runs")
    ap.add_argument("--region", default="swedencentral")
    args = ap.parse_args()

    lines = Path(args.runs).read_text().splitlines()
    rows = [json.loads(l) for l in lines[1:]]
    fams = sorted({family(r["served_by"]) for r in rows if "served_by" in r})

    flt = (f"serviceName eq 'Foundry Models' and armRegionName eq '{args.region}' "
           "and priceType eq 'Consumption'")
    url = f"{RETAIL}?$filter={urllib.parse.quote(flt)}"
    meters, pages = [], 0
    while url and pages < 60:
        with urllib.request.urlopen(url) as r:  # noqa: S310
            page = json.load(r)
        meters += page.get("Items", [])
        url = page.get("NextPageLink")
        pages += 1

    out = {"source": "prices.azure.com retail API", "region": args.region,
           "sku": "GlobalStandard", "unit": "per 1M tokens",
           "retrieved_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
           "note": "shortest standard Gl meter per family; ShortCo tier where tiered",
           "models": {}, "unmatched": []}
    for fam in fams:
        frag = fragment(fam)
        inp, opt = pick(meters, frag, "inp"), pick(meters, frag, "opt")
        if inp and opt:
            out["models"][fam] = {
                "input_per_1M": inp["retailPrice"],
                "output_per_1M": opt["retailPrice"],
                "meters": [inp["meterName"], opt["meterName"]],
            }
        elif fam in DOCUMENTED_FALLBACK:
            out["models"][fam] = {**DOCUMENTED_FALLBACK[fam], "fallback": True}
        else:
            out["unmatched"].append(fam)

    dest = Path(args.runs).parent / f"pricing-{out['retrieved_utc']}.json"
    dest.write_text(json.dumps(out, indent=2))
    print(f"{dest.name} ({len(meters)} meters scanned):")
    for fam, p in out["models"].items():
        print(f"  {fam:16s} ${p['input_per_1M']}/{p['output_per_1M']} per 1M "
              f"[{p['meters'][0]}]")
    if out["unmatched"]:
        print(f"  UNMATCHED: {out['unmatched']}")
