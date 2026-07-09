# Deployment & Setup

Everything runs locally. This covers prerequisites, configuration, loading your history, the Chrome extension, and Windows auto-start.

---

## Prerequisites

- **Python 3.11+**
- **Node 18+** (for the frontend)
- **[Ollama](https://ollama.com)** running locally
- **Google Chrome** (history source)

```bash
ollama pull qwen2.5:7b     # default model; change OLLAMA_MODEL in .env to use another
```

---

## Install

```bash
git clone https://github.com/karthikmaddirala/history-rag-app
cd history-rag-app

python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env              # then edit .env if needed
```

---

## Configuration

All config is env-driven via `.env` (loaded by `config.py`).

| Variable | Default | Description |
|---|---|---|
| `ENV` | `development` | `development` → verbose logs + MLflow; `production` → clean logs. |
| `EMBEDDING_MODEL` | `all-mpnet-base-v2` | sentence-transformers model. **Change with `MODEL_VERSION` together.** |
| `MODEL_VERSION` | `mpnet-v1` | Label stored in each document's metadata; startup guard warns on mismatch. |
| `CHROMA_PATH` | `./chroma_data` | On-disk ChromaDB location. |
| `TOP_K` | `15` | Default retrieval depth. |
| `OLLAMA_MODEL` | `qwen2.5:7b` *(via .env)* | Ollama model for routing + answering. |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama endpoint. |
| `LOG_LEVEL` | `debug` (dev) | Logging level. |
| `MLFLOW_TRACKING_URI` | `http://localhost:5000` *(via .env)* | MLflow server / store for eval runs. |

> **Embedding model & vector dimensions:** if you change `EMBEDDING_MODEL`, the vector dimensionality may change (e.g. `all-mpnet-base-v2` = 768-d, `all-MiniLM-L6-v2` = 384-d). Existing vectors must be re-embedded — **delete `CHROMA_PATH` and re-run `load_chrome_history.py --full`** — and bump `MODEL_VERSION` so the startup guard stays meaningful. Do not query a collection with a different-dimension model.

---

## Run

**Backend:**
```bash
uvicorn main:app --reload         # http://localhost:8000
```

**Frontend:**
```bash
cd frontend
npm install
npm run dev                       # http://localhost:5173 (proxies /chat to :8000)
```

Production frontend build:
```bash
cd frontend && npm run build      # outputs to frontend/dist
```

Verify the backend is up:
```bash
curl http://localhost:8000/health
```

---

## Load your Chrome history

The loader reads Chrome's SQLite history file directly (it copies it first, since Chrome holds a write lock).

```bash
python scripts/load_chrome_history.py --full     # all history
python scripts/load_chrome_history.py            # incremental since last run
python scripts/load_chrome_history.py --port 8001
```

### Set your Chrome profile path

The path is hardcoded near the top of the script (and in `services/sync.py` for background sync):

```python
CHROME_HISTORY_PATH = os.path.expandvars(
    r"%LOCALAPPDATA%\Google\Chrome\User Data\Profile 6\History"
)
```

Find your profile at **`chrome://version`** → *Profile Path*, and update `Profile 6` (and the same constant `CHROME_HISTORY` in `services/sync.py`) to match. Tip: the active profile usually has the most recently modified `History` file.

### Background sync

`services/sync.py` runs automatically inside the backend: an incremental sync ~3s after startup, then every 30 minutes. The last sync timestamp is persisted to `scripts/last_sync.json`. You can also trigger it via `POST /sync`.

---

## Chrome extension (optional alternative source)

A Manifest V3 extension (`extension/`) can push history instead of (or alongside) the SQLite loader.

1. Open `chrome://extensions`
2. Enable **Developer Mode**
3. **Load unpacked** → select the `extension/` folder
4. Browse — `background.js` backfills the last 30 days on install, then syncs incrementally
5. Click the extension icon → open the side panel to chat

The backend URL is hardcoded to `http://localhost:8000` in `extension/background.js` — change `BACKEND` there for other deployments.

---

## Windows auto-start (production)

Run the backend automatically at login via Task Scheduler:

```powershell
# Run as Administrator
.\scripts\register_startup.ps1
```

This registers a task that launches `scripts/start_server.bat` at login (set `ENV=production` in `.env` for clean logging).

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Cannot reach the backend` in the UI | Ensure `uvicorn main:app` is running on port 8000. |
| Empty / irrelevant answers | Load history first (`load_chrome_history.py --full`); check `/health` counts. |
| Startup warns *model version mismatch* | Delete `CHROMA_PATH`, re-run `load_chrome_history.py --full`; keep `EMBEDDING_MODEL`/`MODEL_VERSION` in sync. |
| `database is locked` reading Chrome | Expected if reading the live file — the loader copies it first; make sure the profile path is correct. |
| LLM calls time out / hang | Confirm Ollama is running (`curl http://localhost:11434/api/tags`) and the `OLLAMA_MODEL` is pulled. |
