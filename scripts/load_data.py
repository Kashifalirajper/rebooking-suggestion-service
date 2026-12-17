"""Load the two CSVs in data/ into Supabase. Safe to re-run: rows are upserted by primary key.

Run from the repo root:  python scripts/load_data.py
"""
import csv

import httpx

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.supabase_rest import TABLES, rest  # noqa: E402


def read_rows(path):
    """Return (complete rows, ids of incomplete rows). Empty cells become NULL."""
    good, bad = [], []
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if None in row or None in row.values():  # row cut short, or extra cells
                bad.append(next(iter(row.values())))
            else:
                good.append({k: (v if v != "" else None) for k, v in row.items()})
    return good, bad


def main():
    for table, (path, key) in TABLES.items():
        rows, bad = read_rows(path)
        url, headers = rest(table)
        headers["Prefer"] = "resolution=merge-duplicates,return=minimal"
        r = httpx.post(url, params={"on_conflict": key}, headers=headers, json=rows, timeout=60)
        if r.is_error:
            raise SystemExit(f"{table}: HTTP {r.status_code} {r.text}")
        print(f"{table}: loaded {len(rows)} rows" + (f", skipped incomplete {bad}" if bad else ""))


if __name__ == "__main__":
    main()
