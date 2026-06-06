import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

_PROJECT_ROOT = Path(__file__).parent

# ── Environment ────────────────────────────────────────────────────────────
# "development" → verbose logging, MLflow tracking active, reload-friendly
# "production"  → clean logging, no MLflow, runs as a Windows service
ENV = os.getenv("ENV", "development")

# ── Embedding model ────────────────────────────────────────────────────────
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "all-mpnet-base-v2")

# Short label stored in every ChromaDB document's metadata.
# If you change EMBEDDING_MODEL, bump this too (e.g. "minilm-v1").
# On startup the server checks stored versions against this value and
# warns you if a re-embed is needed.
MODEL_VERSION = os.getenv("MODEL_VERSION", "mpnet-v1")

# ── Storage ────────────────────────────────────────────────────────────────
CHROMA_PATH     = os.getenv("CHROMA_PATH", "./chroma_data")
COLLECTION_NAME = "browsing_history"
EMBED_BATCH_SIZE = 1000

# ── Retrieval ──────────────────────────────────────────────────────────────
TOP_K = int(os.getenv("TOP_K", "15"))

# ── Server ─────────────────────────────────────────────────────────────────
EXTENSION_ORIGIN = os.getenv("EXTENSION_ORIGIN", "chrome-extension://*")
LOG_LEVEL        = os.getenv("LOG_LEVEL", "debug" if ENV == "development" else "info")

# ── LLM ────────────────────────────────────────────────────────────────────
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL    = os.getenv("OLLAMA_MODEL", "llama3.2:1b")

# ── MLflow (development only) ──────────────────────────────────────────────
MLFLOW_TRACKING_URI = os.getenv("MLFLOW_TRACKING_URI", str(_PROJECT_ROOT / "mlruns"))