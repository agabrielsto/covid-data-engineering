import json
import os
from uuid import uuid4

import duckdb
import pytest

from src.gold.build_country_indicators import build_gold_tables
from src.gold.load_gold_postgres import (
    load_gold_tables_into_postgres,
    load_into_postgres,
    load_parquet,
)


def test_load_parquet_reads_gold_data(tmp_path):
    gold_file = tmp_path / "gold.parquet"

    with duckdb.connect() as connection:
        connection.execute("""
            CREATE TABLE gold_test (
                country VARCHAR,
                code VARCHAR,
                continent VARCHAR,
                last_updated DATE,
                total_cases DOUBLE,
                total_deaths DOUBLE,
                population DOUBLE,
                cases_per_million DOUBLE,
                deaths_per_million DOUBLE,
                fatality_rate DOUBLE
            )
        """)

        connection.execute("""
            INSERT INTO gold_test VALUES (
                'Brazil', 'BRA', 'South America',
                '2026-10-18', 37000000, 700000,
                215000000, 172093.02, 3255.81, 1.89
            )
        """)

        connection.execute(
            f"COPY gold_test TO '{gold_file.as_posix()}' (FORMAT PARQUET)"
        )

    rows = load_parquet(gold_file)

    assert len(rows) == 1
    assert rows[0][0] == "Brazil"
    assert rows[0][1] == "BRA"
    assert rows[0][2] == "South America"

def test_load_parquet_raises_error_when_file_not_found(tmp_path):
    gold_file = tmp_path / "nonexistent.parquet"

    with pytest.raises(FileNotFoundError):
        load_parquet(gold_file)


def test_load_into_postgres():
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
        pytest.skip(
            f"PostgreSQL integration test requires environment variables: {missing_vars}"
        )

    psycopg = pytest.importorskip(
        "psycopg",
        reason="PostgreSQL integration test requires a working psycopg installation",
        exc_type=ImportError,
    )

    rows = [
        (
            "Brazil", "BRA", "South America",
            "2026-10-18", 37000000, 700000,
            215000000, 172093.02, 3255.81, 1.89
        )
    ]

    with psycopg.connect(
        host=os.getenv("PG_HOST"),
        port=os.getenv("PG_PORT"),
        dbname=os.getenv("PG_DATABASE"),
        user=os.getenv("PG_USER"),
        password=os.getenv("PG_PASSWORD")
    ) as connection:

        try:
            total_rows = load_into_postgres(
                rows,
                connection=connection,
                schema_name="test_gold"
            )

            assert total_rows == 1

            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT country, code FROM test_gold.country_indicators"
                )
                result = cursor.fetchone()

            assert result == ("Brazil", "BRA")

        finally:
            connection.rollback()


@pytest.fixture
def postgres_connection():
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
        pytest.skip(
            f"Missing PostgreSQL variables: {missing_vars}"
        )

    psycopg = pytest.importorskip(
        "psycopg",
        exc_type=ImportError,
    )

    with psycopg.connect(
        host=os.getenv("PG_HOST"),
        port=os.getenv("PG_PORT"),
        dbname=os.getenv("PG_DATABASE"),
        user=os.getenv("PG_USER"),
        password=os.getenv("PG_PASSWORD"),
    ) as connection:

        # Start an outer transaction so that all test
        # changes can be rolled back at the end.
        connection.execute("SELECT 1")

        try:
            yield connection
        finally:
            connection.rollback()


@pytest.fixture
def test_schema():
    return f"test_gold_{uuid4().hex[:12]}"


@pytest.fixture
def gold_files(tmp_path, sample_covid_data):
    silver_file = tmp_path / "silver.parquet"
    gold_dir = tmp_path / "gold"

    sample_covid_data.execute(
        f"""
        COPY covid_data
        TO '{silver_file.as_posix()}'
        (FORMAT PARQUET)
        """
    )

    build_gold_tables(silver_file, gold_dir=gold_dir)
    manifest = json.loads((gold_dir / "manifest.json").read_text())
    country_file = gold_dir / manifest["outputs"]["country_indicators"]["file"]
    continent_file = gold_dir / manifest["outputs"]["continent_indicators"]["file"]
    global_file = gold_dir / manifest["outputs"]["global_daily_metrics"]["file"]

    return {
        "country_file": country_file,
        "continent_file": continent_file,
        "global_file": global_file,
        "gold_dir": gold_dir,
    }


def _read_test_table(connection, schema_name, table_name):
    from psycopg import sql

    with connection.cursor() as cursor:
        cursor.execute(
            sql.SQL("SELECT * FROM {} ORDER BY 1").format(
                sql.Identifier(schema_name, table_name)
            )
        )

        return cursor.fetchall()


def test_load_all_gold_tables(
    gold_files,
    postgres_connection,
    test_schema,
):
    results = load_gold_tables_into_postgres(
        gold_dir=gold_files["gold_dir"],
        connection=postgres_connection,
        schema_name=test_schema,
    )

    assert results == {
        "country_indicators": 3,
        "continent_indicators": 3,
        "global_daily_metrics": 2,
    }

    for table_name, expected_rows in results.items():
        rows = _read_test_table(
            postgres_connection,
            test_schema,
            table_name,
        )

        assert len(rows) == expected_rows


def test_gold_load_is_idempotent(
    gold_files,
    postgres_connection,
    test_schema,
):
    def load():
        return load_gold_tables_into_postgres(
            **gold_files,
            connection=postgres_connection,
            schema_name=test_schema,
        )

    first_result = load()

    first_snapshot = {
        table_name: _read_test_table(
            postgres_connection,
            test_schema,
            table_name,
        )
        for table_name in first_result
    }

    second_result = load()

    assert first_result == second_result

    for table_name, expected_rows in first_snapshot.items():
        assert _read_test_table(
            postgres_connection,
            test_schema,
            table_name,
        ) == expected_rows


def test_gold_load_rolls_back_on_failure(
    gold_files,
    postgres_connection,
    test_schema,
    tmp_path,
):
    from psycopg import errors

    results = load_gold_tables_into_postgres(
        **gold_files,
        connection=postgres_connection,
        schema_name=test_schema,
    )

    original_data = {
        table_name: _read_test_table(
            postgres_connection,
            test_schema,
            table_name,
        )
        for table_name in results
    }

    changed_country = tmp_path / "changed_country.parquet"
    changed_continent = tmp_path / "changed_continent.parquet"
    invalid_global = tmp_path / "invalid_global.parquet"

    with duckdb.connect() as connection:
        connection.execute(
            """
            CREATE TABLE changed_country AS
            SELECT * REPLACE (
                total_cases + 1000 AS total_cases
            )
            FROM read_parquet(?)
            """,
            [str(gold_files["country_file"])],
        )

        connection.execute(
            """
            CREATE TABLE changed_continent AS
            SELECT * REPLACE (
                total_cases + 1000 AS total_cases
            )
            FROM read_parquet(?)
            """,
            [str(gold_files["continent_file"])],
        )

        connection.execute(
            """
            CREATE TABLE invalid_global AS
            SELECT * FROM read_parquet(?)
            """,
            [str(gold_files["global_file"])],
        )

        # Duplicate a date to violate the primary key.
        connection.execute("""
            INSERT INTO invalid_global
            SELECT * FROM invalid_global LIMIT 1
        """)

        for table_name, file_path in (
            ("changed_country", changed_country),
            ("changed_continent", changed_continent),
            ("invalid_global", invalid_global),
        ):
            connection.execute(
                f"""
                COPY {table_name}
                TO '{file_path.as_posix()}'
                (FORMAT PARQUET)
                """
            )

    with pytest.raises(errors.UniqueViolation):
        load_gold_tables_into_postgres(
            country_file=changed_country,
            continent_file=changed_continent,
            global_file=invalid_global,
            connection=postgres_connection,
            schema_name=test_schema,
        )

    for table_name, expected_rows in original_data.items():
        assert _read_test_table(
            postgres_connection,
            test_schema,
            table_name,
        ) == expected_rows


def test_gold_load_preserves_nulls(
    gold_files,
    postgres_connection,
    test_schema,
    tmp_path,
):
    from psycopg import sql

    nullable_global = tmp_path / "nullable_global.parquet"

    with duckdb.connect() as connection:
        connection.execute(
            """
            CREATE TABLE nullable_global AS
            SELECT * REPLACE (
                CAST(NULL AS DOUBLE) AS new_cases
            )
            FROM read_parquet(?)
            """,
            [str(gold_files["global_file"])],
        )

        connection.execute(
            f"""
            COPY nullable_global
            TO '{nullable_global.as_posix()}'
            (FORMAT PARQUET)
            """
        )

    load_gold_tables_into_postgres(
        country_file=gold_files["country_file"],
        continent_file=gold_files["continent_file"],
        global_file=nullable_global,
        connection=postgres_connection,
        schema_name=test_schema,
    )

    with postgres_connection.cursor() as cursor:
        cursor.execute(
            sql.SQL("""
                SELECT COUNT(*), COUNT(new_cases)
                FROM {}
            """).format(
                sql.Identifier(
                    test_schema,
                    "global_daily_metrics",
                )
            )
        )

        assert cursor.fetchone() == (2, 0)


def test_gold_load_rejects_empty_dataset(
    gold_files,
    postgres_connection,
    test_schema,
    tmp_path,
):
    results = load_gold_tables_into_postgres(
        **gold_files,
        connection=postgres_connection,
        schema_name=test_schema,
    )

    original_data = {
        table_name: _read_test_table(
            postgres_connection,
            test_schema,
            table_name,
        )
        for table_name in results
    }

    empty_global = tmp_path / "empty_global.parquet"

    with duckdb.connect() as connection:
        connection.execute(
            """
            CREATE TABLE empty_global AS
            SELECT * FROM read_parquet(?)
            WHERE FALSE
            """,
            [str(gold_files["global_file"])],
        )

        connection.execute(
            f"""
            COPY empty_global
            TO '{empty_global.as_posix()}'
            (FORMAT PARQUET)
            """
        )

    with pytest.raises(ValueError, match="empty"):
        load_gold_tables_into_postgres(
            country_file=gold_files["country_file"],
            continent_file=gold_files["continent_file"],
            global_file=empty_global,
            connection=postgres_connection,
            schema_name=test_schema,
        )

    for table_name, expected_rows in original_data.items():
        assert _read_test_table(
            postgres_connection,
            test_schema,
            table_name,
        ) == expected_rows
