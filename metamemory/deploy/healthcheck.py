"""容器探针；从实际数据库/HTTP 就绪接口读取状态。"""

import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


def main():
    if sys.argv[1] == "api":
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open("http://127.0.0.1:8000/health/ready", timeout=3) as response:
                return 0 if response.status == 200 else 1
        except (urllib.error.URLError, OSError):
            return 1
    if os.environ.get("METAMEMORY_STORAGE_BACKEND") == "postgres":
        import psycopg

        try:
            with psycopg.connect(os.environ["METAMEMORY_STORAGE_POSTGRES_DSN"], connect_timeout=3) as conn:
                row = conn.execute(
                    "SELECT MAX(CAST(value AS DOUBLE PRECISION)) FROM kv_counters WHERE name LIKE 'worker.heartbeat.%'"
                ).fetchone()
            return 0 if row[0] and time.time() - float(row[0]) < 90 else 1
        except psycopg.Error:
            return 1
    path = Path(os.environ["METAMEMORY_STORAGE_DATA_DIR"]) / "metamemory.db"
    try:
        with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=3) as conn:
            row = conn.execute("SELECT MAX(value) FROM kv_counters WHERE name LIKE 'worker.heartbeat.%'").fetchone()
        return 0 if row[0] and time.time() - float(row[0]) < 90 else 1
    except (sqlite3.Error, OSError):
        return 1


if __name__ == "__main__":
    sys.exit(main())
