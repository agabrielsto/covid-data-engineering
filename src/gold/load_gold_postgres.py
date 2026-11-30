
import os
from pathlib import Path

import duckdb
from dotenv import load_dotenv

from src.utils.observability import get_logger, log_stage


ENV_FILE = Path(__file__).resolve().parents[2] / ".env"

load_dotenv(dotenv_path=ENV_FILE, override=True)

GOLD_DIR = Path("data/gold")

GOLD_FILE = GOLD_DIR / "country_indicators.parquet"
CONTINENT_GOLD_FILE = GOLD_DIR / "continent_indicators.parquet"
GLOBAL_GOLD_FILE = GOLD_DIR / "global_daily_metrics.parquet"

TABLE_NAME = "gold.country_indicators"

logger = get_logger(__name__)


COUNTRY_COLUMNS = (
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
)

CONTINENT_COLUMNS = (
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
)

GLOBAL_COLUMNS = (
    "date",
    "new_cases",
    "new_deaths",
    "reporting_entities",
    "entities_with_cases",
    "entities_with_deaths",
)


COUNTRY_DDL = """
    country VARCHAR NOT NULL,
    code VARCHAR PRIMARY KEY,
    continent VARCHAR NOT NULL,
    last_updated DATE,
    total_cases DOUBLE PRECISION,
    total_deaths DOUBLE PRECISION,
    population DOUBLE PRECISION,
    cases_per_million DOUBLE PRECISION,
    deaths_per_million DOUBLE PRECISION,
    fatality_rate DOUBLE PRECISION
"""

CONTINENT_DDL = """
    continent VARCHAR PRIMARY KEY,
    last_updated DATE,
    total_cases DOUBLE PRECISION,
    total_deaths DOUBLE PRECISION,
    population DOUBLE PRECISION,
    cases_per_million DOUBLE PRECISION,
    deaths_per_million DOUBLE PRECISION,
    fatality_rate DOUBLE PRECISION,
    reporting_entities BIGINT,
    entities_with_cases BIGINT,
    entities_with_deaths BIGINT
"""

GLOBAL_DDL = """
    date DATE PRIMARY KEY,
    new_cases DOUBLE PRECISION,
    new_deaths DOUBLE PRECISION,
    reporting_entities BIGINT,
    entities_with_cases BIGINT,
    entities_with_deaths BIGINT
"""


def _read_parquet(gold_file, columns):
    gold_file = Path(gold_file)

    if not gold_file.exists():
        raise FileNotFoundError(
            f"Gold file not found: {gold_file}"
        )

    selected_columns = ", ".join(
        f'"{column}"' for column in columns
    )

    with duckdb.connect() as connection:
        rows = connection.execute(
            f"""
            SELECT {selected_columns}
            FROM read_parquet(?)
            """,
            [str(gold_file)]
        ).fetchall()

    logger.info(
        "event=gold_read_metrics rows_read=%d source_file=%s",
        len(rows),
        gold_file,
    )

    print(f"{gold_file.name}: {len(rows):,} records read")

    return rows


def load_parquet(gold_file: Path = GOLD_FILE):
    return _read_parquet(gold_file, COUNTRY_COLUMNS)


def load_continent_parquet(
    gold_file: Path = CONTINENT_GOLD_FILE
):
    return _read_parquet(gold_file, CONTINENT_COLUMNS)


def load_global_parquet(
    gold_file: Path = GLOBAL_GOLD_FILE
):
    return _read_parquet(gold_file, GLOBAL_COLUMNS)


def _connect_postgres():
    import psycopg

    required_vars = [
        "PG_HOST",
        "PG_PORT",
        "PG_DATABASE",
        "PG_USER",
        "PG_PASSWORD",
    ]

    missing_vars = [
        var for var in required_vars
        if not os.getenv(var)
    ]

    if missing_vars:
        raise EnvironmentError(
            f"Missing environment variables: {missing_vars}"
        )

    return psycopg.connect(
        host=os.getenv("PG_HOST"),
        port=os.getenv("PG_PORT"),
        dbname=os.getenv("PG_DATABASE"),
        user=os.getenv("PG_USER"),
        password=os.getenv("PG_PASSWORD"),
    )


def _load_table(
    rows,
    connection,
    schema_name,
    table_name,
    columns,
    ddl,
):
    from psycopg import sql

    schema_identifier = sql.Identifier(schema_name)

    table_identifier = sql.Identifier(
        schema_name,
        table_name,
    )

    column_identifiers = sql.SQL(", ").join(
        sql.Identifier(column)
        for column in columns
    )

    placeholders = sql.SQL(", ").join(
        sql.Placeholder()
        for _ in columns
    )

    with connection.cursor() as cursor:
        cursor.execute(
            sql.SQL(
                "CREATE SCHEMA IF NOT EXISTS {}"
            ).format(schema_identifier)
        )

        cursor.execute(
            sql.SQL(
                "CREATE TABLE IF NOT EXISTS {} ({})"
            ).format(
                table_identifier,
                sql.SQL(ddl),
            )
        )

        cursor.execute(
            sql.SQL(
                "TRUNCATE TABLE {}"
            ).format(table_identifier)
        )

        cursor.executemany(
            sql.SQL("""
                INSERT INTO {} ({})
                VALUES ({})
            """).format(
                table_identifier,
                column_identifiers,
                placeholders,
            ),
            rows,
        )

        cursor.execute(
            sql.SQL(
                "SELECT COUNT(*) FROM {}"
            ).format(table_identifier)
        )

        total_rows = cursor.fetchone()[0]

    if total_rows != len(rows):
        raise RuntimeError(
            f"Row count mismatch for "
            f"{schema_name}.{table_name}: "
            f"expected={len(rows)}, actual={total_rows}"
        )

    logger.info(
        "event=postgres_load_metrics "
        "rows_loaded=%d table=%s.%s",
        total_rows,
        schema_name,
        table_name,
    )

    print(
        f"{schema_name}.{table_name}: "
        f"{total_rows:,} records loaded"
    )

    return total_rows


def load_into_postgres(
    rows,
    connection=None,
    schema_name="gold",
    table_name="country_indicators",
):
    if connection is None:
        with _connect_postgres() as connection:
            return load_into_postgres(
                rows,
                connection,
                schema_name,
                table_name,
            )

    return _load_table(
        rows,
        connection,
        schema_name,
        table_name,
        COUNTRY_COLUMNS,
        COUNTRY_DDL,
    )


def load_gold_tables_into_postgres(
    country_file=GOLD_FILE,
    continent_file=CONTINENT_GOLD_FILE,
    global_file=GLOBAL_GOLD_FILE,
    connection=None,
    schema_name="gold",
):
    with log_stage(logger, "read_gold_parquets"):
        country_rows = load_parquet(country_file)
        continent_rows = load_continent_parquet(continent_file)
        global_rows = load_global_parquet(global_file)

    datasets = (
        (
            "country_indicators",
            country_rows,
            COUNTRY_COLUMNS,
            COUNTRY_DDL,
        ),
        (
            "continent_indicators",
            continent_rows,
            CONTINENT_COLUMNS,
            CONTINENT_DDL,
        ),
        (
            "global_daily_metrics",
            global_rows,
            GLOBAL_COLUMNS,
            GLOBAL_DDL,
        ),
    )

    for table_name, rows, _, _ in datasets:
        if not rows:
            raise ValueError(
                f"Gold dataset is empty: {table_name}"
            )

    def load_all(active_connection):
        results = {}

        with active_connection.transaction():
            for table_name, rows, columns, ddl in datasets:
                with log_stage(
                    logger,
                    f"load_{table_name}",
                ):
                    results[table_name] = _load_table(
                        rows,
                        active_connection,
                        schema_name,
                        table_name,
                        columns,
                        ddl,
                    )

        return results

    if connection is None:
        with _connect_postgres() as connection:
            return load_all(connection)

    return load_all(connection)


def main():
    try:
        with log_stage(logger, "postgres_load_pipeline"):
            results = load_gold_tables_into_postgres()

        print("\nGold to PostgreSQL load summary:")

        for table_name, total_rows in results.items():
            print(f"  {table_name}: {total_rows:,} records")

        print(
            "\nGold to PostgreSQL pipeline "
            "completed successfully."
        )

    except Exception:
        logger.exception(
            "event=pipeline_failed pipeline=postgres_load"
        )
        raise


if __name__ == "__main__":
    main()
