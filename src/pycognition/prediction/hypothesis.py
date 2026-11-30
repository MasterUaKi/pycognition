# File: src/pycognition/prediction/hypothesis.py
# Version: 1.4.0 | Release Date: 2026-11-30
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class PredictionDirection(str, Enum):
    """Направление прогнозируемого изменения целевой наблюдаемой величины."""
    UP = "UP"
    DOWN = "DOWN"
    FLAT = "FLAT"
    VOLATILE = "VOLATILE"


class HypothesisStatus(str, Enum):
    """Жизненный цикл проверяемой темпоральной гипотезы."""
    PENDING = "PENDING"        # Ожидает наступления момента target_time
    VERIFIED = "VERIFIED"      # Сверена с фактическим наблюдением
    EXPIRED = "EXPIRED"        # Окно верификации истекло без поступления фактических данных
    INVALIDATED = "INVALIDATED"  # Аннулирована из-за сбоя источника или ошибки сущности


class EvidenceLink(BaseModel):
    """Доказательная связь между гипотезой и узлом/переходом в TemporalEventGraph."""
    canonical_id: str
    edge_id: Optional[str] = None
    source_id: str
    summary: str
    weight: float = Field(default=1.0, ge=0.0, le=1.0)
    observed_at: datetime


class Hypothesis(BaseModel):
    """Формализованная, фальсифицируемая гипотеза о состоянии сущности в момент t + delta_t."""
    hypothesis_id: str
    target_canonical_id: str
    target_metric: str = "value"
    direction: PredictionDirection
    predicted_delta_pct: Optional[float] = None
    predicted_value: Optional[float] = None
    baseline_value: Optional[float] = None
    probability: float = Field(..., ge=0.0, le=1.0, description="Откалиброванная вероятность исхода")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Внутренняя уверенность предиктора")
    horizon_seconds: int = Field(..., gt=0)
    issued_at: datetime
    target_time: datetime
    status: HypothesisStatus = HypothesisStatus.PENDING
    rationale: str = ""
    evidence: List[EvidenceLink] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def create(
        cls,
        target_canonical_id: str,
        direction: PredictionDirection,
        probability: float,
        confidence: float,
        horizon_seconds: int,
        target_metric: str = "value",
        predicted_delta_pct: Optional[float] = None,
        predicted_value: Optional[float] = None,
        baseline_value: Optional[float] = None,
        issued_at: Optional[datetime] = None,
        rationale: str = "",
        evidence: Optional[List[EvidenceLink]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> "Hypothesis":
        now = issued_at or datetime.now(timezone.utc)
        target_dt = now + timedelta(seconds=horizon_seconds)
        raw_sig = (
            f"{target_canonical_id}|{target_metric}|{direction.value}|"
            f"{now.isoformat()}|{horizon_seconds}"
        )
        hid = "hyp_" + hashlib.sha256(raw_sig.encode("utf-8")).hexdigest()[:20]
        return cls(
            hypothesis_id=hid,
            target_canonical_id=target_canonical_id,
            target_metric=target_metric,
            direction=direction,
            predicted_delta_pct=predicted_delta_pct,
            predicted_value=predicted_value,
            baseline_value=baseline_value,
            probability=probability,
            confidence=confidence,
            horizon_seconds=horizon_seconds,
            issued_at=now,
            target_time=target_dt,
            rationale=rationale,
            evidence=evidence or [],
            metadata=metadata or {},
        )


class HypothesisStore:
    """SQLite-хранилище гипотез с поддержкой выборки созревших прогнозов для верификации."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self.db_path = str(db_path)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.execute("""
                CREATE TABLE IF NOT EXISTS hypotheses (
                    hypothesis_id TEXT PRIMARY KEY,
                    target_canonical_id TEXT NOT NULL,
                    target_metric TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    predicted_delta_pct REAL,
                    predicted_value REAL,
                    baseline_value REAL,
                    probability REAL NOT NULL,
                    confidence REAL NOT NULL,
                    horizon_seconds INTEGER NOT NULL,
                    issued_at TEXT NOT NULL,
                    target_time TEXT NOT NULL,
                    status TEXT NOT NULL,
                    rationale TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    metadata_json TEXT NOT NULL
                )
            """)
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_hyp_status_target ON hypotheses(status, target_time)"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_hyp_entity ON hypotheses(target_canonical_id)"
            )

    def save(self, hypothesis: Hypothesis) -> None:
        with self._conn:
            self._conn.execute("""
                INSERT OR REPLACE INTO hypotheses (
                    hypothesis_id, target_canonical_id, target_metric, direction,
                    predicted_delta_pct, predicted_value, baseline_value,
                    probability, confidence, horizon_seconds,
                    issued_at, target_time, status, rationale, evidence_json, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                hypothesis.hypothesis_id,
                hypothesis.target_canonical_id,
                hypothesis.target_metric,
                hypothesis.direction.value,
                hypothesis.predicted_delta_pct,
                hypothesis.predicted_value,
                hypothesis.baseline_value,
                hypothesis.probability,
                hypothesis.confidence,
                hypothesis.horizon_seconds,
                hypothesis.issued_at.isoformat(),
                hypothesis.target_time.isoformat(),
                hypothesis.status.value,
                hypothesis.rationale,
                json.dumps([e.model_dump(mode="json") for e in hypothesis.evidence], ensure_ascii=False),
                json.dumps(hypothesis.metadata, ensure_ascii=False, default=str),
            ))

    def get(self, hypothesis_id: str) -> Optional[Hypothesis]:
        cur = self._conn.execute(
            "SELECT * FROM hypotheses WHERE hypothesis_id = ?",
            (hypothesis_id,),
        )
        row = cur.fetchone()
        return self._row_to_hypothesis(row) if row else None

    def get_due_hypotheses(
        self,
        reference_time: Optional[datetime] = None,
        target_canonical_id: Optional[str] = None,
    ) -> List[Hypothesis]:
        """Возвращает все PENDING-гипотезы, у которых target_time <= reference_time."""
        now = reference_time or datetime.now(timezone.utc)
        if target_canonical_id:
            cur = self._conn.execute(
                """
                SELECT * FROM hypotheses
                WHERE status = ? AND target_time <= ? AND target_canonical_id = ?
                ORDER BY target_time ASC
                """,
                (HypothesisStatus.PENDING.value, now.isoformat(), target_canonical_id),
            )
        else:
            cur = self._conn.execute(
                """
                SELECT * FROM hypotheses
                WHERE status = ? AND target_time <= ?
                ORDER BY target_time ASC
                """,
                (HypothesisStatus.PENDING.value, now.isoformat()),
            )
        return [self._row_to_hypothesis(r) for r in cur.fetchall()]

    def update_status(self, hypothesis_id: str, status: HypothesisStatus) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE hypotheses SET status = ? WHERE hypothesis_id = ?",
                (status.value, hypothesis_id),
            )

    def close(self) -> None:
        self._conn.close()

    @staticmethod
    def _row_to_hypothesis(row: sqlite3.Row) -> Hypothesis:
        raw_ev = json.loads(row["evidence_json"])
        evidence = [EvidenceLink.model_validate(item) for item in raw_ev]
        return Hypothesis(
            hypothesis_id=row["hypothesis_id"],
            target_canonical_id=row["target_canonical_id"],
            target_metric=row["target_metric"],
            direction=PredictionDirection(row["direction"]),
            predicted_delta_pct=row["predicted_delta_pct"],
            predicted_value=row["predicted_value"],
            baseline_value=row["baseline_value"],
            probability=float(row["probability"]),
            confidence=float(row["confidence"]),
            horizon_seconds=int(row["horizon_seconds"]),
            issued_at=datetime.fromisoformat(row["issued_at"]),
            target_time=datetime.fromisoformat(row["target_time"]),
            status=HypothesisStatus(row["status"]),
            rationale=row["rationale"],
            evidence=evidence,
            metadata=json.loads(row["metadata_json"]),
        )
