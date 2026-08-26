"""Cost the race: usage blocks x the stamped pricing file from build_pricing.py.

Per contender: cost per task, input/output token totals, cached-token share,
p50/p95 latency, and a per-band cost split, so you can see where each contender
spent its money.

Router costs are all-in: the underlying model's tokens plus model router's own fee,
which bills separately as `Model Routers GL 1M Tokens` at $0.14 per million input
tokens - under the service name `Foundry Tools`, not `Foundry Models`. A cost query
filtered to your models misses it entirely.

Usage: python costs.py results/runs-<stamp>.jsonl results/pricing-<date>.json
"""

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path


ROUTER_RATE_PER_TOKEN = 0.14 / 1e6   # Model Routers GL 1M Tokens, input tokens only


def family(served_by: str) -> str:
    parts = served_by.split("-")
    while parts and parts[-1].isdigit() and len(parts[-1]) in (2, 4, 8):
        parts.pop()
    return "-".join(parts)


if __name__ == "__main__":
    runs_path, pricing_path = Path(sys.argv[1]), Path(sys.argv[2])
    pricing = json.loads(pricing_path.read_text())
    lines = runs_path.read_text().splitlines()
    meta = json.loads(lines[0])["meta"]
    rows = [json.loads(l) for l in lines[1:]]
    rows = [r for r in rows if "usage" in r]

    per = defaultdict(lambda: {"cost": 0.0, "n": 0, "cached": 0, "prompt": 0,
                               "completion": 0, "lat": [], "unpriced": 0,
                               "router_fee": 0.0, "band_cost": defaultdict(float)})
    for r in rows:
        u, fam, c = r["usage"], family(r["served_by"]), per[r["contender"]]
        p = pricing["models"].get(fam)
        if p:
            cost = (u["prompt_tokens"] / 1e6 * p["input_per_1M"]
                    + u["completion_tokens"] / 1e6 * p["output_per_1M"])
            c["cost"] += cost
            c["band_cost"][r["band"]] += cost
        else:
            c["unpriced"] += 1
        c["n"] += 1
        c["prompt"] += u["prompt_tokens"]
        if r["contender"].startswith("router"):
            c["router_fee"] += u["prompt_tokens"] * ROUTER_RATE_PER_TOKEN
        c["completion"] += u["completion_tokens"]
        c["cached"] += (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
        c["lat"].append(r["latency_s"])

    report = {"meta": meta, "pricing_file": pricing_path.name,
              "pricing_captured": pricing.get("retrieved_utc"), "contenders": {}}
    for name, c in per.items():
        lat = sorted(c["lat"])
        allin = c["cost"] + c["router_fee"]
        report["contenders"][name] = {
            "tasks": c["n"],
            "cost_inference_usd": round(c["cost"], 4),
            "cost_router_fee_usd": round(c["router_fee"], 6),
            "cost_total_usd": round(allin, 4),
            "cost_per_task_usd": round(allin / c["n"], 5) if c["n"] else None,
            "cost_per_band_usd": {b: round(v, 4) for b, v in c["band_cost"].items()},
            "unpriced_requests": c["unpriced"],
            "prompt_tokens": c["prompt"], "completion_tokens": c["completion"],
            "cached_token_share": round(c["cached"] / c["prompt"], 3) if c["prompt"] else 0,
            "latency_p50_s": round(statistics.median(lat), 2) if lat else None,
            "latency_p95_s": round(lat[max(0, int(len(lat) * 0.95) - 1)], 2) if lat else None,
        }

    out = runs_path.parent / runs_path.name.replace("runs-", "costs-").replace(
        ".jsonl", ".json")
    out.write_text(json.dumps(report, indent=2))
    print(f"{out.name} (prices captured {report['pricing_captured']}):")
    for name, c in sorted(report["contenders"].items(),
                          key=lambda kv: kv[1]["cost_per_task_usd"] or 0):
        print(f"  {name:16s} ${c['cost_per_task_usd']:.5f}/task  "
              f"total ${c['cost_total_usd']:.4f}  p50 {c['latency_p50_s']}s  "
              f"p95 {c['latency_p95_s']}s"
              + (f"  [{c['unpriced_requests']} UNPRICED]" if c["unpriced_requests"] else ""))
    print("\nRouter rows include the routing fee. Reconcile the total against Cost")
    print("Management once the invoice settles - allow up to 72 hours.")
