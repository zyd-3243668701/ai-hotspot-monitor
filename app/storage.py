# -*- coding: utf-8 -*-
"""存储：SQLite（WAL）+ JSONL 双写。线程安全（FastAPI 线程池访问同一连接需加锁）。

SQLite 表：items / keywords / runs / settings
JSONL：data/items.jsonl 每行一条 AuditedItem（与 DB 同构，便于 diff 与审计）
"""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from app.logger import logger
from app.models import AuditedItem

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    item_id         TEXT PRIMARY KEY,
    run_id          TEXT NOT NULL,
    keyword         TEXT NOT NULL,
    source          TEXT NOT NULL,
    title           TEXT NOT NULL,
    summary         TEXT,
    content         TEXT,
    url             TEXT NOT NULL,
    published_at    TEXT,
    fetched_at      TEXT,
    fetch_status    TEXT,
    dedup_of        TEXT,
    scores          TEXT,
    weighted_total  REAL,
    verdict         TEXT,
    reason          TEXT,
    auditor         TEXT,
    model           TEXT,
    prompt_tokens   INTEGER DEFAULT 0,
    completion_tokens INTEGER DEFAULT 0,
    audit_ms        INTEGER DEFAULT 0,
    source_meta     TEXT,
    last_seen_at    TEXT,
    reuse_count     INTEGER DEFAULT 0,
    created_at      TEXT
);
CREATE INDEX IF NOT EXISTS idx_items_verdict ON items(verdict);
CREATE INDEX IF NOT EXISTS idx_items_score ON items(weighted_total DESC);
CREATE INDEX IF NOT EXISTS idx_items_created ON items(created_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_items_url_keyword ON items(url, keyword);

CREATE TABLE IF NOT EXISTS keywords (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    word        TEXT UNIQUE NOT NULL,
    active      INTEGER DEFAULT 1,
    audit_layer TEXT,
    created_at  TEXT
);

CREATE TABLE IF NOT EXISTS runs (
    run_id      TEXT PRIMARY KEY,
    started_at  TEXT,
    finished_at TEXT,
    status      TEXT,
    keywords_n  INTEGER DEFAULT 0,
    fetched_n   INTEGER DEFAULT 0,
    push_n      INTEGER DEFAULT 0,
    review_n    INTEGER DEFAULT 0,
    drop_n      INTEGER DEFAULT 0,
    notify_n    INTEGER DEFAULT 0,
    reuse_n     INTEGER DEFAULT 0,
    error       TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    key         TEXT PRIMARY KEY,
    value       TEXT
);
"""


class Storage:
    def __init__(self, db_path: Path | str | None = None, jsonl_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path else DATA_DIR / "app.db"
        self.jsonl_path = Path(jsonl_path) if jsonl_path else DATA_DIR / "items.jsonl"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.jsonl_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.executescript(_SCHEMA)
            # 兼容旧库：补充缺失列
            for col in ("source_meta TEXT", "audit_layer TEXT",
                        "last_seen_at TEXT", "reuse_count INTEGER DEFAULT 0"):
                try:
                    self._conn.execute(f"ALTER TABLE items ADD COLUMN {col}")
                    self._conn.commit()
                except sqlite3.OperationalError:
                    pass
            try:
                self._conn.execute("ALTER TABLE keywords ADD COLUMN audit_layer TEXT")
                self._conn.commit()
            except sqlite3.OperationalError:
                pass
            try:
                self._conn.execute("ALTER TABLE runs ADD COLUMN reuse_n INTEGER DEFAULT 0")
                self._conn.commit()
            except sqlite3.OperationalError:
                pass
            self._conn.commit()

    # ---------- items ----------
    def insert_item(self, item: AuditedItem) -> str:
        row = item.to_dict()
        with self._lock:
            self._conn.execute(
                """INSERT OR IGNORE INTO items (
                    item_id, run_id, keyword, source, title, summary, content, url,
                    published_at, fetched_at, fetch_status, dedup_of, scores,
                    weighted_total, verdict, reason, auditor, model,
                    prompt_tokens, completion_tokens, audit_ms, source_meta,
                    last_seen_at, reuse_count, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,?)""",
                (
                    row["item_id"], row["run_id"], row["keyword"], row["source"], row["title"],
                    row["summary"], row["content"], row["url"], row["published_at"], row["fetched_at"],
                    row["fetch_status"], row["dedup_of"], json.dumps(row["scores"], ensure_ascii=False),
                    row["weighted_total"], row["verdict"], row["reason"], row["auditor"], row["model"],
                    row["prompt_tokens"], row["completion_tokens"], row["audit_ms"],
                    json.dumps(row.get("source_meta") or {}, ensure_ascii=False),
                    row["created_at"], row["created_at"],
                ),
            )
            self._conn.commit()
        with self.jsonl_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        return row["item_id"]

    def get_reuse_index(self) -> dict[tuple[str, str], dict]:
        """复用索引：{(url, keyword): row}，只含复用所需字段。"""
        with self._lock:
            rows = self._conn.execute(
                "SELECT item_id, url, keyword, scores, weighted_total, verdict, created_at, auditor FROM items"
            ).fetchall()
        out: dict[tuple[str, str], dict] = {}
        for row in rows:
            d = dict(row)
            d["scores"] = json.loads(d.get("scores") or "{}")
            out[(d["url"], d["keyword"])] = d
        return out

    def update_reused_item(self, item_id: str, run_id: str, last_seen_at: str,
                           scores: dict, weighted_total: float, verdict: str,
                           reason: str | None = None) -> None:
        """增量复用：只更新既有行（run 归属/最后出现/重算后的分数），不新增记录。"""
        with self._lock:
            self._conn.execute(
                """UPDATE items SET run_id=?, last_seen_at=?, scores=?, weighted_total=?,
                   verdict=?, reason=COALESCE(?, reason),
                   reuse_count=COALESCE(reuse_count, 0) + 1
                   WHERE item_id=?""",
                (run_id, last_seen_at, json.dumps(scores, ensure_ascii=False),
                 weighted_total, verdict, reason, item_id),
            )
            self._conn.commit()

    def prune_runs(self, keep: int) -> list[str]:
        """只保留最近 keep 轮（按条目最新出现时间），返回被清理的 run_id 列表。"""
        with self._lock:
            rows = self._conn.execute(
                "SELECT run_id, MAX(COALESCE(last_seen_at, created_at)) mx FROM items GROUP BY run_id ORDER BY mx DESC"
            ).fetchall()
        old_ids = [r["run_id"] for r in rows[int(keep):]]
        for rid in old_ids:
            with self._lock:
                self._conn.execute("DELETE FROM items WHERE run_id=?", (rid,))
                self._conn.execute("DELETE FROM runs WHERE run_id=?", (rid,))
                self._conn.commit()
        return old_ids

    def get_item(self, ident: str) -> dict | None:
        with self._lock:
            cur = self._conn.execute(
                "SELECT * FROM items WHERE item_id=? OR url LIKE ? ORDER BY created_at DESC LIMIT 1",
                (ident, f"%{ident}%"),
            )
            row = cur.fetchone()
            if not row:
                return None
            data = dict(row)
        data["scores"] = json.loads(data.get("scores") or "{}")
        data["source_meta"] = json.loads(data.get("source_meta") or "{}")
        return data

    def list_items(self, verdict: str | None = None, keyword: str | None = None,
                   source: str | None = None, limit: int = 200,
                   order: str = "score") -> list[dict]:
        sql = "SELECT * FROM items WHERE 1=1"
        params: list = []
        if verdict:
            sql += " AND verdict=?"
            params.append(verdict)
        if keyword:
            sql += " AND keyword=?"
            params.append(keyword)
        if source:
            sql += " AND source=?"
            params.append(source)
        if order == "recent":
            sql += " ORDER BY COALESCE(last_seen_at, created_at) DESC"
        else:
            sql += " ORDER BY weighted_total DESC, COALESCE(last_seen_at, created_at) DESC"
        sql += " LIMIT ?"
        params.append(limit)
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        out = []
        for row in rows:
            data = dict(row)
            data["scores"] = json.loads(data.get("scores") or "{}")
            data["source_meta"] = json.loads(data.get("source_meta") or "{}")
            out.append(data)
        return out

    # ---------- keywords ----------
    def upsert_keywords(self, words: list[str]) -> None:
        from app.models import now_iso

        with self._lock:
            for w in words:
                self._conn.execute(
                    "INSERT INTO keywords(word, active, created_at) VALUES(?,1,?) ON CONFLICT(word) DO NOTHING",
                    (w, now_iso()),
                )
            self._conn.commit()

    def list_keywords(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM keywords ORDER BY id").fetchall()
        return [dict(r) for r in rows]

    def delete_keyword(self, word: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM keywords WHERE word=?", (word,))
            self._conn.commit()

    def set_keyword_layer(self, word: str, layer: dict | None) -> None:
        import json as _json

        with self._lock:
            self._conn.execute("UPDATE keywords SET audit_layer=? WHERE word=?",
                               (_json.dumps(layer, ensure_ascii=False) if layer else None, word))
            self._conn.commit()

    def get_keyword_layer(self, word: str) -> dict | None:
        import json as _json

        with self._lock:
            row = self._conn.execute("SELECT audit_layer FROM keywords WHERE word=?", (word,)).fetchone()
        if not row or not row["audit_layer"]:
            return None
        try:
            return _json.loads(row["audit_layer"])
        except ValueError:
            return None

    # ---------- runs ----------
    def start_run(self, run_id: str, keywords_n: int) -> None:
        from app.models import now_iso

        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO runs(run_id, started_at, status, keywords_n) VALUES(?,?,?,?)",
                (run_id, now_iso(), "running", keywords_n),
            )
            self._conn.commit()

    def finish_run(self, run_id: str, status: str, fetched_n: int = 0, push_n: int = 0,
                   review_n: int = 0, drop_n: int = 0, notify_n: int = 0,
                   reuse_n: int = 0, error: str | None = None) -> None:
        from app.models import now_iso

        with self._lock:
            self._conn.execute(
                "UPDATE runs SET finished_at=?, status=?, fetched_n=?, push_n=?, review_n=?, drop_n=?, notify_n=?, reuse_n=?, error=? WHERE run_id=?",
                (now_iso(), status, fetched_n, push_n, review_n, drop_n, notify_n, reuse_n, error, run_id),
            )
            self._conn.commit()

    def list_runs(self, limit: int = 10) -> list[dict]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM runs ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    # ---------- settings ----------
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        with self._lock:
            row = self._conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO settings(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def default_storage() -> Storage:
    return Storage()
