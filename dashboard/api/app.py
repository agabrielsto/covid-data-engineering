"""HTTP entry point. No credentials or SQL are sent to the browser."""

import logging
import os
from pathlib import Path
from typing import Annotated

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles

from api.history import country_history
from api.repository import GOLD_DIR, GoldRepository, build_snapshot

DASHBOARD_DIR = Path(__file__).resolve().parents[1]
load_dotenv(DASHBOARD_DIR / ".env")
# Reuse the pipeline's PG settings when the dashboard has no override.
load_dotenv(DASHBOARD_DIR.parent / ".env", override=False)
logger = logging.getLogger(__name__)


def create_app(repository=None, manifest_path=None):
    app = FastAPI(title="COVID Analytics", version="1.0.0")

    @app.get("/api/health")
    def health():
        return {"status": "ok", "scope": "api"}

    @app.get("/api/snapshot")
    def snapshot():
        repo = repository or GoldRepository()
        manifest = (
            manifest_path or Path(os.getenv("GOLD_DIR", GOLD_DIR)) / "manifest.json"
        )
        try:
            return build_snapshot(repo, manifest)
        except Exception:
            logger.warning("Gold snapshot unavailable or invalid", exc_info=False)
            raise HTTPException(
                status_code=503, detail="Fonte Gold indisponível ou inválida."
            ) from None

    @app.get("/api/country-history")
    def history(code: Annotated[list[str], Query(min_length=1, max_length=2)]):
        if any(len(c) > 16 or not c.replace("_", "").isalnum() for c in code):
            raise HTTPException(status_code=422, detail="Código inválido.")
        try:
            gold = (repository or GoldRepository()).snapshot()["country_indicators"]
            return country_history(
                os.getenv("SILVER_FILE"), gold, list(dict.fromkeys(code))
            )
        except Exception:
            logger.warning("Silver history unavailable or invalid", exc_info=False)
            raise HTTPException(
                status_code=503, detail="Série Silver indisponível."
            ) from None

    static = DASHBOARD_DIR / "dist"
    if static.is_dir():
        app.mount("/", StaticFiles(directory=static, html=True), name="web")
    return app


app = create_app()
