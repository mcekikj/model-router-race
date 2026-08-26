"""Cost the race: usage blocks x the stamped pricing file from build_pricing.py.

Per contender: cost per task, input/output token totals, cached-token share
(fills M39-M40), p50/p95 latency (fills the section V table), and a per-band cost
split so the article can say where each contender spent its money.

The router's own meter (M34) cannot be computed here - it comes from Cost Management
on the otherwise-idle resource, T+48h after the run.

Usage: python costs.py results/runs-<stamp>.jsonl results/pricing-<date>.json
"""

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path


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
                               "band_cost": defaultdict(float)})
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
        c["completion"] += u["completion_tokens"]
        c["cached"] += (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
        c["lat"].append(r["latency_s"])

    report = {"meta": meta, "pricing_file": pricing_path.name,
              "pricing_captured": pricing.get("retrieved_utc"), "contenders": {}}
    for name, c in per.items():
        lat = sorted(c["lat"])
        report["contenders"][name] = {
            "tasks": c["n"],
            "cost_total_usd": round(c["cost"], 4),
            "cost_per_task_usd": round(c["cost"] / c["n"], 5) if c["n"] else None,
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
    print("\nReminder (M34): settled router meter comes from Cost Management, T+48h.")
