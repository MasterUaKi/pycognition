# File: src/pycognition/verification/root_cause.py
# Version: 1.4.0 | Release Date: 2026-11-30
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field

from pycognition.prediction.hypothesis import Hypothesis
from pycognition.temporal.graph import EntityNode
from pycognition.verification.evaluator import VerificationRecord


class FailureCause(str, Enum):
    """Классификация причин неверного прогноза или деградации замкнутого цикла."""
    NONE = "NONE"                              # Гипотеза подтвердилась в пределах допусков
    MISSING_OBSERVATION = "MISSING_OBSERVATION"  # Отсутствуют свежие наблюдения или целевая метрика
    STALE_DATA = "STALE_DATA"                  # Данные в графе устарели относительно target_time
    OVERCONFIDENT_ERROR = "OVERCONFIDENT_ERROR"  # Высокая вероятность при ошибочном направлении (высокий Brier)
    DIRECTION_MISMATCH = "DIRECTION_MISMATCH"  # Ошибочное направление при умеренной уверенности
    HIGH_MAGNITUDE_ERROR = "HIGH_MAGNITUDE_ERROR"  # Верное направление, но сильное отклонение по величине


class HealingActionType(str, Enum):
    """Целевое действие самовосстановления в когнитивном контуре."""
    NO_ACTION = "NO_ACTION"
    TRIGGER_SKILL_SYNTHESIS = "TRIGGER_SKILL_SYNTHESIS"
    CALIBRATE_CONFIDENCE = "CALIBRATE_CONFIDENCE"
    REFINE_SYMBOLIC_RULES = "REFINE_SYMBOLIC_RULES"


class HealingDirective(BaseModel):
    """Структурированный сигнал самовосстановления после анализа расхождения."""
    hypothesis_id: str
    target_canonical_id: str
    cause: FailureCause
    action: HealingActionType
    severity: float = Field(default=0.0, ge=0.0, le=1.0)
    brier_score: float = Field(default=0.0, ge=0.0, le=1.0)
    recommended_source_id: Optional[str] = None
    rationale: str = ""


class RootCauseAnalyzer:
    """
    Анализирует VerificationRecord, Hypothesis и связанный EntityNode для диагностики
    причин ошибки прогноза и выработки директив самовосстановления.
    """

    def __init__(
        self,
        max_staleness_seconds: int = 7200,
        high_brier_threshold: float = 0.45,
        max_acceptable_abs_error: Optional[float] = None,
    ) -> None:
        self.max_staleness_seconds = max_staleness_seconds
        self.high_brier_threshold = high_brier_threshold
        self.max_acceptable_abs_error = max_acceptable_abs_error

    def diagnose(
        self,
        hypothesis: Hypothesis,
        record: VerificationRecord,
        node: Optional[EntityNode] = None,
        reference_time: Optional[datetime] = None,
    ) -> HealingDirective:
        """Определяет причину расхождения и формирует директиву самовосстановления."""
        now = reference_time or datetime.now(timezone.utc)
        primary_source = node.sources[0] if (node and node.sources) else None

        # 1. Отсутствие фактического значения метрики -> возможна деградация парсера/сборщика
        if record.actual_value is None:
            return HealingDirective(
                hypothesis_id=hypothesis.hypothesis_id,
                target_canonical_id=hypothesis.target_canonical_id,
                cause=FailureCause.MISSING_OBSERVATION,
                action=HealingActionType.TRIGGER_SKILL_SYNTHESIS,
                severity=0.85,
                brier_score=record.brier_score,
                recommended_source_id=primary_source,
                rationale=(
                    f"Metric '{hypothesis.target_metric}' is missing on entity "
                    f"'{hypothesis.target_canonical_id}'. Inspect collector/parser skill."
                ),
            )

        # 2. Устаревшие данные относительно момента проверки
        if node is not None:
            staleness = (now - node.last_seen).total_seconds()
            if staleness > self.max_staleness_seconds:
                return HealingDirective(
                    hypothesis_id=hypothesis.hypothesis_id,
                    target_canonical_id=hypothesis.target_canonical_id,
                    cause=FailureCause.STALE_DATA,
                    action=HealingActionType.TRIGGER_SKILL_SYNTHESIS,
                    severity=0.75,
                    brier_score=record.brier_score,
                    recommended_source_id=primary_source,
                    rationale=(
                        f"Entity observation is stale by {staleness:.0f}s "
                        f"(threshold={self.max_staleness_seconds}s)."
                    ),
                )

        # 3. Ошибка направления с высокой исходной вероятностью -> калибровка уверенности / правил
        if not record.direction_correct and record.brier_score >= self.high_brier_threshold:
            return HealingDirective(
                hypothesis_id=hypothesis.hypothesis_id,
                target_canonical_id=hypothesis.target_canonical_id,
                cause=FailureCause.OVERCONFIDENT_ERROR,
                action=HealingActionType.CALIBRATE_CONFIDENCE,
                severity=min(1.0, round(record.brier_score, 4)),
                brier_score=record.brier_score,
                recommended_source_id=primary_source,
                rationale=(
                    f"Overconfident directional error: prob={record.predicted_probability:.2f}, "
                    f"brier={record.brier_score:.4f}, pred={record.predicted_direction.value}, "
                    f"actual={record.actual_direction.value}."
                ),
            )

        # 4. Ошибка направления при умеренной уверенности
        if not record.direction_correct:
            return HealingDirective(
                hypothesis_id=hypothesis.hypothesis_id,
                target_canonical_id=hypothesis.target_canonical_id,
                cause=FailureCause.DIRECTION_MISMATCH,
                action=HealingActionType.REFINE_SYMBOLIC_RULES,
                severity=0.60,
                brier_score=record.brier_score,
                recommended_source_id=primary_source,
                rationale=(
                    f"Predicted {record.predicted_direction.value}, observed "
                    f"{record.actual_direction.value} (brier={record.brier_score:.4f})."
                ),
            )

        # 5. Направление угадано, но величина отклонения велика
        if (
            self.max_acceptable_abs_error is not None
            and record.absolute_error is not None
            and record.absolute_error > self.max_acceptable_abs_error
        ):
            sev = min(1.0, round(record.absolute_error / max(self.max_acceptable_abs_error, 1e-9), 4))
            return HealingDirective(
                hypothesis_id=hypothesis.hypothesis_id,
                target_canonical_id=hypothesis.target_canonical_id,
                cause=FailureCause.HIGH_MAGNITUDE_ERROR,
                action=HealingActionType.REFINE_SYMBOLIC_RULES,
                severity=sev,
                brier_score=record.brier_score,
                recommended_source_id=primary_source,
                rationale=(
                    f"Direction matched, but magnitude error {record.absolute_error} "
                    f"exceeds threshold {self.max_acceptable_abs_error}."
                ),
            )

        # 6. Успешное подтверждение гипотезы
        return HealingDirective(
            hypothesis_id=hypothesis.hypothesis_id,
            target_canonical_id=hypothesis.target_canonical_id,
            cause=FailureCause.NONE,
            action=HealingActionType.NO_ACTION,
            severity=0.0,
            brier_score=record.brier_score,
            recommended_source_id=primary_source,
            rationale="Hypothesis verified within tolerance.",
        )
