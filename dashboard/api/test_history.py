from pathlib import Path

import duckdb

from api.history import country_history


def test_history_requires_gold_match(tmp_path):
    path = tmp_path / "silver.parquet"
    escaped = path.as_posix().replace("'", "''")
    with duckdb.connect() as db:
        db.execute(f"""COPY (
            SELECT * FROM (VALUES
              ('BRA','Brasil','South America',DATE '2022-01-01',10.0,1.0,100.0),
              ('BRA','Brasil','South America',DATE '2022-01-02',20.0,2.0,100.0)
            ) t(code,country,continent,date,total_cases,total_deaths,population)
        ) TO '{escaped}' (FORMAT PARQUET)""")
    gold = [
        {
            "code": "BRA",
            "last_updated": "2022-01-02",
            "total_cases": 20.0,
            "total_deaths": 2.0,
        }
    ]
    result = country_history(path, gold, ["BRA"])
    assert result["BRA"]["status"] == "available"
    assert len(result["BRA"]["rows"]) == 2
    gold[0]["total_cases"] = 21.0
    assert country_history(path, gold, ["BRA"])["BRA"]["status"] == "mismatch"


def test_missing_silver_is_explicit(tmp_path):
    result = country_history(
        Path(tmp_path) / "missing.parquet", [{"code": "BRA"}], ["BRA"]
    )
    assert result["BRA"] == {"status": "unavailable", "rows": []}
