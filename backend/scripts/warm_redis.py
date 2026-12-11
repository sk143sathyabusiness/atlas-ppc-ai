"""Warm the Redis fact cache through the API in bounded chunks.

Usage (from backend/):
    python scripts/warm_redis.py
    python scripts/warm_redis.py --base-url https://api.example.com --pages 20

Each warm call performs at most --pages Supabase fetches, keeping every Worker
invocation below the free-plan subrequest limit. An API key is only needed when
the backend runs with AUTH_REQUIRED=true; set API_KEY in that case.
"""

import argparse
import base64
import gzip
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

TABLES = ("fact_master", "fact_process", "fact_master_payload", "fact_process_payload")
BACKEND_ROOT = Path(__file__).resolve().parent.parent


def request(base_url: str, path: str, payload: dict | None = None) -> dict:
    data = None if payload is None else json.dumps(payload).encode()
    # Browser UA: the default python/curl UAs get a deterministic Cloudflare
    # bot-check 403 from GitHub-hosted runner IPs (same fix as keep-warm.yml);
    # a browser UA passes from both runners and residential IPs.
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    }
    api_key = os.getenv("API_KEY") or ""
    if api_key:
        headers["X-API-Key"] = api_key
    last_error: Exception | None = None
    for attempt in range(5):
        req = urllib.request.Request(
            base_url.rstrip("/") + path, data=data, headers=headers
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as response:
                return json.loads(response.read().decode())
        except urllib.error.HTTPError as error:
            last_error = error
            if error.code not in (429, 500, 502, 503, 504):
                raise
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            last_error = error
        print(f"{path}: attempt {attempt + 1} failed ({last_error}), retrying…")
        time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"{path} failed after retries: {last_error}")


def precompute(base_url: str) -> None:
    sys.path.insert(0, str(BACKEND_ROOT))
    from src.services import analytics, modules, tna_workspace, workflow

    analytics.clear_cache()
    payloads = {
        "dashboard": analytics.dashboard(),
        "filters": analytics.filters(),
        "stage-summary": analytics.stage_summary(),
        "workflow": workflow.tree(),
    }
    for stage, payload in workflow.stage_positions().items():
        payloads[workflow.POS_PREFIX + stage] = payload
    for key in modules.BUILDERS:
        payloads[f"module:{key}"] = modules.build(key)
    # The 62k-row TNA workspace gzips to ~450 KB: above the single-value
    # Redis limit, so ship it as base64 parts of one gzip stream.
    rows = tna_workspace.build_workspace()
    gz = gzip.compress(json.dumps({"value": rows}, separators=(",", ":")).encode())
    parts = [
        base64.b64encode(gz[i:i + 30_000]).decode()
        for i in range(0, len(gz), 30_000)
    ]
    result = request(
        base_url, "/api/cache/response-parts", {"name": "tna-workspace", "parts": parts}
    )
    print(f"stored tna-workspace ({len(rows)} rows, {len(parts)} parts): {result}")
    for name, value in payloads.items():
        result = request(base_url, "/api/cache/response", {"name": name, "value": value})
        print(f"stored {name}: {result}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--base-url", default=os.getenv("API_BASE_URL") or "http://127.0.0.1:8000"
    )
    parser.add_argument("--pages", type=int, default=10)
    parser.add_argument("--skip-precompute", action="store_true")
    parser.add_argument("--precompute-only", action="store_true")
    args = parser.parse_args()

    # Load backend/.env into the process env (API_KEY for authenticated calls).
    sys.path.insert(0, str(BACKEND_ROOT))
    from src import settings as _settings  # noqa: F401

    if args.precompute_only:
        print("before:", request(args.base_url, "/api/cache/status"))
        precompute(args.base_url)
        print("after:", request(args.base_url, "/api/cache/status"))
        return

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
                "master_payload_pages": counts["fact_master_payload"],
                "process_payload_pages": counts["fact_process_payload"],
            },
        ),
    )
    if args.skip_precompute:
        print("after:", request(args.base_url, "/api/cache/status"))
        return

    print("precomputing response payloads")
    precompute(args.base_url)
    print("after:", request(args.base_url, "/api/cache/status"))


if __name__ == "__main__":
    main()
