"""Aggregate N campaign runs into the mean-and-range figures section V reports.

One run cannot tell you whether a score difference is a finding or the instrument
breathing. Three can. This reads every runs file given, scores and costs each one
independently, and reports per contender: mean and range of the golden-set score,
mean and range of cost per task (all-in, including the router's own fee), and the
same for latency. It also computes the instrument's own noise floor - the spread of
a single contender across runs - which is the number that decides how much weight
any between-contender difference can carry.

Usage: python aggregate.py results/runs-*.jsonl
Output: results/aggregate-<n>runs.json  + a printed table
"""

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from score import score_row          # reuse the identical referee

ROUTER_RATE_PER_TOKEN = 0.14 / 1e6   # Model Routers GL 1M Tokens, input only
CONTENDERS = ["pinned-nano", "pinned-frontier", "hand-mix",
              "router-cost", "router-balanced", "router-quality"]
BANDS = ["extraction", "policy", "adjudication"]


def family(served_by: str) -> str:
    parts = served_by.split("-")
    while parts and parts[-1].isdigit() and len(parts[-1]) in (2, 4, 8):
        parts.pop()
    return "-".join(parts)


def load_workload():
    p = Path(__file__).parent / "workload.jsonl"
    return {w["id"]: w for w in (json.loads(l) for l in p.read_text().splitlines())}


def analyse_run(path: Path, workload: dict, pricing: dict) -> dict:
    rows = [json.loads(l) for l in path.read_text().splitlines()[1:]]
    rows = [r for r in rows if "usage" in r]

    scores = defaultdict(lambda: defaultdict(list))
    cost = defaultdict(float)
    router_inp = defaultdict(int)
    lat = defaultdict(list)
    picks = defaultdict(lambda: defaultdict(list))

    for r in rows:
        c, band = r["contender"], r["band"]
        scores[c][band].append(score_row(r, workload[r["prompt_id"]]["golden"]))
        lat[c].append(r["latency_s"])
        picks[c][band].append(r["served_by"])
        u, fam = r["usage"], family(r["served_by"])
        p = pricing["models"].get(fam)
        if p:
            cost[c] += (u["prompt_tokens"] / 1e6 * p["input_per_1M"]
                        + u["completion_tokens"] / 1e6 * p["output_per_1M"])
        if c.startswith("router"):
            router_inp[c] += u["prompt_tokens"]

    out = {}
    for c in CONTENDERS:
        flat = [s for b in scores[c].values() for s in b]
        allin = cost[c] + router_inp[c] * ROUTER_RATE_PER_TOKEN
        srt = sorted(lat[c])
        out[c] = {
            "overall": round(sum(flat) / len(flat), 4),
            "bands": {b: round(sum(v) / len(v), 4) for b, v in scores[c].items()},
            "cost_per_task": round(allin / len(flat), 6),
            "p50": round(statistics.median(srt), 2),
            "p95": round(srt[max(0, int(len(srt) * 0.95) - 1)], 2),
            "picks": {b: dict(sorted(
                {m: v.count(m) for m in set(v)}.items(),
                key=lambda kv: -kv[1])) for b, v in picks[c].items()},
        }
    return out


def span(vals):
    return {"mean": round(statistics.mean(vals), 4),
            "min": round(min(vals), 4), "max": round(max(vals), 4),
            "range": round(max(vals) - min(vals), 4)}


if __name__ == "__main__":
    paths = [Path(p) for p in sys.argv[1:]]
    if len(paths) < 2:
        sys.exit("give at least two runs files")
    workload = load_workload()
    pricing_files = sorted((Path(__file__).parent / "results").glob("pricing-*.json"))
    if not pricing_files:
        sys.exit("no results/pricing-*.json - run build_pricing.py first")
    pricing = json.loads(pricing_files[-1].read_text())

    runs = [analyse_run(p, workload, pricing) for p in paths]

    agg = {"runs": [p.name for p in paths], "n_runs": len(runs), "contenders": {}}
    for c in CONTENDERS:
        agg["contenders"][c] = {
            "score": span([r[c]["overall"] for r in runs]),
            "cost_per_task": span([r[c]["cost_per_task"] for r in runs]),
            "p50": span([r[c]["p50"] for r in runs]),
            "p95": span([r[c]["p95"] for r in runs]),
            "bands": {b: span([r[c]["bands"][b] for r in runs]) for b in BANDS},
            "per_run_scores": [r[c]["overall"] for r in runs],
        }

    # the instrument's noise floor: the widest single-contender score spread
    floor = max(agg["contenders"][c]["score"]["range"] for c in CONTENDERS)
    worst = max(CONTENDERS, key=lambda c: agg["contenders"][c]["score"]["range"])
    agg["noise_floor"] = {
        "widest_single_contender_score_range": floor, "contender": worst,
        "reading": ("between-contender score differences smaller than this are "
                    "not resolvable by this instrument")}

    dest = Path(__file__).parent / "results" / f"aggregate-{len(runs)}runs.json"
    dest.write_text(json.dumps(agg, indent=2))

    print(f"{dest.name}  ({len(runs)} runs)\n")
    print(f"{'contender':17s} {'score (mean, range)':28s} "
          f"{'cost/task (mean)':18s} {'p50':6s}")
    for c in CONTENDERS:
        a = agg["contenders"][c]
        s = a["score"]
        print(f"  {c:15s} {s['mean']:.3f}  [{s['min']:.3f}-{s['max']:.3f}] "
              f"+/-{s['range']/2:.3f}      ${a['cost_per_task']['mean']:.5f}"
              f"          {a['p50']['mean']:.1f}s")
    print(f"\nnoise floor: {floor:.3f} (widest single-contender spread, {worst})")
    print("=> differences below this are the instrument, not the router")
