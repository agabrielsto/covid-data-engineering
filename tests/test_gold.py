
import json

import duckdb
import pytest

import src.gold.build_country_indicators as gold_module
from src.gold.build_country_indicators import (
    build_country_indicators,
    build_gold_tables,
    get_latest_silver_file,
)
from src.gold.load_gold_postgres import _gold_files_from_manifest


def _published_gold_files(gold_dir):
    manifest = json.loads((gold_dir / "manifest.json").read_text())
    return {
        name: gold_dir / entry["file"]
        for name, entry in manifest["outputs"].items()
    }


def test_gold_creates_parquet_file(
    sample_covid_data,
    tmp_path
):
    silver_file = tmp_path / "silver.parquet"
    gold_file = tmp_path / "gold.parquet"

    sample_covid_data.execute(
        f"COPY covid_data TO '{silver_file}' (FORMAT PARQUET)"
    )

    total_rows = build_country_indicators(
        silver_file=silver_file,
        gold_file=gold_file
    )

    assert gold_file.exists()
    assert total_rows == 3


def test_gold_selects_latest_record(
    sample_covid_data,
    tmp_path
):
    silver_file = tmp_path / "silver.parquet"
    gold_file = tmp_path / "gold.parquet"

    sample_covid_data.execute(
        f"COPY covid_data TO '{silver_file}' (FORMAT PARQUET)"
    )

    build_country_indicators(silver_file, gold_file)

    with duckdb.connect() as connection:
        result = connection.execute(
            """
            SELECT total_cases, total_deaths, last_updated
            FROM read_parquet(?)
            WHERE code = 'BRA'
            """,
            [str(gold_file)]
        ).fetchone()

    assert result[0] == 37000000
    assert result[1] == 700000
    assert str(result[2]) == "2026-10-18"


def test_gold_calculates_indicators(
    sample_covid_data,
    tmp_path
):
    silver_file = tmp_path / "silver.parquet"
    gold_file = tmp_path / "gold.parquet"

    sample_covid_data.execute(
        f"COPY covid_data TO '{silver_file}' (FORMAT PARQUET)"
    )

    build_country_indicators(silver_file, gold_file)

    with duckdb.connect() as connection:
        result = connection.execute(
            """
            SELECT
                cases_per_million,
                deaths_per_million,
                fatality_rate
            FROM read_parquet(?)
            WHERE code = 'BRA'
            """,
            [str(gold_file)]
        ).fetchone()

    assert abs(result[0] - (37000000 / 215000000 * 1000000)) < 0.01
    assert abs(result[1] - (700000 / 215000000 * 1000000)) < 0.01
    assert abs(result[2] - (700000 / 37000000 * 100)) < 0.01


def test_gold_excludes_invalid_records(
    sample_covid_data,
    tmp_path
):
    silver_file = tmp_path / "silver.parquet"
    gold_file = tmp_path / "gold.parquet"

    sample_covid_data.execute("""
    INSERT INTO covid_data (
        country,
        code,
        continent,
        date,
        total_cases,
        total_deaths,
        population
    ) VALUES
    ('Invalid Country', NULL, 'Europe', '2026-10-18', 1000, 10, 10000),
    ('Unknown Continent', 'UNK', NULL, '2026-10-18', 1000, 10, 10000)
""")

    sample_covid_data.execute(
        f"COPY covid_data TO '{silver_file}' (FORMAT PARQUET)"
    )

    total_rows = build_country_indicators(silver_file, gold_file)

    assert total_rows == 3


def test_gold_discovers_latest_silver_file(tmp_path):
    silver_dir = tmp_path / "silver"
    silver_dir.mkdir()

    older = silver_dir / "owid_covid_silver_20261125T100000Z.parquet"
    newer = silver_dir / "owid_covid_silver_20261126T100000Z.parquet"
    ignored = silver_dir / "unrelated.parquet"

    older.touch()
    newer.touch()
    ignored.touch()

    import os
    os.utime(older, (100, 100))
    os.utime(newer, (200, 200))

    assert get_latest_silver_file(silver_dir) == newer


def test_gold_raises_when_silver_directory_is_empty(tmp_path):
    with pytest.raises(FileNotFoundError, match="No Silver Parquet files"):
        get_latest_silver_file(tmp_path)


def test_gold_builds_all_three_tables(
    sample_covid_data,
    tmp_path
):
    silver_file = tmp_path / "silver.parquet"

    sample_covid_data.execute(
        f"COPY covid_data TO '{silver_file}' (FORMAT PARQUET)"
    )

    result = build_gold_tables(silver_file=silver_file, gold_dir=tmp_path)
    output_files = _published_gold_files(tmp_path)

    assert all(path.is_file() for path in output_files.values())

    assert result == {
        "country": 3,
        "continent": 3,
        "global": 2,
    }

    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["schema_version"] == 1
    assert manifest["source"] == {
        "layer": "silver",
        "file": "silver.parquet",
        "size_bytes": silver_file.stat().st_size,
    }
    assert len(manifest["run_id"]) == 32
    assert all(
        output["file"].startswith(f"runs/{manifest['run_id']}/")
        for output in manifest["outputs"].values()
    )
    assert {name: output["rows"] for name, output in manifest["outputs"].items()} == {
        "country_indicators": 3,
        "continent_indicators": 3,
        "global_daily_metrics": 2,
    }


def test_gold_manifest_replaces_previous_run_atomically(
    sample_covid_data,
    tmp_path,
):
    silver_file = tmp_path / "silver.parquet"
    sample_covid_data.execute(
        f"COPY covid_data TO '{silver_file}' (FORMAT PARQUET)"
    )
    build_gold_tables(silver_file, gold_dir=tmp_path)
    first_manifest = json.loads((tmp_path / "manifest.json").read_text())
    first_files = _published_gold_files(tmp_path)

    build_gold_tables(silver_file, gold_dir=tmp_path)
    second_manifest = json.loads((tmp_path / "manifest.json").read_text())
    second_files = _published_gold_files(tmp_path)

    assert first_manifest["run_id"] != second_manifest["run_id"]
    assert all(path.is_file() for path in (*first_files.values(), *second_files.values()))
    assert list(tmp_path.glob(".manifest.json.*.tmp")) == []


def test_loader_resolves_all_outputs_from_published_manifest(
    sample_covid_data,
    tmp_path,
):
    silver_file = tmp_path / "silver.parquet"
    gold_dir = tmp_path / "gold"
    sample_covid_data.execute(
        f"COPY covid_data TO '{silver_file}' (FORMAT PARQUET)"
    )
    build_gold_tables(silver_file, gold_dir=gold_dir)

    resolved = _gold_files_from_manifest(gold_dir)
    expected = _published_gold_files(gold_dir)

    assert resolved == {
        "country_file": expected["country_indicators"].resolve(),
        "continent_file": expected["continent_indicators"].resolve(),
        "global_file": expected["global_daily_metrics"].resolve(),
    }


def test_failed_gold_build_keeps_previous_snapshot_published(
    sample_covid_data,
    tmp_path,
    monkeypatch,
):
    silver_file = tmp_path / "silver.parquet"
    gold_dir = tmp_path / "gold"
    sample_covid_data.execute(
        f"COPY covid_data TO '{silver_file}' (FORMAT PARQUET)"
    )
    build_gold_tables(silver_file, gold_dir=gold_dir)
    previous_manifest = (gold_dir / "manifest.json").read_text()
    previous_outputs = _published_gold_files(gold_dir)

    def fail_second_dataset(*_args, **_kwargs):
        raise RuntimeError("simulated continent build failure")

    monkeypatch.setattr(
        gold_module, "build_continent_indicators", fail_second_dataset
    )
    with pytest.raises(RuntimeError, match="simulated continent build failure"):
        build_gold_tables(silver_file, gold_dir=gold_dir)

    assert (gold_dir / "manifest.json").read_text() == previous_manifest
    assert all(path.is_file() for path in previous_outputs.values())
    assert list(gold_dir.glob(".staging-*")) == []


def test_gold_builds_continent_indicators(
    sample_covid_data,
    tmp_path
):
    silver_file = tmp_path / "silver.parquet"
    sample_covid_data.execute(
        f"COPY covid_data TO '{silver_file}' (FORMAT PARQUET)"
    )

    build_gold_tables(silver_file, gold_dir=tmp_path)
    continent_file = _published_gold_files(tmp_path)["continent_indicators"]

    with duckdb.connect() as connection:
        result = connection.execute(
            """
            SELECT
                total_cases,
                total_deaths,
                population,
                cases_per_million
            FROM read_parquet(?)
            WHERE continent = 'South America'
            """,
            [str(continent_file)]
        ).fetchone()

    assert result[0] == 37000000
    assert result[1] == 700000
    assert result[2] == 215000000
    assert abs(
        result[3] - (37000000 / 215000000 * 1000000)
    ) < 0.01


def test_gold_builds_global_daily_metrics(
    sample_covid_data,
    tmp_path
):
    silver_file = tmp_path / "silver.parquet"
    sample_covid_data.execute(
        f"COPY covid_data TO '{silver_file}' (FORMAT PARQUET)"
    )

    build_gold_tables(silver_file, gold_dir=tmp_path)
    global_file = _published_gold_files(tmp_path)["global_daily_metrics"]

    with duckdb.connect() as connection:
        result = connection.execute(
            """
            SELECT
                new_cases,
                new_deaths,
                reporting_entities,
                entities_with_cases,
                entities_with_deaths
            FROM read_parquet(?)
            WHERE date = '2026-10-18'
            """,
            [str(global_file)]
        ).fetchone()

    assert result[0] == 300000
    assert result[1] == 1700
    assert result[2] == 3
    assert result[3] == 2
    assert result[4] == 3


def test_gold_preserves_missing_daily_values(
    sample_covid_data,
    tmp_path
):
    silver_file = tmp_path / "silver.parquet"
    sample_covid_data.execute(
        f"COPY covid_data TO '{silver_file}' (FORMAT PARQUET)"
    )

    build_gold_tables(silver_file, gold_dir=tmp_path)
    global_file = _published_gold_files(tmp_path)["global_daily_metrics"]

    with duckdb.connect() as connection:
        result = connection.execute(
            """
            SELECT
                new_cases,
                entities_with_cases,
                reporting_entities
            FROM read_parquet(?)
            WHERE date = '2026-10-18'
            """,
            [str(global_file)]
        ).fetchone()

    assert result[0] == 300000
    assert result[1] == 2
    assert result[2] == 3
