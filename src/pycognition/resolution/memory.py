# File: src/pycognition/resolution/memory.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Persistent SQLite WAL memory store for learned entity aliases and condition slang facets.
# DE: Persistenter SQLite-WAL-Speicher für gelernte Entitäts-Aliase und Zustands-Slang-Facetten.

from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from pycognition.resolution.normalizer import normalize_listing_text
from pycognition.resolution.schemas import ExtractedFacet


class ExternalAliasMirrorProtocol(Protocol):
    """Optional structural hook for syncing learned aliases with pycognition.temporal.AliasMemoryStore."""

    def record_alias(self, alias: str, canonical_id: str, confidence: float = 1.0) -> Any:
        ...


@dataclass(frozen=True, slots=True)
class LearnedEntityAlias:
    """Stored mapping from a normalized phrase to a canonical entity ID and attributes."""

    normalized_phrase: str
    canonical_id: str
    entity_type: str
    display_name: str
    attributes: dict[str, Any]
    confidence: float
    hit_count: int


class FacetedAliasStore:
    """SQLite WAL store memorizing System 2 entity and facet resolutions for zero-token System 1 reuse."""

    def __init__(
        self,
        db_path: str | Path = ":memory:",
        external_mirror: ExternalAliasMirrorProtocol | None = None,
    ) -> None:
        self._db_path = Path(db_path) if str(db_path) != ":memory:" else db_path
        if isinstance(self._db_path, Path):
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._external_mirror = external_mirror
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
                CREATE TABLE IF NOT EXISTS entity_aliases (
                    normalized_phrase TEXT PRIMARY KEY,
                    canonical_id TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    attributes_json TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    hit_count INTEGER NOT NULL DEFAULT 1,
                    updated_at_epoch REAL NOT NULL
                );
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS facet_aliases (
                    normalized_phrase TEXT PRIMARY KEY,
                    facet_json TEXT NOT NULL,
                    hit_count INTEGER NOT NULL DEFAULT 1,
                    updated_at_epoch REAL NOT NULL
                );
                """
            )

    def remember_entity_alias(
        self,
        phrase: str,
        *,
        canonical_id: str,
        entity_type: str,
        display_name: str,
        attributes: dict[str, Any] | None = None,
        confidence: float = 0.9,
    ) -> LearnedEntityAlias | None:
        """Persist a normalized phrase -> canonical entity mapping."""
        norm = normalize_listing_text(phrase)
        if not norm:
            return None

        clean_canonical = canonical_id.strip().upper()
        attrs = attributes or {}
        now = time.time()

        with self._conn:
            self._conn.execute(
                """
                INSERT INTO entity_aliases (
                    normalized_phrase, canonical_id, entity_type, display_name,
                    attributes_json, confidence, hit_count, updated_at_epoch
                )
                VALUES (?, ?, ?, ?, ?, ?, 1, ?)
                ON CONFLICT(normalized_phrase) DO UPDATE SET
                    canonical_id = excluded.canonical_id,
                    entity_type = excluded.entity_type,
                    display_name = excluded.display_name,
                    attributes_json = excluded.attributes_json,
                    confidence = MAX(entity_aliases.confidence, excluded.confidence),
                    hit_count = entity_aliases.hit_count + 1,
                    updated_at_epoch = excluded.updated_at_epoch
                """,
                (
                    norm,
                    clean_canonical,
                    entity_type.strip(),
                    display_name.strip(),
                    json.dumps(attrs, ensure_ascii=False, sort_keys=True),
                    float(confidence),
                    now,
                ),
            )

        if self._external_mirror is not None:
            try:
                self._external_mirror.record_alias(norm, clean_canonical, confidence=confidence)
            except Exception:
                # External mirror sync is best-effort and must never break primary persistence
                pass

        return self.lookup_entity_in_text(norm)

    def lookup_entity_in_text(self, normalized_text: str) -> LearnedEntityAlias | None:
        """Find the longest learned entity alias contained as a token-aligned phrase in normalized_text."""
        if not normalized_text:
            return None

        cursor = self._conn.execute(
            """
            SELECT normalized_phrase, canonical_id, entity_type, display_name,
                   attributes_json, confidence, hit_count
            FROM entity_aliases
            ORDER BY LENGTH(normalized_phrase) DESC
            """
        )
        padded_text = f" {normalized_text} "
        for row in cursor.fetchall():
            phrase = str(row["normalized_phrase"])
            if f" {phrase} " in padded_text:
                with self._conn:
                    self._conn.execute(
                        """
                        UPDATE entity_aliases
                        SET hit_count = hit_count + 1, updated_at_epoch = ?
                        WHERE normalized_phrase = ?
                        """,
                        (time.time(), phrase),
                    )
                return LearnedEntityAlias(
                    normalized_phrase=phrase,
                    canonical_id=str(row["canonical_id"]),
                    entity_type=str(row["entity_type"]),
                    display_name=str(row["display_name"]),
                    attributes=json.loads(str(row["attributes_json"])),
                    confidence=float(row["confidence"]),
                    hit_count=int(row["hit_count"]) + 1,
                )
        return None

    def remember_facet_alias(self, phrase: str, facet: ExtractedFacet) -> None:
        """Persist a newly discovered slang/condition phrase for deterministic System 1 matching."""
        norm = normalize_listing_text(phrase)
        if not norm:
            return
        now = time.time()
        payload = facet.model_copy(update={"matched_phrase": norm}).model_dump_json()
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO facet_aliases (normalized_phrase, facet_json, hit_count, updated_at_epoch)
                VALUES (?, ?, 1, ?)
                ON CONFLICT(normalized_phrase) DO UPDATE SET
                    facet_json = excluded.facet_json,
                    hit_count = facet_aliases.hit_count + 1,
                    updated_at_epoch = excluded.updated_at_epoch
                """,
                (norm, payload, now),
            )

    def match_learned_facets(self, normalized_text: str) -> list[ExtractedFacet]:
        """Return all learned condition/risk facets present in normalized_text."""
        if not normalized_text:
            return []
        cursor = self._conn.execute(
            """
            SELECT normalized_phrase, facet_json
            FROM facet_aliases
            ORDER BY LENGTH(normalized_phrase) DESC
            """
        )
        padded_text = f" {normalized_text} "
        matched: list[ExtractedFacet] = []
        for row in cursor.fetchall():
            phrase = str(row["normalized_phrase"])
            if f" {phrase} " in padded_text:
                facet = ExtractedFacet.model_validate_json(str(row["facet_json"]))
                matched.append(facet.model_copy(update={"matched_phrase": phrase}))
        return matched

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self._conn.close()
