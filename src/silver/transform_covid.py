
import math
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import boto3
import duckdb
from botocore.config import Config
from dotenv import load_dotenv

from src.silver.schema import (
    FIELD_CASTS as CAST_COLUMNS,
)
from src.silver.schema import (
    REQUIRED_SOURCE_COLUMNS as _REQUIRED_SOURCE_COLUMNS,
)
from src.silver.schema import (
    build_cleaned_ctes,
    inspect_source_schema,
)
from src.utils.observability import get_logger, log_stage
from src.utils.s3 import ensure_bucket_exists

SOURCE_BUCKET = "bronze"
TARGET_BUCKET = "silver"
SOURCE_PREFIX = "owid/covid/"
TARGET_PREFIX = "owid/covid/"
INVALID_CONVERSION_RATE_ENV = "SILVER_INVALID_CONVERSION_RATE_THRESHOLD"
DEFAULT_INVALID_CONVERSION_RATE_THRESHOLD = 0.01

LOCAL_DIR = Path("data/silver")
LOCAL_SOURCE = LOCAL_DIR / "source.csv"
LOCAL_TARGET = LOCAL_DIR / "owid_covid_silver.parquet"
TARGET_KEY = f"{TARGET_PREFIX}owid_covid_silver.parquet"

logger = get_logger(__name__)
REQUIRED_SOURCE_COLUMNS = _REQUIRED_SOURCE_COLUMNS


@dataclass(frozen=True)
class SilverRunContext:
    extracted_at: datetime
    processing_date: str
    timestamp: str
    source_file: Path
    target_file: Path
    target_key: str


def create_s3_client():
    """Create the S3 adapter when a Silver execution starts."""
    return boto3.client(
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


def create_run_context(
    now: datetime | None = None,
    local_dir: Path | None = None,
) -> SilverRunContext:
    """Create paths and object key for one Silver execution."""
    extracted_at = now or datetime.now(timezone.utc)
    processing_date = extracted_at.strftime("%Y-%m-%d")
    timestamp = extracted_at.strftime("%Y%m%dT%H%M%SZ")
    local_dir = Path(local_dir or LOCAL_DIR)
    local_dir.mkdir(parents=True, exist_ok=True)
    return SilverRunContext(
        extracted_at=extracted_at,
        processing_date=processing_date,
        timestamp=timestamp,
        source_file=local_dir / f"source-{timestamp}.csv",
        target_file=local_dir / f"owid_covid_silver_{timestamp}.parquet",
        target_key=(
            f"{TARGET_PREFIX}processing_date={processing_date}/"
            f"owid_covid_silver_{timestamp}.parquet"
        ),
    )


def get_latest_bronze_object(s3_client):
    paginator = s3_client.get_paginator("list_objects_v2")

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


def download_bronze_data(
    object_key: str,
    s3_client,
    local_source: Path = LOCAL_SOURCE,
):
    local_source = Path(local_source)
    local_source.parent.mkdir(parents=True, exist_ok=True)
    logger.info(
        "event=bronze_download_started bucket=%s object_key=%s",
        SOURCE_BUCKET,
        object_key,
    )

    s3_client.download_file(
        SOURCE_BUCKET,
        object_key,
        str(local_source),
    )

    logger.info("event=bronze_download_completed object_key=%s", object_key)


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
    source_file: Path | None = None,
    target_file: Path | None = None,
):
    source_file = Path(source_file or LOCAL_SOURCE)
    target_file = Path(target_file or LOCAL_TARGET)

    if not source_file.exists():
        raise FileNotFoundError(
            f"Bronze dataset not found: {source_file}"
        )

    target_file.parent.mkdir(parents=True, exist_ok=True)
    source_path = source_file.resolve().as_posix()
    target_path = target_file.resolve().as_posix().replace("'", "''")

    logger.info("event=silver_transform_started source_file=%s", source_file)

    cleaned_query = f"""
        CREATE OR REPLACE TEMP TABLE cleaned_data AS
        {build_cleaned_ctes(source_path)}
        SELECT *
        FROM cleaned
        WHERE country IS NOT NULL
          AND date IS NOT NULL;
    """

    with duckdb.connect() as connection:
        inspect_source_schema(connection, source_path, logger)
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
    *,
    s3_client=None,
    target_file: Path | None = None,
    target_key: str | None = None,
    processing_date: str | None = None,
):
    s3_client = s3_client or create_s3_client()
    target_file = Path(target_file or LOCAL_TARGET)
    target_key = target_key or TARGET_KEY
    processing_date = processing_date or datetime.now(timezone.utc).strftime(
        "%Y-%m-%d"
    )
    logger.info(
        "event=silver_upload_started bucket=%s object_key=%s",
        TARGET_BUCKET,
        target_key,
    )

    object_metadata = {
        "source": "our-world-in-data",
        "processing_date": processing_date,
        "format": "parquet",
    }
    if source_object_key is not None:
        object_metadata["source_object_key"] = source_object_key
    if row_count is not None:
        object_metadata["row_count"] = str(row_count)

    s3_client.upload_file(
        str(target_file),
        TARGET_BUCKET,
        target_key,
        ExtraArgs={
            "ContentType": "application/vnd.apache.parquet",
            "Metadata": object_metadata,
        },
    )

    logger.info(
        "event=silver_upload_completed bucket=%s object_key=%s",
        TARGET_BUCKET,
        target_key,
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
        load_dotenv()
        run = create_run_context()
        s3_client = create_s3_client()
        with log_stage(logger, "silver_pipeline"):
            with log_stage(logger, "initialize_storage_buckets"):
                ensure_bucket_exists(s3_client, SOURCE_BUCKET)
                ensure_bucket_exists(s3_client, TARGET_BUCKET)

            with log_stage(logger, "discover_bronze_source"):
                source_key = get_latest_bronze_object(s3_client)
                logger.info("event=source_selected bucket=%s object_key=%s", SOURCE_BUCKET, source_key)

            with log_stage(logger, "download_bronze_source"):
                download_bronze_data(
                    source_key, s3_client, local_source=run.source_file
                )

            with log_stage(logger, "transform_silver"):
                transform_data(run.source_file, run.target_file)

            with log_stage(logger, "validate_silver"):
                silver_metrics = validate_silver_data(run.target_file)

            with log_stage(logger, "upload_silver"):
                upload_silver_data(
                    source_object_key=source_key,
                    row_count=silver_metrics["total_rows"],
                    s3_client=s3_client,
                    target_file=run.target_file,
                    target_key=run.target_key,
                    processing_date=run.processing_date,
                )

        logger.info("event=pipeline_completed pipeline=silver")

    except Exception:
        logger.exception("event=pipeline_failed pipeline=silver")
        raise


if __name__ == "__main__":
    main()
