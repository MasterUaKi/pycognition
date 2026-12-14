# File: src/pycognition/acquisition/cache.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: SQLite WAL response cache with TTL, ETag/Last-Modified support, and SHA-256 deduplication.
# DE: SQLite-WAL-Antwortcache mit TTL, ETag/Last-Modified-Unterstützung und SHA-256-Deduplizierung.

from __future__ import annotations

import hashlib
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class CachedEntry:
    """Represents a stored HTTP document in SQLiteResponseCache."""

    url: str
    final_url: str
    domain: str
    status_code: int
    etag: str | None
    last_modified: str | None
    content_sha256: str
    content: str
    fetched_at_epoch: float
    expires_at_epoch: float


def compute_sha256(text: str) -> str:
    """Compute hex-encoded SHA-256 digest of UTF-8 text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class SQLiteResponseCache:
    """Persistent local HTML/JSON response cache backed by SQLite in WAL mode."""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = Path(db_path)
        if str(self._db_path) != ":memory:":
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._configure_pragmas()
        self._init_schema()

    def _configure_pragmas(self) -> None:
        with self._conn:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA synchronous=NORMAL;")
            self._conn.execute("PRAGMA busy_timeout=5000;")

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS http_cache (
                    url_sha256 TEXT PRIMARY KEY,
                    url TEXT NOT NULL,
                    final_url TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    status_code INTEGER NOT NULL,
                    etag TEXT,
                    last_modified TEXT,
                    content_sha256 TEXT NOT NULL,
                    content TEXT NOT NULL,
                    fetched_at_epoch REAL NOT NULL,
                    expires_at_epoch REAL NOT NULL
                );
                """
            )
            self._conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_http_cache_domain_content
                ON http_cache (domain, content_sha256);
                """
            )

    def get_stale(self, url: str) -> CachedEntry | None:
        """Return cached entry regardless of expiration (for conditional revalidation)."""
        url_key = compute_sha256(url)
        cursor = self._conn.execute(
            """
            SELECT url, final_url, domain, status_code, etag, last_modified,
                   content_sha256, content, fetched_at_epoch, expires_at_epoch
            FROM http_cache
            WHERE url_sha256 = ?
            """,
            (url_key,),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        return CachedEntry(
            url=str(row["url"]),
            final_url=str(row["final_url"]),
            domain=str(row["domain"]),
            status_code=int(row["status_code"]),
            etag=str(row["etag"]) if row["etag"] is not None else None,
            last_modified=str(row["last_modified"]) if row["last_modified"] is not None else None,
            content_sha256=str(row["content_sha256"]),
            content=str(row["content"]),
            fetched_at_epoch=float(row["fetched_at_epoch"]),
            expires_at_epoch=float(row["expires_at_epoch"]),
        )

    def get_fresh(self, url: str, now_epoch: float | None = None) -> CachedEntry | None:
        """Return cached entry only if its TTL has not yet expired."""
        entry = self.get_stale(url)
        if entry is None:
            return None
        current = time.time() if now_epoch is None else now_epoch
        if entry.expires_at_epoch > current:
            return entry
        return None

    def put(
        self,
        *,
        url: str,
        final_url: str,
        domain: str,
        status_code: int,
        content: str,
        ttl_sec: int,
        etag: str | None = None,
        last_modified: str | None = None,
        now_epoch: float | None = None,
    ) -> CachedEntry:
        """Insert or update a response in the local SQLite cache."""
        current = time.time() if now_epoch is None else now_epoch
        url_key = compute_sha256(url)
        content_hash = compute_sha256(content)
        expires_at = current + max(0, ttl_sec)

        with self._conn:
            self._conn.execute(
                """
                INSERT INTO http_cache (
                    url_sha256, url, final_url, domain, status_code,
                    etag, last_modified, content_sha256, content,
                    fetched_at_epoch, expires_at_epoch
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(url_sha256) DO UPDATE SET
                    final_url = excluded.final_url,
                    domain = excluded.domain,
                    status_code = excluded.status_code,
                    etag = COALESCE(excluded.etag, http_cache.etag),
                    last_modified = COALESCE(excluded.last_modified, http_cache.last_modified),
                    content_sha256 = excluded.content_sha256,
                    content = excluded.content,
                    fetched_at_epoch = excluded.fetched_at_epoch,
                    expires_at_epoch = excluded.expires_at_epoch
                """,
                (
                    url_key,
                    url,
                    final_url,
                    domain,
                    status_code,
                    etag,
                    last_modified,
                    content_hash,
                    content,
                    current,
                    expires_at,
                ),
            )
        return CachedEntry(
            url=url,
            final_url=final_url,
            domain=domain,
            status_code=status_code,
            etag=etag,
            last_modified=last_modified,
            content_sha256=content_hash,
            content=content,
            fetched_at_epoch=current,
            expires_at_epoch=expires_at,
        )

    def touch_ttl(self, url: str, ttl_sec: int, now_epoch: float | None = None) -> CachedEntry | None:
        """Extend TTL of an existing entry after HTTP 304 Not Modified."""
        existing = self.get_stale(url)
        if existing is None:
            return None
        current = time.time() if now_epoch is None else now_epoch
        expires_at = current + max(0, ttl_sec)
        url_key = compute_sha256(url)
        with self._conn:
            self._conn.execute(
                """
                UPDATE http_cache
                SET fetched_at_epoch = ?, expires_at_epoch = ?
                WHERE url_sha256 = ?
                """,
                (current, expires_at, url_key),
            )
        return CachedEntry(
            url=existing.url,
            final_url=existing.final_url,
            domain=existing.domain,
            status_code=existing.status_code,
            etag=existing.etag,
            last_modified=existing.last_modified,
            content_sha256=existing.content_sha256,
            content=existing.content,
            fetched_at_epoch=current,
            expires_at_epoch=expires_at,
        )

    def has_seen_content(self, domain: str, content_sha256: str) -> bool:
        """Check whether identical payload content was already stored for this domain."""
        cursor = self._conn.execute(
            """
            SELECT 1 FROM http_cache
            WHERE domain = ? AND content_sha256 = ?
            LIMIT 1
            """,
            (domain.strip().lower(), content_sha256),
        )
        return cursor.fetchone() is not None

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self._conn.close()
