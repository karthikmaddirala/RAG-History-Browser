"""
Background sync service: reads Chrome history directly from SQLite
and ingests new entries. Runs on startup and every 30 minutes.
"""
import asyncio
import json
import logging
import os
import shutil
import sqlite3
import tempfile
import time

from pipelines import ingestion

logger = logging.getLogger("sync")

CHROME_HISTORY = os.path.expandvars(
    r"%LOCALAPPDATA%\Google\Chrome\User Data\Profile 29\History"
)
LAST_SYNC_FILE = os.path.join(os.path.dirname(__file__), "..", "scripts", "last_sync.json")
CHROME_EPOCH   = 11_644_473_600  # seconds between 1601-01-01 and 1970-01-01
INTERVAL       = 30 * 60         # 30 minutes


def _read_last_sync() -> int | None:
    try:
        with open(LAST_SYNC_FILE) as f:
            return json.load(f).get("last_sync_unix")
    except Exception:
        return None


def _write_last_sync(ts: int):
    try:
        os.makedirs(os.path.dirname(LAST_SYNC_FILE), exist_ok=True)
        with open(LAST_SYNC_FILE, "w") as f:
            json.dump({"last_sync_unix": ts}, f)
    except Exception as e:
        logger.warning(f"Could not write last_sync: {e}")


def _fetch_chrome_history(since_unix: int | None) -> list[dict]:
    if not os.path.exists(CHROME_HISTORY):
        logger.warning(f"Chrome history not found at: {CHROME_HISTORY}")
        return []

    tmp = tempfile.mktemp(suffix=".db")
    try:
        shutil.copy2(CHROME_HISTORY, tmp)
        conn = sqlite3.connect(tmp)
        conn.row_factory = sqlite3.Row

        if since_unix:
            cutoff = (since_unix + CHROME_EPOCH) * 1_000_000
            rows = conn.execute(
                "SELECT url, title, last_visit_time FROM urls "
                "WHERE last_visit_time > ? ORDER BY last_visit_time ASC",
                (cutoff,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT url, title, last_visit_time FROM urls "
                "ORDER BY last_visit_time ASC"
            ).fetchall()

        conn.close()
        return [
            {
                "url":        row["url"],
                "title":      row["title"] or "",
                "visit_time": int(row["last_visit_time"] / 1_000_000) - CHROME_EPOCH,
            }
            for row in rows
        ]
    except Exception as e:
        logger.error(f"Error reading Chrome history: {e}")
        return []
    finally:
        try:
            os.remove(tmp)
        except Exception:
            pass


def run_sync(full: bool = False) -> int:
    """Synchronously fetch and ingest new Chrome history. Returns number ingested."""
    since = None if full else _read_last_sync()
    now   = int(time.time())

    label = "full" if full else (f"since {since}" if since else "all")
    logger.info(f"Sync started ({label})")

    entries = _fetch_chrome_history(since)
    if not entries:
        logger.info("No new entries found")
        return 0

    n = ingestion.ingest(entries)
    _write_last_sync(now)
    logger.info(f"Sync complete: ingested {n}/{len(entries)} entries")
    return n


async def background_sync_loop():
    """Runs an incremental sync on startup, then every 30 minutes."""
    # Small delay so the server is fully up before the first sync
    await asyncio.sleep(3)

    while True:
        try:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, run_sync)
        except Exception as e:
            logger.error(f"Sync error: {e}")

        await asyncio.sleep(INTERVAL)
