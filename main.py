import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from routes.api import router
from services import bm25_index
from services.sync import background_sync_loop
from config import ENV, MODEL_VERSION, LOG_LEVEL

# ── Logging ────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
    format=(
        "%(levelname)-8s %(name)s:%(lineno)d  %(message)s"
        if ENV == "development"
        else "%(asctime)s  %(levelname)s  %(name)s  %(message)s"
    ),
)
logger = logging.getLogger("main")
logger.info(f"Starting in {ENV.upper()} mode")


def _check_model_version():
    """
    Warn if ChromaDB contains documents embedded with a different model version.
    Entries without model_version (pre-versioning) are silently ignored.
    Only a definitive version mismatch triggers the warning.
    """
    from services.vectorstore import all_documents
    data  = all_documents()
    metas = data.get("metadatas") or []
    if not metas:
        return

    stored_versions = {m.get("model_version") for m in metas if m.get("model_version")}
    if stored_versions and MODEL_VERSION not in stored_versions:
        logger.warning(
            f"Model version mismatch: DB has {stored_versions}, "
            f"config MODEL_VERSION='{MODEL_VERSION}'. "
            f"Vectors and queries use different models — results will be poor. "
            f"Fix: delete chroma_data/ and re-run: "
            f"python scripts/load_chrome_history.py --full"
        )
    elif stored_versions:
        logger.info(f"Model version OK: {MODEL_VERSION}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    _check_model_version()
    bm25_index.rebuild()
    task = asyncio.create_task(background_sync_loop())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="Browsing History RAG", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten to chrome-extension://<id> in prod
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)
