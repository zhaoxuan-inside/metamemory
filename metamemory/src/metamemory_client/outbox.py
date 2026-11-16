"""客户端持久采集队列：先存真实事件，再投递；离线不伪装远端已保存。"""

import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager

from .http import ClientError


class CaptureOutbox:
    def __init__(self, config):
        self.config = config
        directory = config.data_path()
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = directory / "capture.db"
        with self.connection() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, endpoint TEXT NOT NULL, "
                "payload TEXT NOT NULL, state TEXT NOT NULL, task_id TEXT, error TEXT)"
            )
        os.chmod(self.path, 0o600)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def enqueue(self, event):
        identity = hashlib.sha256((self.config.url + "\n" + event["source_uri"]).encode()).hexdigest()
        with self.connection() as db:
            existing = db.execute("SELECT payload FROM events WHERE id=?", (identity,)).fetchone()
            if existing is not None and json.loads(existing["payload"])["content"] != event["content"]:
                raise ValueError("同一采集来源不能覆盖不同内容")
            db.execute(
                "INSERT OR IGNORE INTO events VALUES(?,?,?,'pending',NULL,NULL)",
                (identity, self.config.url, json.dumps(event, ensure_ascii=False)),
            )
        return identity

    def flush(self, client, limit=100):
        with self.connection() as db:
            rows = db.execute(
                "SELECT * FROM events WHERE endpoint=? AND state='pending' LIMIT ?", (self.config.url, limit)
            ).fetchall()
        results = []
        for row in rows:
            try:
                accepted = client.add(json.loads(row["payload"]))
                state, task, error = "accepted", accepted["task_id"], None
            except (OSError, ClientError, ValueError) as exc:
                state = (
                    "failed"
                    if isinstance(exc, ClientError) and 400 <= exc.status < 500 and exc.status != 429
                    else "pending"
                )
                task, error = None, str(exc)
            with self.connection() as db:
                db.execute("UPDATE events SET state=?,task_id=?,error=? WHERE id=?", (state, task, error, row["id"]))
            results.append({"capture_id": row["id"], "state": state, "task_id": task, "error": error})
            if state == "pending":
                break
        return results

    def get(self, identity):
        with self.connection() as db:
            row = db.execute(
                "SELECT id AS capture_id,state,task_id,error FROM events WHERE id=?", (identity,)
            ).fetchone()
            return dict(row) if row else None
