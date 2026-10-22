import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .api import router
from .config import get_settings
from .db import init_db
from .ingest.pipeline import IngestionManager

STATIC_DIR = Path(__file__).parent / "static"

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    manager = IngestionManager()
    app.state.ingestion = manager
    if not get_settings().llm_configured:
        logger.warning("OPENAI_API_KEY is not set — uploads that need analysis will be rejected.")
    manager.resume_unfinished()
    yield
    await manager.shutdown()


def create_app() -> FastAPI:
    app = FastAPI(title="Book Visualizer", version="0.1.0", lifespan=lifespan)
    app.include_router(router)
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app


app = create_app()
