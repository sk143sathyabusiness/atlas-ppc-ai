"""Warm the Redis fact cache through the API in bounded chunks.

Usage (from backend/):
    python scripts/warm_redis.py
    python scripts/warm_redis.py --base-url https://api.example.com --pages 20

Each warm call performs at most --pages Supabase fetches, keeping every Worker
invocation below the free-plan subrequest limit. An API key is only needed when
the backend runs with AUTH_REQUIRED=true; set API_KEY in that case.
"""

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

TABLES = ("fact_master", "fact_process")
BACKEND_ROOT = Path(__file__).resolve().parent.parent


def request(base_url: str, path: str, payload: dict | None = None) -> dict:
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    api_key = os.getenv("API_KEY") or ""
    if api_key:
        headers["X-API-Key"] = api_key
    req = urllib.request.Request(
        base_url.rstrip("/") + path, data=data, headers=headers
    )
    with urllib.request.urlopen(req, timeout=120) as response:
        return json.loads(response.read().decode())


def precompute() -> None:
    sys.path.insert(0, str(BACKEND_ROOT))
    from src import redis_cache
    from src.services import analytics, modules, response_cache, tna_workspace, workflow

    names = ["dashboard", "filters", "stage-summary", "workflow", "tna-workspace"]
    names += [workflow.POS_PREFIX + key for key in [*workflow.STAGE_ORDER, "all"]]
    names += [f"module:{key}" for key in modules.BUILDERS]
    for name in names:
        redis_cache.delete(response_cache.PREFIX + name)
    analytics.clear_cache()
    workflow.stage_positions()
    payloads = {
        "dashboard": analytics.dashboard(),
        "filters": analytics.filters(),
        "stage-summary": analytics.stage_summary(),
        "workflow": workflow.tree(),
        "tna-workspace": tna_workspace.build_workspace(),
    }
    for key in modules.BUILDERS:
        payloads[f"module:{key}"] = modules.build(key)
    for name, value in payloads.items():
        response_cache.set(name, value)
        print(f"precomputed {name}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--base-url", default=os.getenv("API_BASE_URL") or "http://127.0.0.1:8000"
    )
    parser.add_argument("--pages", type=int, default=25)
    parser.add_argument("--skip-precompute", action="store_true")
    args = parser.parse_args()

    if args.skip_precompute:
        print("before:", request(args.base_url, "/api/cache/status"))
    counts: dict[str, int] = {}
    for table in TABLES:
        offset = 0
        pages = 0
        for _ in range(200):
            result = request(
                args.base_url,
                "/api/cache/warm",
                {"table": table, "offset": offset, "pages": args.pages},
            )
            pages += result["pages_saved"]
            offset = result["offset"]
            print(
                f"{table}: {result['pages_saved']} pages, "
                f"offset {offset}, rows {result['rows_saved']}"
            )
            if result["done"]:
                break
        else:
            raise RuntimeError(f"{table} did not finish in 200 chunks")
        counts[table] = pages

    print(
        "finalize:",
        request(
            args.base_url,
            "/api/cache/finalize",
            {
                "master_pages": counts["fact_master"],
                "process_pages": counts["fact_process"],
            },
        ),
    )
    if args.skip_precompute:
        print("after:", request(args.base_url, "/api/cache/status"))
        return

    print("precomputing response payloads")
    precompute()
    print("after:", request(args.base_url, "/api/cache/status"))


if __name__ == "__main__":
    main()
