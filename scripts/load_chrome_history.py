"""
Reads Chrome's local history SQLite DB and incrementally POSTs new visits to the backend.
Tracks the last sync time in scripts/last_sync.json so each run only sends new entries.

Usage:
    python scripts/load_chrome_history.py              # incremental sync to dev (port 8000)
    python scripts/load_chrome_history.py --full       # ignore last sync, send all history
    python scripts/load_chrome_history.py --port 8001  # target a different port
"""

import argparse
import json
import os
import shutil
import sqlite3
import tempfile
import time

import requests

CHROME_EPOCH_OFFSET = 11644473600  # seconds between 1601-01-01 and 1970-01-01
CHROME_HISTORY_PATH = os.path.expandvars(
    r"%LOCALAPPDATA%\Google\Chrome\User Data\Profile 6\History"
)
LAST_SYNC_FILE = os.path.join(os.path.dirname(__file__), "last_sync.json")
BATCH_SIZE = 100


def unix_to_chrome_ts(unix_ts: int) -> int:
    return (unix_ts + CHROME_EPOCH_OFFSET) * 1_000_000


def chrome_ts_to_unix(chrome_ts: int) -> int:
    return int(chrome_ts / 1_000_000) - CHROME_EPOCH_OFFSET


def read_last_sync() -> int | None:
    if os.path.exists(LAST_SYNC_FILE):
        with open(LAST_SYNC_FILE) as f:
            return json.load(f).get("last_sync_unix")
    return None


def write_last_sync(unix_ts: int):
    with open(LAST_SYNC_FILE, "w") as f:
        json.dump({"last_sync_unix": unix_ts}, f)


def load_history(since_unix: int | None) -> list[dict]:
    """Fetch visits from Chrome's SQLite DB newer than since_unix (Unix timestamp)."""
    tmp = tempfile.mktemp(suffix=".db")
    shutil.copy2(CHROME_HISTORY_PATH, tmp)  # Chrome locks the DB while open

    try:
        conn = sqlite3.connect(tmp)
        conn.row_factory = sqlite3.Row

        if since_unix:
            cutoff_chrome = unix_to_chrome_ts(since_unix)
            rows = conn.execute(
                "SELECT url, title, last_visit_time FROM urls "
                "WHERE last_visit_time > ? ORDER BY last_visit_time ASC",
                (cutoff_chrome,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT url, title, last_visit_time FROM urls "
                "ORDER BY last_visit_time ASC"
            ).fetchall()

        conn.close()
    finally:
        os.remove(tmp)

    return [
        {
            "url": row["url"],
            "title": row["title"] or "",
            "visit_time": chrome_ts_to_unix(row["last_visit_time"]),
        }
        for row in rows
    ]


def post_batches(entries: list[dict], base_url: str) -> int:
    total = 0
    for i in range(0, len(entries), BATCH_SIZE):
        batch = entries[i : i + BATCH_SIZE]
        resp = requests.post(f"{base_url}/ingest", json={"entries": batch})
        if not resp.ok:
            print(f"\n  ERROR on batch {i//BATCH_SIZE + 1}: HTTP {resp.status_code}")
            print(f"  {resp.text[:1000]}")
            resp.raise_for_status()
        total += resp.json()["ingested"]
        print(f"  ingested {total}/{len(entries)}", end="\r")
    print()
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--full", action="store_true", help="Ignore last sync, send all history")
    parser.add_argument("--port", type=int, default=8000, help="Backend port")
    args = parser.parse_args()

    base_url = f"http://localhost:{args.port}"
    since = None if args.full else read_last_sync()

    if since:
        from datetime import datetime
        label = f"since {datetime.fromtimestamp(since).strftime('%Y-%m-%d %H:%M')}"
    else:
        label = "all history (full sync)"

    print(f"Reading Chrome history ({label}) ...")
    sync_start = int(time.time())

    entries = load_history(since)
    if not entries:
        print("No new entries since last sync.")
    else:
        print(f"Found {len(entries)} new entries — posting to {base_url} ...")
        post_batches(entries, base_url)
        write_last_sync(sync_start)
        print(f"Last sync timestamp saved.")
