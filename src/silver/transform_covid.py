
import math
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import boto3
import duckdb
from botocore.config import Config
from dotenv import load_dotenv

from src.utils.observability import get_logger, log_stage
from src.utils.s3 import ensure_bucket_exists

load_dotenv()

SOURCE_BUCKET = "bronze"
TARGET_BUCKET = "silver"
SOURCE_PREFIX = "owid/covid/"
TARGET_PREFIX = "owid/covid/"
INVALID_CONVERSION_RATE_ENV = "SILVER_INVALID_CONVERSION_RATE_THRESHOLD"
DEFAULT_INVALID_CONVERSION_RATE_THRESHOLD = 0.01

EXTRACTED_AT = datetime.now(timezone.utc)
PROCESSING_DATE = EXTRACTED_AT.strftime("%Y-%m-%d")
TIMESTAMP = EXTRACTED_AT.strftime("%Y%m%dT%H%M%SZ")

LOCAL_DIR = Path("data/silver")
LOCAL_DIR.mkdir(parents=True, exist_ok=True)

LOCAL_SOURCE = LOCAL_DIR / "source.csv"
LOCAL_TARGET = LOCAL_DIR / f"owid_covid_silver_{TIMESTAMP}.parquet"

TARGET_KEY = (
    f"{TARGET_PREFIX}processing_date={PROCESSING_DATE}/"
    f"owid_covid_silver_{TIMESTAMP}.parquet"
)

logger = get_logger(__name__)

s3 = boto3.client(
    "s3",
    endpoint_url=os.getenv("S3_ENDPOINT_URL"),
    aws_access_key_id=os.getenv("S3_ACCESS_KEY"),
    aws_secret_access_key=os.getenv("S3_SECRET_KEY"),
    region_name=os.getenv("AWS_DEFAULT_REGION"),
    config=Config(
        signature_version="s3v4",
        s3={"addressing_style": "path"},
    ),
)


def get_latest_bronze_object():
    paginator = s3.get_paginator("list_objects_v2")

    objects = (
        obj
        for page in paginator.paginate(
            Bucket=SOURCE_BUCKET,
            Prefix=SOURCE_PREFIX,
        )
        for obj in page.get("Contents", [])
        if obj["Key"].endswith(".csv")
    )

    latest = max(objects, key=lambda obj: obj["LastModified"], default=None)

    if latest is None:
        raise FileNotFoundError("No CSV file found in the Bronze bucket.")

    return latest["Key"]


def download_bronze_data(object_key):
    logger.info(
        "event=bronze_download_started bucket=%s object_key=%s",
        SOURCE_BUCKET,
        object_key,
    )

    s3.download_file(
        SOURCE_BUCKET,
        object_key,
        str(LOCAL_SOURCE),
    )

    logger.info("event=bronze_download_completed object_key=%s", object_key)


CLEANED_CTES = r"""
WITH source AS (
                SELECT *
                FROM read_csv(
    '{source_path}',
    header = true,
    delim = ',',
    quote = '"',
    escape = '"',
    all_varchar = true,
        sample_size = -1
    )
),
cleaned AS (
    SELECT * REPLACE (
        NULLIF(TRIM(country), '') AS country,
        TRY_CAST(date AS DATE) AS date,

        TRY_CAST(total_cases AS DOUBLE) AS total_cases,
        TRY_CAST(new_cases AS DOUBLE) AS new_cases,
        TRY_CAST(new_cases_smoothed AS DOUBLE) AS new_cases_smoothed,
        TRY_CAST(total_cases_per_million AS DOUBLE) AS total_cases_per_million,
        TRY_CAST(new_cases_per_million AS DOUBLE) AS new_cases_per_million,
        TRY_CAST(new_cases_smoothed_per_million AS DOUBLE) AS new_cases_smoothed_per_million,

        TRY_CAST(total_deaths AS DOUBLE) AS total_deaths,
        TRY_CAST(new_deaths AS DOUBLE) AS new_deaths,
        TRY_CAST(new_deaths_smoothed AS DOUBLE) AS new_deaths_smoothed,
        TRY_CAST(total_deaths_per_million AS DOUBLE) AS total_deaths_per_million,
        TRY_CAST(new_deaths_per_million AS DOUBLE) AS new_deaths_per_million,
        TRY_CAST(new_deaths_smoothed_per_million AS DOUBLE) AS new_deaths_smoothed_per_million,

        TRY_CAST(excess_mortality AS DOUBLE) AS excess_mortality,
        TRY_CAST(excess_mortality_cumulative AS DOUBLE) AS excess_mortality_cumulative,
        TRY_CAST(excess_mortality_cumulative_absolute AS DOUBLE) AS excess_mortality_cumulative_absolute,
        TRY_CAST(excess_mortality_cumulative_per_million AS DOUBLE) AS excess_mortality_cumulative_per_million,

        TRY_CAST(hosp_patients AS DOUBLE) AS hosp_patients,
        TRY_CAST(hosp_patients_per_million AS DOUBLE) AS hosp_patients_per_million,
        TRY_CAST(weekly_hosp_admissions AS DOUBLE) AS weekly_hosp_admissions,
        TRY_CAST(weekly_hosp_admissions_per_million AS DOUBLE) AS weekly_hosp_admissions_per_million,
        TRY_CAST(icu_patients AS DOUBLE) AS icu_patients,
        TRY_CAST(icu_patients_per_million AS DOUBLE) AS icu_patients_per_million,
        TRY_CAST(weekly_icu_admissions AS DOUBLE) AS weekly_icu_admissions,
        TRY_CAST(weekly_icu_admissions_per_million AS DOUBLE) AS weekly_icu_admissions_per_million,

        TRY_CAST(stringency_index AS DOUBLE) AS stringency_index,
        TRY_CAST(reproduction_rate AS DOUBLE) AS reproduction_rate,

        TRY_CAST(total_tests AS DOUBLE) AS total_tests,
        TRY_CAST(new_tests AS DOUBLE) AS new_tests,
        TRY_CAST(total_tests_per_thousand AS DOUBLE) AS total_tests_per_thousand,
        TRY_CAST(new_tests_per_thousand AS DOUBLE) AS new_tests_per_thousand,
        TRY_CAST(new_tests_smoothed AS DOUBLE) AS new_tests_smoothed,
        TRY_CAST(new_tests_smoothed_per_thousand AS DOUBLE) AS new_tests_smoothed_per_thousand,
        TRY_CAST(positive_rate AS DOUBLE) AS positive_rate,
        TRY_CAST(tests_per_case AS DOUBLE) AS tests_per_case,

        TRY_CAST(total_vaccinations AS DOUBLE) AS total_vaccinations,
        TRY_CAST(people_vaccinated AS DOUBLE) AS people_vaccinated,
        TRY_CAST(people_fully_vaccinated AS DOUBLE) AS people_fully_vaccinated,
        TRY_CAST(total_boosters AS DOUBLE) AS total_boosters,
        TRY_CAST(new_vaccinations AS DOUBLE) AS new_vaccinations,
        TRY_CAST(new_vaccinations_smoothed AS DOUBLE) AS new_vaccinations_smoothed,
        TRY_CAST(total_vaccinations_per_hundred AS DOUBLE) AS total_vaccinations_per_hundred,
        TRY_CAST(people_vaccinated_per_hundred AS DOUBLE) AS people_vaccinated_per_hundred,
        TRY_CAST(people_fully_vaccinated_per_hundred AS DOUBLE) AS people_fully_vaccinated_per_hundred,
        TRY_CAST(total_boosters_per_hundred AS DOUBLE) AS total_boosters_per_hundred,
        TRY_CAST(new_vaccinations_smoothed_per_million AS DOUBLE) AS new_vaccinations_smoothed_per_million,
        TRY_CAST(new_people_vaccinated_smoothed AS DOUBLE) AS new_people_vaccinated_smoothed,
        TRY_CAST(new_people_vaccinated_smoothed_per_hundred AS DOUBLE) AS new_people_vaccinated_smoothed_per_hundred,

        TRY_CAST(population AS DOUBLE) AS population,
        TRY_CAST(population_density AS DOUBLE) AS population_density,
        TRY_CAST(median_age AS DOUBLE) AS median_age,
        TRY_CAST(life_expectancy AS DOUBLE) AS life_expectancy,
        TRY_CAST(gdp_per_capita AS DOUBLE) AS gdp_per_capita,
        TRY_CAST(extreme_poverty AS DOUBLE) AS extreme_poverty,
        TRY_CAST(diabetes_prevalence AS DOUBLE) AS diabetes_prevalence,
        TRY_CAST(handwashing_facilities AS DOUBLE) AS handwashing_facilities,
        TRY_CAST(hospital_beds_per_thousand AS DOUBLE) AS hospital_beds_per_thousand,
        TRY_CAST(human_development_index AS DOUBLE) AS human_development_index
    )
    FROM source
)
"""

# Keep this contract tied to the fields the Silver SQL actually casts. A newly
# added source column is allowed; removing a consumed column is a clear error.
CAST_COLUMNS = tuple(
    dict.fromkeys(re.findall(r"TRY_CAST\((\w+) AS (DATE|DOUBLE)\)", CLEANED_CTES))
)
REQUIRED_SOURCE_COLUMNS = frozenset({"country", *(name for name, _ in CAST_COLUMNS)})


def inspect_source_schema(connection, source_path):
    """Validate consumed source columns and report unconsumed additions."""
    escaped_path = source_path.replace("'", "''")
    columns = {
        row[0]
        for row in connection.execute(
            f"""
            DESCRIBE SELECT * FROM read_csv(
                '{escaped_path}', header=true, delim=',', quote='"',
                escape='"', all_varchar=true, sample_size=-1
            )
            """
        ).fetchall()
    }
    missing = sorted(REQUIRED_SOURCE_COLUMNS - columns)
    if missing:
        raise ValueError(
            "Silver source schema is missing consumed columns: "
            + ", ".join(missing)
        )

    added = sorted(columns - REQUIRED_SOURCE_COLUMNS)
    if added:
        logger.info(
            "event=silver_schema_drift added_columns=%s",
            ",".join(added),
        )
    return columns


def get_invalid_conversion_rate_threshold():
    """Read and validate the per-column invalid conversion warning threshold."""
    raw_threshold = os.getenv(
        INVALID_CONVERSION_RATE_ENV,
        str(DEFAULT_INVALID_CONVERSION_RATE_THRESHOLD),
    )
    try:
        threshold = float(raw_threshold)
    except ValueError as exc:
        raise ValueError(
            f"{INVALID_CONVERSION_RATE_ENV} must be a number between 0 and 1."
        ) from exc

    if not math.isfinite(threshold) or not 0 <= threshold <= 1:
        raise ValueError(
            f"{INVALID_CONVERSION_RATE_ENV} must be a number between 0 and 1."
        )
    return threshold


def log_invalid_conversion_counts(connection, source_path, threshold=None):
    """Log invalid casts and warn when a column rate exceeds its threshold."""
    if threshold is None:
        threshold = get_invalid_conversion_rate_threshold()

    escaped_path = source_path.replace("'", "''")
    expressions = []
    for name, kind in CAST_COLUMNS:
        non_empty = f"{name} IS NOT NULL AND TRIM({name}) <> ''"
        expressions.extend(
            [
                f"COUNT(*) FILTER (WHERE {non_empty}) AS eligible_{name}",
                (
                    f"COUNT(*) FILTER (WHERE {non_empty} "
                    f"AND TRY_CAST({name} AS {kind}) IS NULL) AS invalid_{name}"
                ),
            ]
        )
    query = f"""
        SELECT {", ".join(expressions)}
        FROM read_csv(
            '{escaped_path}', header=true, delim=',', quote='"',
            escape='"', all_varchar=true, sample_size=-1
        )
    """
    counts = connection.execute(query).fetchone()
    invalid_total = 0
    for index, (name, _) in enumerate(CAST_COLUMNS):
        eligible_count, invalid_count = counts[index * 2 : index * 2 + 2]
        invalid_total += invalid_count
        invalid_rate = invalid_count / eligible_count if eligible_count else 0.0
        if invalid_count:
            logger.warning(
                "event=silver_invalid_conversion column=%s invalid_values=%d",
                name,
                invalid_count,
            )
        if invalid_rate > threshold:
            logger.warning(
                "event=silver_conversion_threshold_exceeded column=%s "
                "invalid_values=%d eligible_values=%d invalid_rate=%.6f "
                "threshold=%.6f",
                name,
                invalid_count,
                eligible_count,
                invalid_rate,
                threshold,
            )
    logger.info(
        "event=silver_conversion_metrics columns_checked=%d invalid_values=%d "
        "rate_threshold=%.6f",
        len(CAST_COLUMNS),
        invalid_total,
        threshold,
    )
    return {"invalid_values": invalid_total, "rate_threshold": threshold}

def transform_data(
    source_file: Path = LOCAL_SOURCE,
    target_file: Path = LOCAL_TARGET
):
    source_file = Path(source_file)
    target_file = Path(target_file)

    if not source_file.exists():
        raise FileNotFoundError(
            f"Bronze dataset not found: {source_file}"
        )

    target_file.parent.mkdir(parents=True, exist_ok=True)
    source_path = source_file.resolve().as_posix().replace("'", "''")
    target_path = target_file.resolve().as_posix().replace("'", "''")

    logger.info("event=silver_transform_started source_file=%s", source_file)

    cleaned_query = f"""
        CREATE OR REPLACE TEMP TABLE cleaned_data AS
        {CLEANED_CTES.format(source_path=source_path)}
        SELECT *
        FROM cleaned
        WHERE country IS NOT NULL
          AND date IS NOT NULL;
    """

    with duckdb.connect() as connection:
        inspect_source_schema(connection, source_path)
        log_invalid_conversion_counts(connection, source_path)
        connection.execute(cleaned_query)

        conflicting_keys = connection.execute(
            """
            SELECT COUNT(*)
            FROM (
                SELECT country, date
                FROM (SELECT DISTINCT * FROM cleaned_data)
                GROUP BY country, date
                HAVING COUNT(*) > 1
            )
            """
        ).fetchone()[0]

        if conflicting_keys:
            raise ValueError(
                "Conflicting records found for "
                f"{conflicting_keys} country/date key(s). "
                "Silver transformation was stopped."
            )

        connection.execute(
            f"""
            COPY (
                SELECT DISTINCT *
                FROM cleaned_data
            )
            TO '{target_path}'
            (FORMAT PARQUET, COMPRESSION ZSTD);
            """
        )

        row_count = connection.execute(
            "SELECT COUNT(*) FROM read_parquet(?)",
            [target_path],
        ).fetchone()[0]

    logger.info(
        "event=silver_transform_metrics rows_processed=%d output_file=%s",
        row_count,
        target_file,
    )
    logger.info(
        "event=silver_transform_completed rows=%d output_file=%s",
        row_count,
        target_file,
    )
    return row_count



def upload_silver_data(
    source_object_key: str | None = None,
    row_count: int | None = None,
):
    logger.info(
        "event=silver_upload_started bucket=%s object_key=%s",
        TARGET_BUCKET,
        TARGET_KEY,
    )

    object_metadata = {
        "source": "our-world-in-data",
        "processing_date": PROCESSING_DATE,
        "format": "parquet",
    }
    if source_object_key is not None:
        object_metadata["source_object_key"] = source_object_key
    if row_count is not None:
        object_metadata["row_count"] = str(row_count)

    s3.upload_file(
        str(LOCAL_TARGET),
        TARGET_BUCKET,
        TARGET_KEY,
        ExtraArgs={
            "ContentType": "application/vnd.apache.parquet",
            "Metadata": object_metadata,
        },
    )

    logger.info(
        "event=silver_upload_completed bucket=%s object_key=%s",
        TARGET_BUCKET,
        TARGET_KEY,
    )

def validate_silver_data(file_path):
    logger.info("event=silver_validation_started file=%s", file_path)

    file_path = Path(file_path).resolve().as_posix()

    with duckdb.connect() as connection:
        result = connection.execute(
            """
            SELECT
                COUNT(*) AS total_rows,
                COUNT(DISTINCT country) AS total_countries,
                MIN(date) AS min_date,
                MAX(date) AS max_date,
                COUNT(*) FILTER (WHERE country IS NULL) AS null_countries,
                COUNT(*) FILTER (WHERE date IS NULL) AS null_dates,
                COUNT(*) - COUNT(DISTINCT (country, date)) AS duplicate_keys
            FROM read_parquet(?)
            """,
            [file_path],
        ).fetchone()

    metrics = {
        "total_rows": result[0],
        "total_countries": result[1],
        "min_date": result[2],
        "max_date": result[3],
        "null_countries": result[4],
        "null_dates": result[5],
        "duplicate_keys": result[6],
    }

    for name, value in metrics.items():
        logger.info("event=silver_quality_metric metric=%s value=%s", name, value)

    failures = []
    if metrics["total_rows"] == 0:
        failures.append("dataset is empty")
    if metrics["null_countries"]:
        failures.append("null country values found")
    if metrics["null_dates"]:
        failures.append("null date values found")
    if metrics["duplicate_keys"]:
        failures.append("duplicate country/date keys found")

    if failures:
        raise ValueError(
            "Silver data quality validation failed: " + "; ".join(failures)
        )

    return metrics

def main():
    try:
        with log_stage(logger, "silver_pipeline"):
            with log_stage(logger, "initialize_storage_buckets"):
                ensure_bucket_exists(s3, SOURCE_BUCKET)
                ensure_bucket_exists(s3, TARGET_BUCKET)

            with log_stage(logger, "discover_bronze_source"):
                source_key = get_latest_bronze_object()
                logger.info("event=source_selected bucket=%s object_key=%s", SOURCE_BUCKET, source_key)

            with log_stage(logger, "download_bronze_source"):
                download_bronze_data(source_key)

            with log_stage(logger, "transform_silver"):
                transform_data()

            with log_stage(logger, "validate_silver"):
                silver_metrics = validate_silver_data(LOCAL_TARGET)

            with log_stage(logger, "upload_silver"):
                upload_silver_data(
                    source_object_key=source_key,
                    row_count=silver_metrics["total_rows"],
                )

        logger.info("event=pipeline_completed pipeline=silver")

    except Exception:
        logger.exception("event=pipeline_failed pipeline=silver")
        raise


if __name__ == "__main__":
    main()
