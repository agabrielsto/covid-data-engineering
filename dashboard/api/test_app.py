import json

import duckdb
import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from api.repository import GoldRepository


@pytest.fixture
def gold_dir(tmp_path):
    # Dados sintéticos restritos aos testes de contrato.
    with duckdb.connect() as db:
        queries = {
            "country_indicators": """
                SELECT * FROM (VALUES
                  ('Brasil','BRA','South America', DATE '2022-01-02', 100.0, 5.0, 1000.0, 100000.0, 5000.0, 5.0),
                  ('Chile','CHL','South America', DATE '2022-01-01', 50.0, NULL, 500.0, 100000.0, NULL, NULL)
                ) t(country, code, continent, last_updated, total_cases, total_deaths, population, cases_per_million, deaths_per_million, fatality_rate)
            """,
            "continent_indicators": """
                SELECT 'South America' continent, DATE '2022-01-02' last_updated,
                150.0 total_cases, 5.0 total_deaths, 1500.0 population,
                100000.0 cases_per_million, 3333.0 deaths_per_million, 3.33 fatality_rate,
                2 reporting_entities, 2 entities_with_cases, 1 entities_with_deaths
            """,
            "global_daily_metrics": """
                SELECT * FROM (VALUES
                  (DATE '2022-01-01', 4.0, 1.0, 2, 2, 1),
                  (DATE '2022-01-02', 6.0, NULL, 2, 2, 0)
                ) t(date, new_cases, new_deaths, reporting_entities, entities_with_cases, entities_with_deaths)
            """,
        }
        for name, query in queries.items():
            path = (tmp_path / f"{name}.parquet").as_posix().replace("'", "''")
            db.execute(f"COPY ({query}) TO '{path}' (FORMAT PARQUET)")
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "run_id": "test-run",
                "generated_at": "2022-01-03T00:00:00+00:00",
                "source": {"layer": "silver", "file": "test.parquet"},
                "outputs": {
                    "country_indicators": {
                        "file": "country_indicators.parquet",
                        "rows": 2,
                    },
                    "continent_indicators": {
                        "file": "continent_indicators.parquet",
                        "rows": 1,
                    },
                    "global_daily_metrics": {
                        "file": "global_daily_metrics.parquet",
                        "rows": 2,
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    return tmp_path


def test_snapshot_uses_gold_and_preserves_missing_values(gold_dir):
    client = TestClient(
        create_app(
            GoldRepository("parquet", gold_dir=gold_dir), gold_dir / "manifest.json"
        )
    )
    response = client.get("/api/snapshot")
    assert response.status_code == 200
    body = response.json()
    assert body["overview"]["total_cases"] == 150
    assert body["overview"]["fatality_rate"] == 5
    assert body["overview"]["deaths_per_million"] == 5000
    assert body["countries"][1]["total_deaths"] is None
    assert body["daily"][1]["new_deaths"] is None
    assert body["daily"][1]["date"] == "2022-01-02"
    assert body["quality"]["countries"]["nulls"]["total_deaths"] == 1
    assert body["pipeline"]["run_id"] == "test-run"


def test_unavailable_source_returns_safe_error(tmp_path):
    client = TestClient(
        create_app(
            GoldRepository("parquet", gold_dir=tmp_path), tmp_path / "missing.json"
        )
    )
    response = client.get("/api/snapshot")
    assert response.status_code == 503
    assert str(tmp_path) not in response.text


def test_duplicate_keys_are_rejected(gold_dir):
    with duckdb.connect() as db:
        path = (gold_dir / "country_indicators.parquet").as_posix().replace("'", "''")
        dest = (gold_dir / "duplicate.parquet").as_posix().replace("'", "''")
        db.execute(
            f"COPY (SELECT * FROM read_parquet('{path}') UNION ALL SELECT * FROM read_parquet('{path}')) TO '{dest}' (FORMAT PARQUET)"
        )
    (gold_dir / "country_indicators.parquet").write_bytes(
        (gold_dir / "duplicate.parquet").read_bytes()
    )
    client = TestClient(
        create_app(
            GoldRepository("parquet", gold_dir=gold_dir), gold_dir / "manifest.json"
        )
    )
    assert client.get("/api/snapshot").status_code == 503
