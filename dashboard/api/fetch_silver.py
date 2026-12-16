"""Download the latest existing Silver object into the dashboard's local cache."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import boto3
from botocore.config import Config
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
MAX_BYTES = 512 * 1024 * 1024


def main():
    load_dotenv(ROOT / ".env")
    load_dotenv(ROOT.parent / ".env", override=False)
    client = boto3.client(
        "s3",
        endpoint_url=os.getenv("S3_ENDPOINT_URL"),
        aws_access_key_id=os.getenv("S3_ACCESS_KEY"),
        aws_secret_access_key=os.getenv("S3_SECRET_KEY"),
        region_name=os.getenv("AWS_DEFAULT_REGION", "us-east-1"),
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )
    candidates = (
        item
        for page in client.get_paginator("list_objects_v2").paginate(
            Bucket="silver", Prefix="owid/covid/"
        )
        for item in page.get("Contents", [])
        if item["Key"].endswith(".parquet")
    )
    latest = max(candidates, key=lambda item: item["LastModified"], default=None)
    if latest is None or latest["Size"] > MAX_BYTES:
        raise RuntimeError("Silver indisponível ou acima do limite de 512 MiB.")
    target = ROOT / ".runtime" / "silver.parquet"
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    try:
        client.download_file("silver", latest["Key"], str(temporary))
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    target.with_suffix(".json").write_text(
        json.dumps(
            {
                "key": latest["Key"],
                "etag": latest["ETag"],
                "downloaded_at": datetime.now(timezone.utc).isoformat(),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print("Silver disponível em " + str(target))


if __name__ == "__main__":
    main()
