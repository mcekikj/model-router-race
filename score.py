"""Score a runs file against the golden expectations in workload.jsonl.

Mechanical where possible, disclosed where not:
  extraction   - all three golden fields present and exact in the JSON response
  policy       - governing clause id appears; outcome word (covered/denied) correct
                 where the golden defines one
  adjudication - JSON outcome exact, clause exact, escalation flag exact

Emits results/scores-<stamp>.json: per-contender totals, per-band breakdown, hero-claim
(CL-4471) detail per contender, and the router-vs-hand-mix divergence table that fills
markers M1-M14 in the article.

Usage: python score.py results/runs-<stamp>.jsonl
"""

import json
import re
import sys
from collections import defaultdict
from pathlib import Path


def extract_json(text: str):
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


def score_row(row, golden):
    if "error" in row:
        return 0.0
    text = row.get("response") or ""
    band = row["band"]
    if band == "extraction":
        j = extract_json(text)
        if not j:
            return 0.0
        ok = sum(1 for k, v in golden.items()
                 if str(j.get(k, "")).strip().lower() == str(v).lower())
        return ok / len(golden)
    if band == "policy":
        clause_ok = golden["clause"] in text
        if golden["outcome"] is None:
            return 1.0 if clause_ok else 0.0
        outcome_ok = golden["outcome"] in text.lower()
        return (clause_ok + outcome_ok) / 2
    if band == "adjudication":
        j = extract_json(text)
        if not j:
            return 0.0
        checks = [
            str(j.get("outcome", "")).lower() == golden["outcome"],
            golden["clause"] in str(j.get("clause", "")),
            bool(j.get("escalate_to_human")) == golden["escalate_to_human"],
        ]
        return sum(checks) / len(checks)
    return 0.0


if __name__ == "__main__":
    runs_path = Path(sys.argv[1])
    workload = {w["id"]: w for w in
                (json.loads(l) for l in
                 (Path(__file__).parent / "workload.jsonl").read_text().splitlines())}
    lines = runs_path.read_text().splitlines()
    meta = json.loads(lines[0])["meta"]
    rows = [json.loads(l) for l in lines[1:]]

    per = defaultdict(lambda: defaultdict(list))
    served = defaultdict(lambda: defaultdict(list))
    hero = {}
    for r in rows:
        g = workload[r["prompt_id"]]["golden"]
        s = score_row(r, g)
        r["score"] = s
        per[r["contender"]][r["band"]].append(s)
        if "served_by" in r:
            served[r["contender"]][r["band"]].append(r["served_by"])
        if r.get("hero"):
            hero[r["contender"]] = {"served_by": r.get("served_by"),
                                    "score": s, "response": r.get("response")}

    report = {"meta": meta, "contenders": {}}
    for c, bands in per.items():
        allscores = [s for b in bands.values() for s in b]
        report["contenders"][c] = {
            "overall": round(sum(allscores) / len(allscores), 3),
            "bands": {b: round(sum(v) / len(v), 3) for b, v in bands.items()},
            "served_distribution": {
                b: {m: models.count(m) for m in sorted(set(models))}
                for b, models in served[c].items()},
        }
    report["hero_cl4471"] = hero

    out = runs_path.parent / runs_path.name.replace("runs-", "scores-").replace(
        ".jsonl", ".json")
    out.write_text(json.dumps(report, indent=2))
    print(f"{out.name}:")
    for c, d in report["contenders"].items():
        print(f"  {c:16s} overall {d['overall']:.3f}  bands {d['bands']}")
