"""Persistent, append-only run and verification storage with SQLite/MongoDB adapters."""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path


class SQLiteStore:
    kind = "SQLite"

    def __init__(self, path: str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            for table in ("runs", "replays"):
                conn.execute(f"CREATE TABLE IF NOT EXISTS {table} (id TEXT PRIMARY KEY, project_id TEXT NOT NULL, created_at TEXT NOT NULL, document TEXT NOT NULL)")
                conn.execute(f"CREATE INDEX IF NOT EXISTS idx_{table}_project ON {table}(project_id, created_at DESC)")

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path, timeout=10)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _put(self, table: str, doc: dict, *, ignore_existing=False):
        with self.connect() as conn:
            clause = "OR IGNORE" if ignore_existing else ""
            conn.execute(
                f"INSERT {clause} INTO {table}(id,project_id,created_at,document) VALUES (?,?,?,?)",
                (doc["id"], doc["project_id"], doc["created_at"], json.dumps(doc, ensure_ascii=False, allow_nan=False)),
            )

    def save_run(self, run, *, seed=False):
        self._put("runs", run, ignore_existing=seed)

    def save_replay(self, replay):
        self._put("replays", replay)

    def _get(self, table, item_id):
        with self.connect() as conn:
            row = conn.execute(f"SELECT document FROM {table} WHERE id=?", (item_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def get_run(self, run_id):
        return self._get("runs", run_id)

    def _list(self, table, project_id=None, limit=200):
        with self.connect() as conn:
            if project_id is None:
                rows = conn.execute(f"SELECT document FROM {table} ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)).fetchall()
            else:
                rows = conn.execute(f"SELECT document FROM {table} WHERE project_id=? ORDER BY created_at DESC, id DESC LIMIT ?", (project_id, limit)).fetchall()
        return [json.loads(row[0]) for row in rows]

    def list_runs(self, project_id=None, limit=200):
        return self._list("runs", project_id, limit)

    def list_replays(self, project_id, limit=50):
        return self._list("replays", project_id, limit)

    def ping(self):
        with self.connect() as conn:
            conn.execute("SELECT 1").fetchone()

    def close(self):
        pass


class MongoStore:
    kind = "MongoDB"

    def __init__(self, uri: str, db_name: str):
        # Never silently fall back when MongoDB was explicitly configured.
        from pymongo import MongoClient, ASCENDING, DESCENDING
        self.client = MongoClient(uri, serverSelectionTimeoutMS=5000, connectTimeoutMS=5000, socketTimeoutMS=10000)
        self.db = self.client[db_name]
        self.ping()
        for name in ("runs", "replays"):
            self.db[name].create_index([("project_id", ASCENDING), ("created_at", DESCENDING)])

    @staticmethod
    def _without_id(doc):
        if doc is None:
            return None
        doc.pop("_id", None)
        return doc

    def save_run(self, run, *, seed=False):
        doc = {**run, "_id": run["id"]}
        if seed:
            self.db.runs.update_one({"_id":run["id"]}, {"$setOnInsert":doc}, upsert=True)
        else:
            self.db.runs.insert_one(doc)

    def save_replay(self, replay):
        self.db.replays.insert_one({**replay, "_id":replay["id"]})

    def get_run(self, run_id):
        return self._without_id(self.db.runs.find_one({"_id": run_id}))

    def _list(self, name, project_id, limit):
        query = {"project_id":project_id} if project_id is not None else {}
        return [self._without_id(doc) for doc in self.db[name].find(query).sort([("created_at",-1),("_id",-1)]).limit(limit)]

    def list_runs(self, project_id=None, limit=200):
        return self._list("runs", project_id, limit)

    def list_replays(self, project_id, limit=50):
        return self._list("replays", project_id, limit)

    def ping(self):
        self.client.admin.command("ping")

    def close(self):
        self.client.close()


def open_store():
    uri = os.getenv("MONGODB_URI", "").strip()
    if uri:
        return MongoStore(uri, os.getenv("DB_NAME", "direly"))
    return SQLiteStore(os.getenv("DIRELY_DB_PATH", "data/direly.sqlite3"))
