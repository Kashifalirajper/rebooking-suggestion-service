"""Check that Supabase and OpenRouter are set up. Prints OK/FAIL per check, never the keys.

Run from the repo root:  python scripts/check_setup.py
"""
import os

import httpx

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.supabase_rest import TABLES, rest  # noqa: E402

results = []


def check(name, fn):
    try:
        results.append((name, True, fn()))
    except Exception as e:  # report every check, don't stop at the first failure
        results.append((name, False, str(e)))


def table_count(table):
    url, headers = rest(table)
    r = httpx.get(url, params={"select": "*", "limit": 1}, headers={**headers, "Prefer": "count=exact"}, timeout=30)
    r.raise_for_status()
    total = int(r.headers["content-range"].split("/")[1])
    if total == 0:
        raise ValueError("table is empty; run scripts/load_data.py")
    return f"{total} rows"


def openrouter_key():
    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        raise ValueError("OPENROUTER_API_KEY not set in .env")
    httpx.get("https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {key}"}, timeout=30).raise_for_status()
    return "key accepted"


def openrouter_model():
    model = os.getenv("OPENROUTER_MODEL")
    if not model:
        raise ValueError("OPENROUTER_MODEL not set in .env")
    r = httpx.get("https://openrouter.ai/api/v1/models", timeout=30)
    r.raise_for_status()
    if model not in {m["id"] for m in r.json()["data"]}:
        raise ValueError(f"{model} is not an OpenRouter model id")
    return model


for table in TABLES:
    check(f"Supabase table {table}", lambda t=table: table_count(t))
check("OpenRouter API key", openrouter_key)
check("OpenRouter model", openrouter_model)

for name, ok, detail in results:
    print(f"{'OK  ' if ok else 'FAIL'} {name}: {detail}")
raise SystemExit(0 if all(ok for _, ok, _ in results) else 1)
