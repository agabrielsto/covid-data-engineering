
import shutil
from pathlib import Path
from uuid import uuid4

import duckdb

from src.utils.lineage import write_lineage_manifest
from src.utils.observability import get_logger, log_stage

SILVER_DIR = Path("data/silver")
SILVER_PATTERN = "owid_covid_silver_*.parquet"

GOLD_DIR = Path("data/gold")
GOLD_FILE = GOLD_DIR / "country_indicators.parquet"
CONTINENT_GOLD_FILE = GOLD_DIR / "continent_indicators.parquet"
GLOBAL_GOLD_FILE = GOLD_DIR / "global_daily_metrics.parquet"

logger = get_logger(__name__)


def get_latest_silver_file(silver_dir: Path = SILVER_DIR) -> Path:
    """Return the most recently modified Silver Parquet file."""
    silver_dir = Path(silver_dir)
    candidates = list(silver_dir.glob(SILVER_PATTERN))

    if not candidates:
        raise FileNotFoundError(
            f"No Silver Parquet files found in: {silver_dir}"
        )

    return max(candidates, key=lambda path: path.stat().st_mtime)


def _resolve_silver_file(silver_file: Path | None) -> Path:
    silver_file = (
        get_latest_silver_file()
        if silver_file is None
        else Path(silver_file)
    )

    if not silver_file.exists():
        raise FileNotFoundError(
            f"Silver dataset not found: {silver_file}"
        )

    return silver_file


def _sql_path(path: Path) -> str:
    return path.resolve().as_posix().replace("'", "''")


def build_country_indicators(
    silver_file: Path | None = None,
    gold_file: Path = GOLD_FILE
):
    silver_file = _resolve_silver_file(silver_file)
    gold_file = Path(gold_file)

    gold_file.parent.mkdir(parents=True, exist_ok=True)

    silver_path = _sql_path(silver_file)
    gold_path = _sql_path(gold_file)

    logger.info(
        "event=gold_country_transform_started source_file=%s",
        silver_file,
    )

    query = f"""
        COPY (
            WITH national_data AS (
                SELECT *
                FROM read_parquet('{silver_path}')
                WHERE country IS NOT NULL
                  AND code IS NOT NULL
                  AND continent IS NOT NULL
            ),

            latest_data AS (
                SELECT *
                FROM national_data
                QUALIFY ROW_NUMBER() OVER (
                    PARTITION BY code
                    ORDER BY date DESC
                ) = 1
            )

            SELECT
                country,
                code,
                continent,
                date AS last_updated,
                total_cases,
                total_deaths,
                population,

                total_cases / NULLIF(population, 0)
                    * 1000000 AS cases_per_million,

                total_deaths / NULLIF(population, 0)
                    * 1000000 AS deaths_per_million,

                total_deaths / NULLIF(total_cases, 0)
                    * 100 AS fatality_rate

            FROM latest_data
        )
        TO '{gold_path}'
        (FORMAT PARQUET, COMPRESSION ZSTD);
    """

    with duckdb.connect() as connection:
        connection.execute(query)

        total_rows = connection.execute(
            f"""
            SELECT COUNT(*)
            FROM read_parquet('{gold_path}')
            """
        ).fetchone()[0]

    logger.info(
        "event=gold_build_metrics countries=%d output_file=%s source_file=%s",
        total_rows,
        gold_file,
        silver_file,
    )

    return total_rows


def build_continent_indicators(
    country_file: Path = GOLD_FILE,
    continent_file: Path = CONTINENT_GOLD_FILE,
):
    """Build continent indicators from national Gold records."""
    country_file = Path(country_file)
    continent_file = Path(continent_file)

    if not country_file.exists():
        raise FileNotFoundError(
            f"Country Gold file not found: {country_file}"
        )

    continent_file.parent.mkdir(parents=True, exist_ok=True)

    country_path = _sql_path(country_file)
    continent_path = _sql_path(continent_file)

    query = f"""
        COPY (
            SELECT
                continent,
                MAX(last_updated) AS last_updated,

                SUM(total_cases) AS total_cases,
                SUM(total_deaths) AS total_deaths,
                SUM(population) AS population,

                SUM(total_cases)
                    / NULLIF(SUM(population), 0)
                    * 1000000 AS cases_per_million,

                SUM(total_deaths)
                    / NULLIF(SUM(population), 0)
                    * 1000000 AS deaths_per_million,

                SUM(total_deaths)
                    / NULLIF(SUM(total_cases), 0)
                    * 100 AS fatality_rate,

                COUNT(*) AS reporting_entities,

                COUNT(total_cases) AS entities_with_cases,

                COUNT(total_deaths) AS entities_with_deaths

            FROM read_parquet('{country_path}')
            GROUP BY continent
        )
        TO '{continent_path}'
        (FORMAT PARQUET, COMPRESSION ZSTD);
    """

    with duckdb.connect() as connection:
        connection.execute(query)

        total_rows = connection.execute(
            f"""
            SELECT COUNT(*)
            FROM read_parquet('{continent_path}')
            """
        ).fetchone()[0]

    logger.info(
        "event=gold_continent_metrics continents=%d output_file=%s",
        total_rows,
        continent_file,
    )

    return total_rows


def build_global_daily_metrics(
    silver_file: Path,
    global_file: Path = GLOBAL_GOLD_FILE,
):
    """Build daily global metrics from national Silver records."""
    silver_file = _resolve_silver_file(silver_file)
    global_file = Path(global_file)

    global_file.parent.mkdir(parents=True, exist_ok=True)

    silver_path = _sql_path(silver_file)
    global_path = _sql_path(global_file)

    query = f"""
        COPY (
            SELECT
                src.date,

                SUM(src.new_cases) AS new_cases,
                SUM(src.new_deaths) AS new_deaths,

                COUNT(*) AS reporting_entities,

                COUNT(src.new_cases) AS entities_with_cases,
                COUNT(src.new_deaths) AS entities_with_deaths

            FROM read_parquet('{silver_path}') AS src

            WHERE src.country IS NOT NULL
              AND src.code IS NOT NULL
              AND src.continent IS NOT NULL

            GROUP BY src.date
            ORDER BY src.date
        )
        TO '{global_path}'
        (FORMAT PARQUET, COMPRESSION ZSTD);
    """

    with duckdb.connect() as connection:
        connection.execute(query)

        total_rows = connection.execute(
            f"""
            SELECT COUNT(*)
            FROM read_parquet('{global_path}')
            """
        ).fetchone()[0]

    logger.info(
        "event=gold_global_metrics days=%d output_file=%s",
        total_rows,
        global_file,
    )

    return total_rows


def build_gold_tables(
    silver_file: Path | None = None,
    gold_dir: Path = GOLD_DIR,
):
    """Build and publish one coherent Gold snapshot."""
    silver_file = _resolve_silver_file(silver_file)
    run_id = uuid4().hex
    output_root = Path(gold_dir)
    stage_directory = output_root / f".staging-{run_id}"
    final_directory = output_root / "runs" / run_id
    stage_directory.mkdir(parents=True, exist_ok=False)
    country_file = stage_directory / "country_indicators.parquet"
    continent_file = stage_directory / "continent_indicators.parquet"
    global_file = stage_directory / "global_daily_metrics.parquet"
    manifest_path = output_root / "manifest.json"

    try:
        with log_stage(logger, "build_gold_country"):
            country_rows = build_country_indicators(
                silver_file=silver_file,
                gold_file=country_file,
            )

        with log_stage(logger, "build_gold_continent"):
            continent_rows = build_continent_indicators(
                country_file=country_file,
                continent_file=continent_file,
            )

        with log_stage(logger, "build_gold_global_daily"):
            global_rows = build_global_daily_metrics(
                silver_file=silver_file,
                global_file=global_file,
            )

        result = {
            "country": country_rows,
            "continent": continent_rows,
            "global": global_rows,
        }

        logger.info(
            "event=gold_pipeline_metrics countries=%d continents=%d days=%d",
            country_rows,
            continent_rows,
            global_rows,
        )

        final_directory.parent.mkdir(parents=True, exist_ok=True)
        stage_directory.replace(final_directory)
        output_root = output_root.resolve()
        output_files = {
            "country_indicators": final_directory / "country_indicators.parquet",
            "continent_indicators": final_directory / "continent_indicators.parquet",
            "global_daily_metrics": final_directory / "global_daily_metrics.parquet",
        }
        output_names = {
            name: file_path.resolve().relative_to(output_root).as_posix()
            for name, file_path in output_files.items()
        }

        manifest = write_lineage_manifest(
            manifest_path,
            run_id=run_id,
            source={
                "layer": "silver",
                "file": silver_file.name,
                "size_bytes": silver_file.stat().st_size,
            },
            outputs={
                "country_indicators": {
                    "file": output_names["country_indicators"],
                    "rows": country_rows,
                },
                "continent_indicators": {
                    "file": output_names["continent_indicators"],
                    "rows": continent_rows,
                },
                "global_daily_metrics": {
                    "file": output_names["global_daily_metrics"],
                    "rows": global_rows,
                },
            },
        )
    except Exception:
        shutil.rmtree(stage_directory, ignore_errors=True)
        shutil.rmtree(final_directory, ignore_errors=True)
        raise

    logger.info(
        "event=gold_lineage_manifest_written run_id=%s manifest_file=%s",
        manifest["run_id"],
        manifest_path,
    )

    return result


def main():
    try:
        with log_stage(logger, "gold_pipeline"):
            build_gold_tables()

        logger.info("event=pipeline_completed pipeline=gold")

    except Exception:
        logger.exception("event=pipeline_failed pipeline=gold")
        raise


if __name__ == "__main__":
    main()
