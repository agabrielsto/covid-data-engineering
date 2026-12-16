"""Write atomic, machine-readable pipeline lineage manifests."""

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def write_lineage_manifest(
    manifest_file: Path,
    *,
    source: dict,
    outputs: dict,
    run_id: str | None = None,
) -> dict:
    """Write a versioned lineage manifest without exposing absolute paths."""
    manifest_file = Path(manifest_file)
    manifest_file.parent.mkdir(parents=True, exist_ok=True)

    manifest = {
        "schema_version": 1,
        "run_id": run_id or uuid4().hex,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "outputs": outputs,
    }
    temporary_file = manifest_file.with_name(
        f".{manifest_file.name}.{manifest['run_id']}.tmp"
    )

    try:
        temporary_file.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary_file.replace(manifest_file)
    except Exception:
        temporary_file.unlink(missing_ok=True)
        raise

    return manifest
