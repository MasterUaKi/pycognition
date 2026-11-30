# File: src/pycognition/verification/calibrator.py
# Version: 1.4.8 | Release Date: 2026-11-30
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Empirical probability calibration for hypotheses based on verification records and Brier scores.
# DE: Empirische Wahrscheinlichkeitskalibrierung für Hypothesen auf Basis von Verifikation und Brier-Score.

from __future__ import annotations

from typing import Iterable, List, Optional
from pydantic import BaseModel, Field

from pycognition.prediction.hypothesis import Hypothesis
from pycognition.verification.evaluator import EvaluationSummary, VerificationRecord


class CalibrationReport(BaseModel):
    """
    EN: Diagnostic summary of empirical probability calibration computed from verification history.
    DE: Diagnosebericht zur empirischen Kalibrierung aus historischen Verifikationsdaten.
    """
    sample_count: int = 0
    mean_predicted_prob: float = 0.5
    empirical_hit_rate: float = 0.5
    mean_brier_score: float = 0.25
    bias_offset: float = 0.0
    shrinkage_factor: float = 1.0
    notes: str = ""


class ProbabilityCalibrator:
    """
    EN: Adjusts hypothesis probability estimates using historical verification accuracy and Brier error,
        shrinking overconfident predictions toward 0.5 when calibration error is high.
    DE: Kalibriert Hypothesenwahrscheinlichkeiten anhand historischer Trefferquote und Brier-Score
        und dämpft überzogene Werte bei hoher Kalibrierungsabweichung in Richtung 0.5.
    """

    def __init__(
        self,
        min_samples: int = 3,
        learning_rate: float = 0.35,
        min_prob: float = 0.05,
        max_prob: float = 0.95,
    ) -> None:
        self.min_samples = max(1, min_samples)
        self.learning_rate = max(0.0, min(1.0, learning_rate))
        self.min_prob = min_prob
        self.max_prob = max_prob
        self._records: List[VerificationRecord] = []

    @property
    def records(self) -> List[VerificationRecord]:
        return list(self._records)

    def ingest_records(self, records: Iterable[VerificationRecord]) -> int:
        """
        EN: Appends verification records to the calibration history and returns added count.
        DE: Fügt Verifikationsdatensätze zur Kalibrierungshistorie hinzu und gibt die Anzahl zurück.
        """
        added = 0
        for rec in records:
            self._records.append(rec)
            added += 1
        return added

    def ingest_summary(self, summary: EvaluationSummary) -> int:
        """
        EN: Appends all records from an EvaluationSummary into the calibration history.
        DE: Übernimmt alle Datensätze aus einer EvaluationSummary in die Kalibrierungshistorie.
        """
        return self.ingest_records(summary.records)

    def compute_report(self) -> CalibrationReport:
        """
        EN: Computes bias offset and shrinkage factor from accumulated verification records.
        DE: Berechnet Bias-Korrektur und Dämpfungsfaktor aus den vorliegenden Verifikationsdaten.
        """
        n = len(self._records)
        if n < self.min_samples:
            return CalibrationReport(
                sample_count=n,
                mean_predicted_prob=0.5,
                empirical_hit_rate=0.5,
                mean_brier_score=0.25,
                bias_offset=0.0,
                shrinkage_factor=1.0,
                notes=(
                    f"EN: Insufficient verification samples ({n}/{self.min_samples}); neutral calibration. "
                    f"DE: Zu wenige Verifikationsdaten ({n}/{self.min_samples}); neutrale Kalibrierung."
                ),
            )

        mean_pred = sum(r.predicted_probability for r in self._records) / n
        hits = [1.0 if r.direction_correct else 0.0 for r in self._records]
        hit_rate = sum(hits) / n

        brier_vals = [
            r.brier_score if r.brier_score is not None else (r.predicted_probability - h) ** 2
            for r, h in zip(self._records, hits)
        ]
        mean_brier = sum(brier_vals) / n

        # Positive bias means predicted probabilities are systematically higher than empirical hit rate.
        # Positiver Bias bedeutet, dass prognostizierte Wahrscheinlichkeiten über der Trefferquote liegen.
        raw_bias = mean_pred - hit_rate
        bias_offset = max(-0.25, min(0.25, raw_bias * self.learning_rate))

        # Shrink confidence toward 0.5 when Brier score degrades above 0.25.
        # Dämpfung Richtung 0.5, wenn der Brier-Score über 0.25 ansteigt.
        excess_error = max(0.0, mean_brier - 0.25)
        shrinkage = max(0.35, min(1.0, 1.0 - excess_error * 1.5))

        return CalibrationReport(
            sample_count=n,
            mean_predicted_prob=round(mean_pred, 4),
            empirical_hit_rate=round(hit_rate, 4),
            mean_brier_score=round(mean_brier, 4),
            bias_offset=round(bias_offset, 4),
            shrinkage_factor=round(shrinkage, 4),
            notes=(
                f"EN: Calibrated over n={n} records (hit_rate={hit_rate:.2%}, brier={mean_brier:.4f}). "
                f"DE: Kalibriert über n={n} Datensätze (Trefferquote={hit_rate:.2%}, Brier={mean_brier:.4f})."
            ),
        )

    def calibrate_probability(self, raw_probability: float, report: Optional[CalibrationReport] = None) -> float:
        """
        EN: Applies shrinkage toward 0.5 and bias offset correction to a probability in [0.0, 1.0].
        DE: Wendet Dämpfung Richtung 0.5 und Bias-Korrektur auf eine Wahrscheinlichkeit an.
        """
        rep = report or self.compute_report()
        shrunk = 0.5 + (raw_probability - 0.5) * rep.shrinkage_factor
        adjusted = shrunk - rep.bias_offset
        return round(max(self.min_prob, min(self.max_prob, adjusted)), 4)

    def calibrate_hypothesis(self, hypothesis: Hypothesis, report: Optional[CalibrationReport] = None) -> Hypothesis:
        """
        EN: Returns a copy of Hypothesis with calibrated probability and calibration metadata.
        DE: Gibt eine Kopie der Hypothese mit kalibrierter Wahrscheinlichkeit und Metadaten zurück.
        """
        rep = report or self.compute_report()
        calibrated_prob = self.calibrate_probability(hypothesis.probability, report=rep)
        updated_meta = dict(hypothesis.metadata)
        updated_meta["raw_probability"] = hypothesis.probability
        updated_meta["calibrated_probability"] = calibrated_prob
        updated_meta["calibration_brier"] = rep.mean_brier_score
        updated_meta["calibration_samples"] = rep.sample_count

        return hypothesis.model_copy(
            update={
                "probability": calibrated_prob,
                "metadata": updated_meta,
            }
        )
