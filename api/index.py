"""FastAPI ASGI entrypoint for Vercel Serverless Functions and local development."""

from __future__ import annotations

from pathlib import Path
import sys

# Ensure repository root is on sys.path when Vercel imports api/index.py directly
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.core.config import get_settings
from backend.routers import batch, deals, integrations, overview


def create_app() -> FastAPI:
    """Create and configure the QuotaLens FastAPI application."""
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Lightweight serverless RevOps Pipeline Intelligence and Deal-Risk Engine "
            "with pure-Python LightGBM + exact TreeSHAP inference."
        ),
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(overview.router)
    application.include_router(deals.router)
    application.include_router(batch.router)
    application.include_router(integrations.router)

    return application


app = create_app()
