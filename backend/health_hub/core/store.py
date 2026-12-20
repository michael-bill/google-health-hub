"""Private SQLite persistence with explicit tenant keys and operational telemetry."""

import hashlib
import json
import logging
import os
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from .errors import HealthError

logger = logging.getLogger("health_mcp.usage")


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)
        os.chmod(self.path, 0o600)
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY, label TEXT NOT NULL UNIQUE,
                    token_hash TEXT NOT NULL UNIQUE, enabled INTEGER NOT NULL DEFAULT 1,
                    account_hash TEXT, created_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS cache (
                    owner TEXT NOT NULL, credentials TEXT NOT NULL, key TEXT NOT NULL,
                    payload TEXT NOT NULL, fetched_at REAL NOT NULL, expires_at REAL NOT NULL,
                    PRIMARY KEY(owner, credentials, key));
                CREATE TABLE IF NOT EXISTS write_receipts (
                    owner TEXT NOT NULL, fingerprint TEXT NOT NULL, record_id TEXT,
                    created_at REAL NOT NULL, PRIMARY KEY(owner, fingerprint));
                CREATE TABLE IF NOT EXISTS logged_records (
                    owner TEXT NOT NULL, record_hash TEXT NOT NULL, fingerprint TEXT NOT NULL,
                    confirmation_hash TEXT, expires_at REAL, deleting INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY(owner, record_hash));
                CREATE TABLE IF NOT EXISTS cursors (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, credentials TEXT NOT NULL,
                    spec TEXT NOT NULL, expires_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS exports (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, credentials TEXT NOT NULL,
                    cursor TEXT, count INTEGER NOT NULL DEFAULT 0,
                    complete INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS usage_events (
                    id INTEGER PRIMARY KEY, at TEXT NOT NULL, user_id TEXT,
                    tool TEXT NOT NULL, outcome TEXT NOT NULL, error_code TEXT,
                    duration_ms REAL NOT NULL, google_requests INTEGER NOT NULL,
                    token_refreshes INTEGER NOT NULL, cache_hits INTEGER NOT NULL,
                    records INTEGER NOT NULL);
                CREATE INDEX IF NOT EXISTS usage_time ON usage_events(at);
                CREATE INDEX IF NOT EXISTS usage_user_tool ON usage_events(user_id, tool);
                PRAGMA user_version=1;
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def add_user(self, label: str, token: str | None = None) -> tuple[str, str]:
        token = token or secrets.token_urlsafe(48)
        uid = str(uuid.uuid4())
        with self.connect() as db:
            db.execute(
                "INSERT INTO users(id,label,token_hash,created_at) VALUES(?,?,?,?)",
                (uid, label, digest(token), time.time()),
            )
        return uid, token

    def authenticate(self, token: str) -> str | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT id FROM users WHERE token_hash=? AND enabled=1",
                (digest(token),),
            ).fetchone()
        return row["id"] if row else None

    def bind_account(self, uid: str, account: str) -> bool:
        with self.connect() as db:
            db.execute(
                "UPDATE users SET account_hash=? WHERE id=? AND account_hash IS NULL",
                (digest(account), uid),
            )
            row = db.execute(
                "SELECT account_hash FROM users WHERE id=? AND enabled=1", (uid,)
            ).fetchone()
        return bool(row and row["account_hash"] == digest(account))

    def disable_user(self, label: str) -> int:
        with self.connect() as db:
            return db.execute("UPDATE users SET enabled=0 WHERE label=?", (label,)).rowcount

    def cache_get(self, owner: str, credentials: str, key: str) -> tuple[dict, float] | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT payload,fetched_at FROM cache WHERE owner=? AND credentials=? AND key=? AND expires_at>?",
                (owner, credentials, key, time.time()),
            ).fetchone()
        return (json.loads(row["payload"]), row["fetched_at"]) if row else None

    def cache_put(self, owner: str, credentials: str, key: str, payload: dict, ttl: int) -> None:
        now = time.time()
        with self.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO cache VALUES(?,?,?,?,?,?)",
                (owner, credentials, key, json.dumps(payload), now, now + ttl),
            )

    def reserve_write(self, owner: str, fingerprint: str) -> str | None:
        """A reservation without an ID may already have reached Google."""
        with self.connect() as db:
            db.execute(
                "DELETE FROM write_receipts WHERE owner=? AND fingerprint=? AND created_at<=?",
                (owner, fingerprint, time.time() - 86400),
            )
            inserted = db.execute(
                "INSERT OR IGNORE INTO write_receipts(owner,fingerprint,created_at) VALUES(?,?,?)",
                (owner, fingerprint, time.time()),
            ).rowcount
            if inserted:
                return None
            record_id = db.execute(
                "SELECT record_id FROM write_receipts WHERE owner=? AND fingerprint=?",
                (owner, fingerprint),
            ).fetchone()[0]
            if not record_id:
                raise HealthError("WRITE_UNCONFIRMED_CHECK_GOOGLE")
            return record_id

    @staticmethod
    def record_hash(name: str, record_id: str) -> str:
        return digest(f"{name}/{record_id}")

    def finish_write(self, owner: str, fingerprint: str, name: str, record_id: str | None):
        with self.connect() as db:
            db.execute("DELETE FROM cache WHERE owner=?", (owner,))
            db.execute(
                "UPDATE write_receipts SET record_id=? WHERE owner=? AND fingerprint=?",
                (record_id, owner, fingerprint),
            )
            if record_id:
                db.execute(
                    "INSERT OR IGNORE INTO logged_records(owner,record_hash,fingerprint) VALUES(?,?,?)",
                    (owner, self.record_hash(name, record_id), fingerprint),
                )

    def check_logged(self, owner: str, record_hash: str):
        with self.connect() as db:
            record = db.execute(
                "SELECT deleting FROM logged_records WHERE owner=? AND record_hash=?",
                (owner, record_hash),
            ).fetchone()
        if not record:
            raise HealthError("RECORD_NOT_LOGGED_HERE")
        if record["deleting"]:
            raise HealthError("WRITE_UNCONFIRMED_CHECK_GOOGLE")

    def prepare_delete(self, owner: str, record_hash: str, confirmation_hash: str, expires: float):
        with self.connect() as db:
            if not db.execute(
                "UPDATE logged_records SET confirmation_hash=?,expires_at=? "
                "WHERE owner=? AND record_hash=? AND deleting=0",
                (confirmation_hash, expires, owner, record_hash),
            ).rowcount:
                raise HealthError("RECORD_NOT_LOGGED_HERE")

    def reserve_delete(self, owner: str, record_hash: str, confirmation_hash: str):
        # Only one request may spend this preview, including across worker processes.
        with self.connect() as db:
            if not db.execute(
                "UPDATE logged_records SET deleting=1,confirmation_hash=NULL,expires_at=NULL "
                "WHERE owner=? AND record_hash=? AND confirmation_hash=? AND expires_at>? AND deleting=0",
                (owner, record_hash, confirmation_hash, time.time()),
            ).rowcount:
                raise HealthError("DELETE_REVIEW_REQUIRED")

    def finish_delete(
        self,
        owner: str,
        record_hash: str,
        point_id: str,
        outcome: Literal["deleted", "rejected", "unconfirmed"],
    ):
        with self.connect() as db:
            db.execute("DELETE FROM cache WHERE owner=?", (owner,))
            if outcome == "deleted":
                row = db.execute(
                    "DELETE FROM logged_records WHERE owner=? AND record_hash=? RETURNING fingerprint",
                    (owner, record_hash),
                ).fetchone()
                if row:
                    db.execute(
                        "DELETE FROM write_receipts WHERE owner=? AND fingerprint=? AND record_id=?",
                        (owner, row["fingerprint"], point_id),
                    )
            elif outcome == "rejected":
                db.execute(
                    "UPDATE logged_records SET deleting=0 WHERE owner=? AND record_hash=?",
                    (owner, record_hash),
                )
            # A timeout may already have deleted the entry. Keep it locked.

    def release_write(self, owner: str, fingerprint: str):
        with self.connect() as db:
            db.execute(
                "DELETE FROM write_receipts WHERE owner=? AND fingerprint=? AND record_id IS NULL",
                (owner, fingerprint),
            )

    def cursor_put(self, owner: str, credentials: str, spec: dict) -> str:
        cursor = secrets.token_urlsafe(24)
        with self.connect() as db:
            db.execute(
                "INSERT INTO cursors VALUES(?,?,?,?,?)",
                (cursor, owner, credentials, json.dumps(spec), time.time() + 86400),
            )
        return cursor

    def cursor_get(self, owner: str, credentials: str, cursor: str) -> dict | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT spec FROM cursors WHERE id=? AND owner=? AND credentials=? AND expires_at>?",
                (cursor, owner, credentials, time.time()),
            ).fetchone()
        return json.loads(row["spec"]) if row else None

    def export_create(self, owner: str, credentials: str, cursor: str | None) -> str:
        eid = uuid.uuid4().hex
        with self.connect() as db:
            db.execute(
                "INSERT INTO exports(id,owner,credentials,cursor,created_at) VALUES(?,?,?,?,?)",
                (eid, owner, credentials, cursor, time.time()),
            )
        return eid

    def export_get(self, owner: str, credentials: str, eid: str) -> dict | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM exports WHERE id=? AND owner=? AND credentials=?",
                (eid, owner, credentials),
            ).fetchone()
        return dict(row) if row else None

    def export_ready(self, owner: str, eid: str) -> bool:
        with self.connect() as db:
            return (
                db.execute(
                    "SELECT 1 FROM exports WHERE id=? AND owner=? AND complete=1", (eid, owner)
                ).fetchone()
                is not None
            )

    def event(self, user_id, tool, outcome, duration_ms, counters, error_code=None):
        event = dict(
            at=datetime.now(UTC).isoformat(),
            user_id=user_id,
            tool=tool,
            outcome=outcome,
            error_code=error_code,
            duration_ms=round(duration_ms, 2),
            google_requests=counters.google_requests,
            token_refreshes=counters.token_refreshes,
            cache_hits=counters.cache_hits,
            records=counters.records,
        )
        with self.connect() as db:
            db.execute(
                "INSERT INTO usage_events("
                + ",".join(event)
                + ") VALUES("
                + ",".join("?" for _ in event)
                + ")",
                tuple(event.values()),
            )
        logger.info(json.dumps(event, separators=(",", ":")))
        return event

    def stats(self, days: int = 30, *, tools_only=False) -> dict:
        now = datetime.now(UTC)
        since = now - timedelta(days=days)
        conditions = "at>=? AND at<=?"
        if tools_only:
            # Dashboard buckets are UTC calendar days. Ignore HTTP auth and file downloads.
            since = since.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
            conditions += " AND tool NOT IN ('transport_auth', 'download_export')"
        with self.connect() as db:
            db.execute("BEGIN")

            bounds = (since.isoformat(), now.isoformat())

            def rows(sql):
                return [dict(r) for r in db.execute(sql, bounds)]

            return {
                "days": days,
                "since": since.date().isoformat(),
                "by_tool": rows(
                    f"""SELECT tool, COUNT(*) calls, SUM(outcome!='ok') errors,
                              ROUND(AVG(duration_ms),1) avg_ms,
                              SUM(google_requests) google_requests,
                              SUM(cache_hits) cache_hits, SUM(records) records
                       FROM usage_events WHERE {conditions}
                       GROUP BY tool ORDER BY calls DESC, tool"""
                ),
                "by_day": rows(
                    f"""SELECT substr(at,1,10) day, COUNT(*) calls,
                              COUNT(DISTINCT user_id) active_users
                       FROM usage_events WHERE {conditions}
                       GROUP BY day ORDER BY day"""
                ),
                "by_user": rows(
                    f"""SELECT user_id, COUNT(*) calls, MAX(at) last_call
                       FROM usage_events WHERE {conditions} AND user_id IS NOT NULL
                       GROUP BY user_id ORDER BY calls DESC"""
                ),
                "errors": rows(
                    f"""SELECT error_code, COUNT(*) count FROM usage_events
                       WHERE {conditions} AND error_code IS NOT NULL GROUP BY error_code
                       ORDER BY count DESC, error_code"""
                ),
            }

    def prune(self, telemetry_days: int = 90) -> None:
        since = datetime.fromtimestamp(time.time() - telemetry_days * 86400, UTC).isoformat()
        with self.connect() as db:
            db.execute("DELETE FROM cache WHERE expires_at<?", (time.time(),))
            db.execute("DELETE FROM write_receipts WHERE created_at<?", (time.time() - 86400,))
            db.execute("DELETE FROM cursors WHERE expires_at<?", (time.time(),))
            db.execute("DELETE FROM usage_events WHERE at<?", (since,))
