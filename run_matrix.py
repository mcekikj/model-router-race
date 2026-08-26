"""Run the race: six contenders x sixty prompts, one results file.

Contenders 1-3 are static (pinned nano, pinned frontier, the hand-built mix).
Contenders 4-6 are the three router deployments, differing only in routing mode.

Records per request: contender, prompt id, band, the model field (the receipt), the full
usage block (incl. cached_tokens for the caching analysis), wall-clock latency, and the
response text for scoring. Results are stamped with UTC time, endpoint region, and
package versions. Nothing is aggregated here - analysis belongs to score.py / costs.py.

Usage: python run_matrix.py [--contender NAME] [--dry-run]
"""

import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from openai import AzureOpenAI

load_dotenv(Path(__file__).parent / ".env")

ENDPOINT = os.environ["FOUNDRY_OPENAI_ENDPOINT"]
API_KEY = os.environ.get("AZURE_OPENAI_API_KEY") or None
API_VERSION = "2024-10-21"

HAND_MIX = {  # the hand-built routing table, three rows, mine
    "extraction": os.environ.get("DEP_NANO", "gpt-5.4-nano"),
    "policy": os.environ.get("DEP_MINI", "gpt-5.4-mini"),
    "adjudication": os.environ.get("DEP_FRONTIER", "gpt-5.5"),
}

CONTENDERS = {
    "pinned-nano": lambda band: os.environ.get("DEP_NANO", "gpt-5.4-nano"),
    "pinned-frontier": lambda band: os.environ.get("DEP_FRONTIER", "gpt-5.5"),
    "hand-mix": lambda band: HAND_MIX[band],
    "router-cost": lambda band: os.environ.get("DEP_ROUTER_COST", "router-cost"),
    "router-balanced": lambda band: os.environ.get("DEP_ROUTER_BALANCED", "router-balanced"),
    "router-quality": lambda band: os.environ.get("DEP_ROUTER_QUALITY", "router-quality"),
}


def client():
    if API_KEY:
        return AzureOpenAI(azure_endpoint=ENDPOINT, api_key=API_KEY,
                           api_version=API_VERSION)
    from azure.identity import DefaultAzureCredential, get_bearer_token_provider
    provider = get_bearer_token_provider(
        DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default")
    return AzureOpenAI(azure_endpoint=ENDPOINT, azure_ad_token_provider=provider,
                       api_version=API_VERSION)


def run(contender: str, workload: list, cli: AzureOpenAI, dry: bool) -> list:
    pick = CONTENDERS[contender]
    rows = []
    for w in workload:
        deployment = pick(w["band"])
        if dry:
            print(f"  {contender:16s} {w['id']:8s} -> {deployment}")
            continue
        t0 = time.perf_counter()
        try:
            r = cli.chat.completions.create(model=deployment, messages=w["messages"])
            elapsed = time.perf_counter() - t0
            rows.append({
                "contender": contender, "prompt_id": w["id"], "band": w["band"],
                "hero": w.get("hero", False), "deployment": deployment,
                "served_by": r.model,                       # the receipt
                "latency_s": round(elapsed, 3),
                "usage": r.usage.model_dump(),
                "response": r.choices[0].message.content,
            })
        except Exception as e:  # noqa: BLE001 - record the failure, keep racing
            rows.append({
                "contender": contender, "prompt_id": w["id"], "band": w["band"],
                "deployment": deployment, "error": f"{type(e).__name__}: {e}",
                "latency_s": round(time.perf_counter() - t0, 3),
            })
        time.sleep(1.5)  # stay far inside the 10K TPM caps
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--contender", choices=list(CONTENDERS), default=None,
                    help="run a single contender (default: all six, in order)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    workload = [json.loads(l) for l in
                (Path(__file__).parent / "workload.jsonl").read_text().splitlines()]
    names = [args.contender] if args.contender else list(CONTENDERS)
    cli = None if args.dry_run else client()

    results_dir = Path(__file__).parent / "results"
    results_dir.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    all_rows = []
    for name in names:
        print(f"running {name} ({len(workload)} prompts)")
        all_rows += run(name, workload, cli, args.dry_run)

    if not args.dry_run:
        out = results_dir / f"runs-{stamp}.jsonl"
        with out.open("w") as f:
            f.write(json.dumps({"meta": {
                "stamp_utc": stamp, "endpoint": ENDPOINT.split("//")[1].split(".")[0],
                "api_version": API_VERSION, "prompts": len(workload),
                "contenders": names}}) + "\n")
            for row in all_rows:
                f.write(json.dumps(row) + "\n")
        errs = sum(1 for r in all_rows if "error" in r)
        print(f"{out.name}: {len(all_rows)} rows, {errs} errors")
