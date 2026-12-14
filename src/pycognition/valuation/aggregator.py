# File: src/pycognition/valuation/aggregator.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Cross-market valuation engine with source weighting, IQR outlier trimming, and velocity scoring.
# DE: Marktübergreifende Bewertungs-Engine mit Quellengewichtung, IQR-Ausreißerbereinigung und Liquidität.

from __future__ import annotations

import math

from pycognition.valuation.schemas import (
    MarketSourceType,
    PriceObservation,
    ValuationDistribution,
)


class CrossMarketValuationEngine:
    """Aggregates heterogeneous market price signals into a robust fair-value distribution."""

    DEFAULT_SOURCE_TYPE_WEIGHTS: dict[MarketSourceType, float] = {
        MarketSourceType.COMPLETED_SALES: 1.00,
        MarketSourceType.EXPERT_FORUM: 0.90,
        MarketSourceType.PRICE_AGGREGATOR: 0.72,
        MarketSourceType.CLASSIFIEDS_ACTIVE: 0.65,
    }

    def __init__(
        self,
        source_type_weights: dict[MarketSourceType, float] | None = None,
        half_life_hours: float = 336.0,
        iqr_fence_multiplier: float = 1.5,
    ) -> None:
        self._type_weights = dict(self.DEFAULT_SOURCE_TYPE_WEIGHTS)
        if source_type_weights:
            self._type_weights.update(source_type_weights)
        self._half_life_hours = max(1.0, half_life_hours)
        self._iqr_multiplier = max(0.5, iqr_fence_multiplier)

    def _compute_weight(self, obs: PriceObservation) -> float:
        type_weight = self._type_weights.get(obs.source_type, 0.5)
        decay = math.exp(-math.log(2.0) * (obs.age_hours / self._half_life_hours))
        return max(1e-4, type_weight * obs.trust_weight * decay)

    @staticmethod
    def _weighted_quantile(values_and_weights: list[tuple[float, float]], q: float) -> float:
        ordered = sorted(values_and_weights, key=lambda item: item[0])
        if len(ordered) == 1:
            return ordered[0][0]

        total_weight = sum(w for _, w in ordered)
        target = q * total_weight
        cumulative = 0.0
        for idx, (val, weight) in enumerate(ordered):
            prev_cum = cumulative
            cumulative += weight
            if cumulative >= target:
                if idx == 0 or weight <= 0.0:
                    return val
                prev_val = ordered[idx - 1][0]
                fraction = (target - prev_cum) / weight
                return prev_val + fraction * (val - prev_val)
        return ordered[-1][0]

    def evaluate(
        self,
        canonical_id: str,
        observations: list[PriceObservation],
        *,
        liquidity_velocity_score: float = 0.5,
    ) -> ValuationDistribution | None:
        """Compute trimmed weighted median, quartiles, and confidence for canonical_id."""
        norm_id = canonical_id.strip().upper()
        matching = [o for o in observations if o.canonical_id == norm_id]
        if not matching:
            return None

        source_breakdown: dict[str, int] = {}
        for obs in matching:
            key = obs.source_type.value
            source_breakdown[key] = source_breakdown.get(key, 0) + 1

        weighted_pairs = [(obs.price_eur, self._compute_weight(obs)) for obs in matching]

        # Trim extreme outliers via IQR fence when at least 4 samples exist
        trimmed_pairs = weighted_pairs
        if len(weighted_pairs) >= 4:
            raw_q25 = self._weighted_quantile(weighted_pairs, 0.25)
            raw_q75 = self._weighted_quantile(weighted_pairs, 0.75)
            iqr = max(0.0, raw_q75 - raw_q25)
            if iqr > 0.0:
                low_fence = raw_q25 - self._iqr_multiplier * iqr
                high_fence = raw_q75 + self._iqr_multiplier * iqr
                filtered = [(v, w) for v, w in weighted_pairs if low_fence <= v <= high_fence]
                if len(filtered) >= 2:
                    trimmed_pairs = filtered

        q25 = self._weighted_quantile(trimmed_pairs, 0.25)
        median = self._weighted_quantile(trimmed_pairs, 0.50)
        q75 = self._weighted_quantile(trimmed_pairs, 0.75)
        prices = [v for v, _ in trimmed_pairs]

        # Confidence combines sample volume, source diversity, and dispersion tightness
        sample_factor = min(1.0, len(trimmed_pairs) / 6.0)
        diversity_factor = min(1.0, len(source_breakdown) / 2.0)
        relative_spread = (q75 - q25) / max(median, 1.0)
        dispersion_factor = max(0.2, 1.0 - min(0.8, relative_spread))
        confidence = round(
            max(0.0, min(1.0, 0.45 * sample_factor + 0.25 * diversity_factor + 0.30 * dispersion_factor)),
            4,
        )

        clamped_velocity = max(0.0, min(1.0, liquidity_velocity_score))
        return ValuationDistribution(
            canonical_id=norm_id,
            sample_count=len(matching),
            trimmed_count=len(trimmed_pairs),
            weighted_median_eur=round(median, 2),
            q25_eur=round(q25, 2),
            q75_eur=round(q75, 2),
            min_eur=round(min(prices), 2),
            max_eur=round(max(prices), 2),
            liquidity_velocity_score=round(clamped_velocity, 4),
            confidence=confidence,
            source_breakdown=source_breakdown,
        )
