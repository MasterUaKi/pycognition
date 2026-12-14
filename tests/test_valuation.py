# File: tests/test_valuation.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Unit tests for CrossMarketValuationEngine, ValuationCalibrationStore, and DualProcessArbitrageRouter.
# DE: Komponententests für CrossMarketValuationEngine, ValuationCalibrationStore und DualProcessArbitrageRouter.

from __future__ import annotations

from pathlib import Path

import pytest

from pycognition.valuation import (
    ArbitragePolicy,
    CandidateListing,
    ClosedDealFeedback,
    CrossMarketValuationEngine,
    DualProcessArbitrageRouter,
    MarketSourceType,
    PriceObservation,
    RoutingOutcome,
    System1MarginEstimate,
    System2DealAudit,
    ValuationCalibrationStore,
    ValuationDistribution,
)


def _sample_observations() -> list[PriceObservation]:
    return [
        PriceObservation(
            canonical_id="GPU_NVIDIA_RTX_4070_12GB",
            source_id="ebay_sold",
            source_type=MarketSourceType.COMPLETED_SALES,
            price_eur=430.0,
            trust_weight=0.95,
            age_hours=12.0,
        ),
        PriceObservation(
            canonical_id="GPU_NVIDIA_RTX_4070_12GB",
            source_id="ebay_sold",
            source_type=MarketSourceType.COMPLETED_SALES,
            price_eur=440.0,
            trust_weight=0.95,
            age_hours=24.0,
        ),
        PriceObservation(
            canonical_id="GPU_NVIDIA_RTX_4070_12GB",
            source_id="hwluxx_wert",
            source_type=MarketSourceType.EXPERT_FORUM,
            price_eur=425.0,
            trust_weight=0.90,
            age_hours=36.0,
        ),
        PriceObservation(
            canonical_id="GPU_NVIDIA_RTX_4070_12GB",
            source_id="geizhals",
            source_type=MarketSourceType.PRICE_AGGREGATOR,
            price_eur=520.0,
            trust_weight=0.80,
            age_hours=6.0,
        ),
        # Extreme outlier that should be trimmed by IQR fence
        PriceObservation(
            canonical_id="GPU_NVIDIA_RTX_4070_12GB",
            source_id="classifieds_noise",
            source_type=MarketSourceType.CLASSIFIEDS_ACTIVE,
            price_eur=999.0,
            trust_weight=0.60,
            age_hours=2.0,
        ),
    ]


def test_cross_market_engine_trims_outliers_and_computes_weighted_median() -> None:
    engine = CrossMarketValuationEngine()
    dist = engine.evaluate(
        "GPU_NVIDIA_RTX_4070_12GB",
        _sample_observations(),
        liquidity_velocity_score=0.85,
    )
    assert dist is not None
    assert dist.sample_count == 5
    # Both the 999 EUR classifieds noise and 520 EUR new retail price exceed the used-market IQR upper fence (~487.7 EUR)
    assert dist.trimmed_count == 3
    assert 425.0 <= dist.weighted_median_eur <= 440.0
    assert dist.max_eur == 440.0
    assert dist.confidence >= 0.70


def test_calibration_store_adjusts_multiplier_after_closed_deals(tmp_path: Path) -> None:
    store = ValuationCalibrationStore(
        db_path=tmp_path / "calibration.sqlite",
        min_samples_for_adjustment=3,
        smoothing_prior_weight=1.0,
    )
    try:
        # Before minimum sample count -> neutral 1.0
        assert store.get_calibration_multiplier("GPU_NVIDIA_RTX_4070_12GB") == 1.0

        # Realized resale prices are consistently 90% of predicted resale
        for idx in range(3):
            store.record_outcome(
                ClosedDealFeedback(
                    listing_id=f"deal_{idx}",
                    canonical_id="GPU_NVIDIA_RTX_4070_12GB",
                    predicted_resale_eur=400.0,
                    realized_value_eur=360.0,
                    deal_completed=True,
                )
            )

        mult = store.get_calibration_multiplier("GPU_NVIDIA_RTX_4070_12GB")
        assert 0.91 <= mult <= 0.94
    finally:
        store.close()


@pytest.mark.asyncio
async def test_dual_process_router_filters_low_margin_at_zero_tokens_and_audits_top_deal() -> None:
    s2_calls = 0

    async def mock_system2_auditor(
        candidate: CandidateListing,
        dist: ValuationDistribution,
        s1: System1MarginEstimate,
    ) -> System2DealAudit:
        nonlocal s2_calls
        s2_calls += 1
        return System2DealAudit(
            approved=True,
            fair_value_eur=dist.weighted_median_eur,
            recommended_offer_eur=295.0,
            hidden_defect_risk=0.08,
            seller_trust_score=0.92,
            negotiation_message="Hallo, wäre eine Abholung heute für 295 EUR möglich?",
            reasoning="Clean thermal history and high seller rating; strong margin.",
        )

    router = DualProcessArbitrageRouter(
        policy=ArbitragePolicy(
            min_net_profit_eur=40.0,
            min_net_margin_ratio=0.15,
            resale_fee_ratio=0.0,
        ),
        system2_auditor=mock_system2_auditor,
    )
    observations = _sample_observations()

    # 1. Overpriced listing -> rejected in System 1 with 0 System 2 calls
    expensive_candidate = CandidateListing(
        listing_id="ka_1001",
        canonical_id="GPU_NVIDIA_RTX_4070_12GB",
        title="RTX 4070 12GB",
        asking_price_eur=410.0,
    )
    d1 = await router.evaluate_candidate(expensive_candidate, observations)
    assert d1.outcome == RoutingOutcome.SYSTEM_1_REJECTED_LOW_MARGIN
    assert d1.system2_invoked is False
    assert s2_calls == 0

    # 2. Undervalued listing -> passes System 1 and triggers System 2 deep audit
    bargain_candidate = CandidateListing(
        listing_id="ka_1002",
        canonical_id="GPU_NVIDIA_RTX_4070_12GB",
        title="ASUS Dual RTX 4070 12GB wie neu",
        asking_price_eur=310.0,
        is_negotiable_vb=True,
        pickup_only=True,
    )
    d2 = await router.evaluate_candidate(bargain_candidate, observations, liquidity_velocity_score=0.8)
    assert d2.outcome == RoutingOutcome.SYSTEM_2_APPROVED
    assert d2.system2_invoked is True
    assert s2_calls == 1
    assert d2.system1_estimate is not None
    assert d2.system1_estimate.expected_net_profit_eur > 80.0
    assert d2.system2_audit is not None
    assert d2.system2_audit.recommended_offer_eur == 295.0
