"""Export public OWID-derived analytics for a read-only static preview."""

import json
import os
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import duckdb

from api.history import same_number
from api.repository import GoldRepository, build_snapshot, clean

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "static-data"


def compact(value):
    value = clean(value)
    return int(value) if isinstance(value, float) and value.is_integer() else value


def main():
    silver = os.getenv("SILVER_FILE")
    if not silver or not Path(silver).is_file():
        raise SystemExit("Configure SILVER_FILE com o Parquet Silver público.")
    snapshot = build_snapshot(GoldRepository(), ROOT / "unavailable-manifest.json")
    snapshot["source"] = "static"
    snapshot["exported_at"] = datetime.now(timezone.utc).isoformat()
    snapshot["pipeline"] = None
    countries = {c["code"]: c for c in snapshot["countries"]}
    rows = defaultdict(list)
    with duckdb.connect() as db:
        cursor = db.execute(
            """SELECT code, date, total_cases, total_deaths, population
               FROM read_parquet(?)
               WHERE country IS NOT NULL AND code IS NOT NULL AND continent IS NOT NULL
               ORDER BY code, date""",
            [silver],
        )
        while batch := cursor.fetchmany(8192):
            for code, day, cases, deaths, population in batch:
                gold = countries.get(code)
                day = clean(day)
                if gold and gold["last_updated"] and day <= gold["last_updated"]:
                    rows[code].append(
                        [day, compact(cases), compact(deaths), compact(population)]
                    )
    history = TARGET / "history"
    history.mkdir(parents=True, exist_ok=True)
    written = 0
    for code, values in rows.items():
        if not re.fullmatch(r"[A-Za-z0-9_]{1,16}", code) or not values:
            continue
        gold = countries[code]
        last = values[-1]
        valid = (
            len({r[0] for r in values}) == len(values)
            and last[0] == gold["last_updated"]
            and all(
                same_number(last[i], gold[k])
                for i, k in ((1, "total_cases"), (2, "total_deaths"), (3, "population"))
            )
        )
        if not valid:
            continue
        (history / (code + ".json")).write_text(
            json.dumps(values, separators=(",", ":"), allow_nan=False), encoding="utf-8"
        )
        written += 1
    (TARGET / "snapshot.json").write_text(
        json.dumps(
            snapshot, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ),
        encoding="utf-8",
    )
    print("Snapshot público exportado. Séries nacionais válidas:", written)


if __name__ == "__main__":
    main()
