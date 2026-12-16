"""Optional Silver time series, checked against the latest Gold national record."""

import math
from pathlib import Path

import duckdb

from api.repository import clean


def same_number(a, b):
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(float(a), float(b), rel_tol=1e-8, abs_tol=1e-6)


def country_history(path, gold, codes):
    result = {code: {"status": "unavailable", "rows": []} for code in codes}
    if not path or not Path(path).is_file():
        return result
    by_code = {r["code"]: r for r in gold}
    with duckdb.connect() as db:
        for code in codes:
            current = by_code.get(code)
            if not current or not current.get("last_updated"):
                continue
            cursor = db.execute(
                """SELECT date, total_cases, total_deaths, population
                   FROM read_parquet(?)
                   WHERE code = ? AND country IS NOT NULL AND continent IS NOT NULL
                     AND date <= ? ORDER BY date""",
                [str(path), code, current["last_updated"]],
            )
            rows = [
                dict(
                    zip(
                        ("date", "total_cases", "total_deaths", "population"),
                        (clean(v) for v in row),
                    )
                )
                for row in cursor.fetchall()
            ]
            if not rows or len({r["date"] for r in rows}) != len(rows):
                continue
            last = rows[-1]
            if last["date"] != current["last_updated"] or not all(
                same_number(last[k], current[k])
                for k in ("total_cases", "total_deaths", "population")
                if k in current
            ):
                result[code] = {"status": "mismatch", "rows": []}
                continue
            result[code] = {"status": "available", "rows": rows}
    return result
