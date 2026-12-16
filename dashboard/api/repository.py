"""Read the three published Gold datasets without changing the pipeline."""

import json
import math
import os
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

import duckdb
import pg8000.dbapi

GOLD_DIR = Path(__file__).resolve().parents[2] / "data" / "gold"
COLUMNS = {
    "country_indicators": (
        "country",
        "code",
        "continent",
        "last_updated",
        "total_cases",
        "total_deaths",
        "population",
        "cases_per_million",
        "deaths_per_million",
        "fatality_rate",
    ),
    "continent_indicators": (
        "continent",
        "last_updated",
        "total_cases",
        "total_deaths",
        "population",
        "cases_per_million",
        "deaths_per_million",
        "fatality_rate",
        "reporting_entities",
        "entities_with_cases",
        "entities_with_deaths",
    ),
    "global_daily_metrics": (
        "date",
        "new_cases",
        "new_deaths",
        "reporting_entities",
        "entities_with_cases",
        "entities_with_deaths",
    ),
}


def clean(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def read_manifest(path):
    """Only return the lineage fields shown by the UI. A manifest is not proof of a DB load."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("schema_version") != 1:
            return None
        return {
            "run_id": str(data["run_id"])[:128],
            "generated_at": str(data["generated_at"])[:64],
            "source_layer": str(data.get("source", {}).get("layer", "unknown"))[:64],
            "outputs": {
                name: {"rows": int(data["outputs"][name]["rows"])} for name in COLUMNS
            },
        }
    except OSError, ValueError, KeyError, TypeError, AttributeError:
        return None


class GoldRepository:
    def __init__(self, source=None, gold_dir=None):
        self.source = source or os.getenv("DATA_SOURCE", "postgres")
        self.gold_dir = Path(gold_dir or os.getenv("GOLD_DIR", GOLD_DIR)).resolve()

    @contextmanager
    def connection(self):
        if self.source == "postgres":
            conn = pg8000.dbapi.connect(
                host=os.getenv("PG_HOST", "localhost"),
                port=int(os.getenv("PG_PORT", "5432")),
                database=os.getenv("PG_DATABASE", "covid_dw"),
                user=os.getenv("PG_USER", "dashboard_reader"),
                password=os.getenv("PG_PASSWORD", ""),
                timeout=4,
            )
            try:
                cursor = conn.cursor()
                cursor.execute(
                    "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
                )
                cursor.execute("SET LOCAL statement_timeout = '8s'")
                yield conn
            finally:
                conn.rollback()
                conn.close()
        elif self.source == "parquet":
            manifest = json.loads(
                (self.gold_dir / "manifest.json").read_text(encoding="utf-8")
            )
            if manifest.get("schema_version") != 1:
                raise ValueError("Unsupported Gold manifest")
            with duckdb.connect() as conn:
                for name in COLUMNS:
                    path = (self.gold_dir / manifest["outputs"][name]["file"]).resolve()
                    if not path.is_relative_to(self.gold_dir) or not path.is_file():
                        raise ValueError("Invalid Gold output")
                    conn.read_parquet(str(path)).create_view(name)
                yield conn
        else:
            raise ValueError("Unsupported data source")

    def snapshot(self):
        result = {}
        with self.connection() as conn:
            for table, columns in COLUMNS.items():
                name = f"gold.{table}" if self.source == "postgres" else table
                order = {
                    "country_indicators": "country",
                    "continent_indicators": "continent",
                    "global_daily_metrics": "date",
                }[table]
                fields = ", ".join(f'"{col}"' for col in columns)
                cursor = conn.cursor() if self.source == "postgres" else conn
                cursor.execute(f'SELECT {fields} FROM {name} ORDER BY "{order}"')
                rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
                result[table] = [
                    {key: clean(value) for key, value in row.items()} for row in rows
                ]
        for table, key in (
            ("country_indicators", "code"),
            ("continent_indicators", "continent"),
            ("global_daily_metrics", "date"),
        ):
            keys = [row[key] for row in result[table]]
            if None in keys or len(keys) != len(set(keys)):
                raise ValueError(f"Invalid key in {table}")
        return result


def sum_present(rows, key):
    values = [row[key] for row in rows if row[key] is not None]
    return sum(values) if values else None


def paired_rate(rows, numerator, denominator, multiplier):
    pairs = [r for r in rows if r[numerator] is not None and r[denominator] is not None]
    top, bottom = sum_present(pairs, numerator), sum_present(pairs, denominator)
    return top / bottom * multiplier if bottom else None


def quality(rows, columns, key):
    return {
        "rows": len(rows),
        "distinct_keys": len({r[key] for r in rows}),
        "nulls": {col: sum(r[col] is None for r in rows) for col in columns},
    }


def build_snapshot(repository, manifest_path):
    tables = repository.snapshot()
    countries = tables["country_indicators"]
    daily = tables["global_daily_metrics"]
    overview = {
        "total_cases": sum_present(countries, "total_cases"),
        "total_deaths": sum_present(countries, "total_deaths"),
        "population": sum_present(countries, "population"),
        "cases_per_million": paired_rate(
            countries, "total_cases", "population", 1_000_000
        ),
        "deaths_per_million": paired_rate(
            countries, "total_deaths", "population", 1_000_000
        ),
        "fatality_rate": paired_rate(countries, "total_deaths", "total_cases", 100),
        "countries": len(countries),
        "continents": len(tables["continent_indicators"]),
        "last_observation": max(
            (r["last_updated"] for r in countries if r["last_updated"]), default=None
        ),
    }
    return {
        "source": repository.source,
        "overview": overview,
        "countries": countries,
        "continents": tables["continent_indicators"],
        "daily": daily,
        "quality": {
            "countries": quality(countries, COLUMNS["country_indicators"], "code"),
            "continents": quality(
                tables["continent_indicators"],
                COLUMNS["continent_indicators"],
                "continent",
            ),
            "daily": quality(daily, COLUMNS["global_daily_metrics"], "date"),
        },
        "pipeline": read_manifest(manifest_path),
    }
