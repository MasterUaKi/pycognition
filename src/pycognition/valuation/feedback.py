# File: src/pycognition/valuation/feedback.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: SQLite WAL closed-loop calibration store adjusting System 1 valuation bias from realized deals.
# DE: SQLite-WAL-Kalibrierungsspeicher zur Anpassung der System-1-Bewertung an reale Abschlüsse.

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from pycognition.valuation.schemas import ClosedDealFeedback


class ValuationCalibrationStore:
    """Stores realized closing/resale prices and computes dampened calibration multipliers."""

    def __init__(
        self,
        db_path: str | Path = ":memory:",
        min_samples_for_adjustment: int = 3,
        smoothing_prior_weight: float = 2.0,
    ) -> None:
        self._db_path = Path(db_path) if str(db_path) != ":memory:" else db_path
        if isinstance(self._db_path, Path):
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._min_samples = max(1, min_samples_for_adjustment)
        self._prior_weight = max(0.0, smoothing_prior_weight)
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
                CREATE TABLE IF NOT EXISTS valuation_feedback (
                    listing_id TEXT PRIMARY KEY,
                    canonical_id TEXT NOT NULL,
                    predicted_resale_eur REAL NOT NULL,
                    realized_value_eur REAL NOT NULL,
                    deal_completed INTEGER NOT NULL,
                    recorded_at_epoch REAL NOT NULL
                );
                """
            )
            self._conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_valuation_feedback_canonical
                ON valuation_feedback (canonical_id);
                """
            )

    def record_outcome(self, feedback: ClosedDealFeedback) -> None:
        """Persist or update a realized deal outcome for closed-loop calibration."""
        norm_id = feedback.canonical_id.strip().upper()
        epoch = feedback.recorded_at.timestamp() if feedback.recorded_at else time.time()
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO valuation_feedback (
                    listing_id, canonical_id, predicted_resale_eur,
                    realized_value_eur, deal_completed, recorded_at_epoch
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(listing_id) DO UPDATE SET
                    canonical_id = excluded.canonical_id,
                    predicted_resale_eur = excluded.predicted_resale_eur,
                    realized_value_eur = excluded.realized_value_eur,
                    deal_completed = excluded.deal_completed,
                    recorded_at_epoch = excluded.recorded_at_epoch
                """,
                (
                    feedback.listing_id,
                    norm_id,
                    float(feedback.predicted_resale_eur),
                    float(feedback.realized_value_eur),
                    1 if feedback.deal_completed else 0,
                    epoch,
                ),
            )

    def get_calibration_multiplier(self, canonical_id: str) -> float:
        """Return empirical realized/predicted ratio shrunk toward 1.0 by smoothing_prior_weight."""
        norm_id = canonical_id.strip().upper()
        cursor = self._conn.execute(
            """
            SELECT predicted_resale_eur, realized_value_eur
            FROM valuation_feedback
            WHERE canonical_id = ?
            ORDER BY recorded_at_epoch DESC
            LIMIT 50
            """,
            (norm_id,),
        )
        rows = cursor.fetchall()
        if len(rows) < self._min_samples:
            return 1.0

        ratios: list[float] = []
        for row in rows:
            pred = float(row["predicted_resale_eur"])
            real = float(row["realized_value_eur"])
            if pred > 0.0:
                ratios.append(real / pred)

        if len(ratios) < self._min_samples:
            return 1.0

        n = float(len(ratios))
        empirical_mean = sum(ratios) / n
        shrunk = (n * empirical_mean + self._prior_weight * 1.0) / (n + self._prior_weight)
        return round(max(0.60, min(1.35, shrunk)), 4)

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self._conn.close()
