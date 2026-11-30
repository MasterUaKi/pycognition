# File: src/pycognition/verification/evaluator.py
# Version: 1.4.0 | Release Date: 2026-11-30
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from pydantic import BaseModel, Field

from pycognition.prediction.hypothesis import (
    Hypothesis,
    HypothesisStatus,
    HypothesisStore,
    PredictionDirection,
)
from pycognition.temporal.graph import EntityNode, TemporalEventGraph


# Функция извлечения числового значения целевой метрики из EntityNode:
# (node, target_metric) -> Optional[float]
ActualValueExtractorFn = Callable[[EntityNode, str], Optional[float]]


class VerificationRecord(BaseModel):
    """Результат сверки одной гипотезы с фактическим состоянием сущности."""
    hypothesis_id: str
    target_canonical_id: str
    target_metric: str
    predicted_direction: PredictionDirection
    actual_direction: PredictionDirection
    direction_correct: bool
    predicted_probability: float
    outcome_binary: float = Field(..., ge=0.0, le=1.0)
    brier_score: float = Field(..., ge=0.0, le=1.0)
    baseline_value: Optional[float] = None
    actual_value: Optional[float] = None
    actual_delta_pct: Optional[float] = None
    absolute_error: Optional[float] = None
    verified_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    notes: str = ""


class EvaluationSummary(BaseModel):
    """Агрегированные метрики качества прогнозирования по набору проверенных гипотез."""
    total_evaluated: int = 0
    direction_accuracy: float = 0.0
    mean_brier_score: float = 0.0
    mean_absolute_error: Optional[float] = None
    records: List[VerificationRecord] = Field(default_factory=list)


class HypothesisEvaluator:
    """
    Сопоставляет гипотезы с наступившим target_time с фактическими данными в TemporalEventGraph,
    рассчитывает метрики точности и калибровки вероятностей (Brier Score) и фиксирует итоги.
    """

    def __init__(
        self,
        graph: TemporalEventGraph,
        hypothesis_store: HypothesisStore,
        db_path: str | Path = ":memory:",
        actual_extractor: Optional[ActualValueExtractorFn] = None,
        flat_threshold_pct: float = 0.15,
    ) -> None:
        self.graph = graph
        self.store = hypothesis_store
        self.actual_extractor = actual_extractor or self._default_actual_extractor
        self.flat_threshold_pct = flat_threshold_pct
        self._conn = sqlite3.connect(str(db_path))
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.execute("""
                CREATE TABLE IF NOT EXISTS verification_records (
                    hypothesis_id TEXT PRIMARY KEY,
                    target_canonical_id TEXT NOT NULL,
                    target_metric TEXT NOT NULL,
                    predicted_direction TEXT NOT NULL,
                    actual_direction TEXT NOT NULL,
                    direction_correct INTEGER NOT NULL,
                    predicted_probability REAL NOT NULL,
                    outcome_binary REAL NOT NULL,
                    brier_score REAL NOT NULL,
                    baseline_value REAL,
                    actual_value REAL,
                    actual_delta_pct REAL,
                    absolute_error REAL,
                    verified_at TEXT NOT NULL,
                    notes TEXT NOT NULL
                )
            """)
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ver_entity ON verification_records(target_canonical_id)"
            )

    @staticmethod
    def _default_actual_extractor(node: EntityNode, metric: str) -> Optional[float]:
        """Извлекает числовое значение метрики из attributes узла EntityNode."""
        raw = node.attributes.get(metric)
        if raw is None:
            return None
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None

    def _infer_actual_direction(
        self,
        baseline_val: Optional[float],
        actual_val: Optional[float],
    ) -> Tuple[PredictionDirection, Optional[float]]:
        if baseline_val is None or actual_val is None or baseline_val == 0.0:
            return PredictionDirection.FLAT, None
        delta_pct = ((actual_val - baseline_val) / abs(baseline_val)) * 100.0
        if abs(delta_pct) <= self.flat_threshold_pct:
            return PredictionDirection.FLAT, delta_pct
        if delta_pct > 0.0:
            return PredictionDirection.UP, delta_pct
        return PredictionDirection.DOWN, delta_pct

    def evaluate_hypothesis(
        self,
        hypothesis: Hypothesis,
        reference_time: Optional[datetime] = None,
    ) -> Optional[VerificationRecord]:
        """Проверяет одну гипотезу против текущего состояния узла в TemporalEventGraph."""
        now = reference_time or datetime.now(timezone.utc)
        node = self.graph.get_node(hypothesis.target_canonical_id)
        if node is None:
            self.store.update_status(hypothesis.hypothesis_id, HypothesisStatus.EXPIRED)
            return None

        actual_val = self.actual_extractor(node, hypothesis.target_metric)
        baseline_val = hypothesis.baseline_value
        actual_dir, actual_delta_pct = self._infer_actual_direction(baseline_val, actual_val)

        if hypothesis.direction == PredictionDirection.VOLATILE:
            direction_correct = actual_dir in (PredictionDirection.UP, PredictionDirection.DOWN)
        else:
            direction_correct = hypothesis.direction == actual_dir

        outcome_binary = 1.0 if direction_correct else 0.0
        brier = (hypothesis.probability - outcome_binary) ** 2

        abs_err: Optional[float] = None
        if hypothesis.predicted_value is not None and actual_val is not None:
            abs_err = abs(hypothesis.predicted_value - actual_val)
        elif hypothesis.predicted_delta_pct is not None and actual_delta_pct is not None:
            abs_err = abs(hypothesis.predicted_delta_pct - actual_delta_pct)

        record = VerificationRecord(
            hypothesis_id=hypothesis.hypothesis_id,
            target_canonical_id=hypothesis.target_canonical_id,
            target_metric=hypothesis.target_metric,
            predicted_direction=hypothesis.direction,
            actual_direction=actual_dir,
            direction_correct=direction_correct,
            predicted_probability=hypothesis.probability,
            outcome_binary=outcome_binary,
            brier_score=round(brier, 6),
            baseline_value=baseline_val,
            actual_value=actual_val,
            actual_delta_pct=round(actual_delta_pct, 4) if actual_delta_pct is not None else None,
            absolute_error=round(abs_err, 6) if abs_err is not None else None,
            verified_at=now,
            notes=f"Node last_seen={node.last_seen.isoformat()}, obs_count={node.observation_count}",
        )

        self.store.update_status(hypothesis.hypothesis_id, HypothesisStatus.VERIFIED)
        self._save_record(record)
        return record

    def evaluate_due(self, reference_time: Optional[datetime] = None) -> EvaluationSummary:
        """Проверяет все созревшие PENDING-гипотезы и возвращает сводку метрик."""
        due = self.store.get_due_hypotheses(reference_time=reference_time)
        records: List[VerificationRecord] = []
        for hyp in due:
            rec = self.evaluate_hypothesis(hyp, reference_time=reference_time)
            if rec is not None:
                records.append(rec)

        return self.summarize(records)

    @staticmethod
    def summarize(records: List[VerificationRecord]) -> EvaluationSummary:
        if not records:
            return EvaluationSummary(total_evaluated=0)
        dir_acc = sum(1 for r in records if r.direction_correct) / len(records)
        mean_brier = sum(r.brier_score for r in records) / len(records)
        errs = [r.absolute_error for r in records if r.absolute_error is not None]
        mean_err = (sum(errs) / len(errs)) if errs else None
        return EvaluationSummary(
            total_evaluated=len(records),
            direction_accuracy=round(dir_acc, 4),
            mean_brier_score=round(mean_brier, 6),
            mean_absolute_error=round(mean_err, 6) if mean_err is not None else None,
            records=records,
        )

    def _save_record(self, rec: VerificationRecord) -> None:
        with self._conn:
            self._conn.execute("""
                INSERT OR REPLACE INTO verification_records (
                    hypothesis_id, target_canonical_id, target_metric,
                    predicted_direction, actual_direction, direction_correct,
                    predicted_probability, outcome_binary, brier_score,
                    baseline_value, actual_value, actual_delta_pct,
                    absolute_error, verified_at, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                rec.hypothesis_id,
                rec.target_canonical_id,
                rec.target_metric,
                rec.predicted_direction.value,
                rec.actual_direction.value,
                1 if rec.direction_correct else 0,
                rec.predicted_probability,
                rec.outcome_binary,
                rec.brier_score,
                rec.baseline_value,
                rec.actual_value,
                rec.actual_delta_pct,
                rec.absolute_error,
                rec.verified_at.isoformat(),
                rec.notes,
            ))

    def list_records(self) -> List[VerificationRecord]:
        cur = self._conn.execute("SELECT * FROM verification_records ORDER BY verified_at DESC")
        out: List[VerificationRecord] = []
        for row in cur.fetchall():
            out.append(
                VerificationRecord(
                    hypothesis_id=row["hypothesis_id"],
                    target_canonical_id=row["target_canonical_id"],
                    target_metric=row["target_metric"],
                    predicted_direction=PredictionDirection(row["predicted_direction"]),
                    actual_direction=PredictionDirection(row["actual_direction"]),
                    direction_correct=bool(row["direction_correct"]),
                    predicted_probability=float(row["predicted_probability"]),
                    outcome_binary=float(row["outcome_binary"]),
                    brier_score=float(row["brier_score"]),
                    baseline_value=row["baseline_value"],
                    actual_value=row["actual_value"],
                    actual_delta_pct=row["actual_delta_pct"],
                    absolute_error=row["absolute_error"],
                    verified_at=datetime.fromisoformat(row["verified_at"]),
                    notes=row["notes"],
                )
            )
        return out

    def close(self) -> None:
        self._conn.close()
