# File: src/pycognition/valuation/router.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Dual-process arbitrage router executing zero-token System 1 screening before System 2 audit.
# DE: Dual-Process-Arbitrage-Router mit tokenfreiem System-1-Screening vor System-2-Prüfung.

from __future__ import annotations

from typing import Awaitable, Callable

from pycognition.valuation.aggregator import CrossMarketValuationEngine
from pycognition.valuation.feedback import ValuationCalibrationStore
from pycognition.valuation.schemas import (
    ArbitragePolicy,
    CandidateListing,
    PriceObservation,
    RoutingOutcome,
    System1MarginEstimate,
    System2DealAudit,
    ValuationDecision,
    ValuationDistribution,
)

System2DealAuditorFn = Callable[
    [CandidateListing, ValuationDistribution, System1MarginEstimate],
    Awaitable[System2DealAudit],
]


class DualProcessArbitrageRouter:
    """Routes candidate listings through deterministic System 1 screening and selective System 2 audit."""

    def __init__(
        self,
        *,
        valuation_engine: CrossMarketValuationEngine | None = None,
        calibration_store: ValuationCalibrationStore | None = None,
        policy: ArbitragePolicy | None = None,
        system2_auditor: System2DealAuditorFn | None = None,
    ) -> None:
        self._engine = valuation_engine or CrossMarketValuationEngine()
        self._calibration = calibration_store or ValuationCalibrationStore(":memory:")
        self._policy = policy or ArbitragePolicy()
        self._system2_auditor = system2_auditor

    def compute_system1_estimate(
        self,
        candidate: CandidateListing,
        distribution: ValuationDistribution,
    ) -> System1MarginEstimate:
        """Calculate deterministic net profit and margin at zero LLM tokens."""
        cal_mult = self._calibration.get_calibration_multiplier(distribution.canonical_id)
        condition_resale = distribution.weighted_median_eur * candidate.effective_value_multiplier
        calibrated_resale = condition_resale * cal_mult

        inbound = 0.0 if candidate.pickup_only else self._policy.inbound_shipping_eur
        total_acquisition = candidate.asking_price_eur + inbound

        # Risk discount decreases slightly when market liquidity velocity is high
        velocity_relief = 0.02 * distribution.liquidity_velocity_score
        effective_risk_ratio = max(0.0, self._policy.base_risk_discount_ratio - velocity_relief)

        selling_costs = (
            calibrated_resale * (self._policy.resale_fee_ratio + effective_risk_ratio)
            + self._policy.outbound_shipping_eur
            + self._policy.packaging_and_handling_eur
        )

        net_profit = calibrated_resale - total_acquisition - selling_costs
        net_margin_ratio = net_profit / max(total_acquisition, 1.0)

        passed = (
            distribution.trimmed_count >= self._policy.min_benchmark_samples
            and distribution.confidence >= self._policy.min_valuation_confidence
            and net_profit >= self._policy.min_net_profit_eur
            and net_margin_ratio >= self._policy.min_net_margin_ratio
        )

        return System1MarginEstimate(
            benchmark_median_eur=distribution.weighted_median_eur,
            condition_adjusted_resale_eur=round(condition_resale, 2),
            calibrated_resale_eur=round(calibrated_resale, 2),
            calibration_multiplier=cal_mult,
            total_acquisition_cost_eur=round(total_acquisition, 2),
            estimated_selling_costs_eur=round(selling_costs, 2),
            expected_net_profit_eur=round(net_profit, 2),
            expected_net_margin_ratio=round(net_margin_ratio, 4),
            passed_system1_gate=passed,
        )

    async def evaluate_candidate(
        self,
        candidate: CandidateListing,
        observations: list[PriceObservation],
        *,
        liquidity_velocity_score: float = 0.5,
        enable_system2: bool = True,
    ) -> ValuationDecision:
        """Screen candidate in System 1 and escalate to System 2 only if expected margin clears thresholds."""
        if not candidate.is_viable_item or not candidate.canonical_id:
            return ValuationDecision(
                listing_id=candidate.listing_id,
                canonical_id=candidate.canonical_id,
                outcome=RoutingOutcome.SYSTEM_1_REJECTED_NON_VIABLE,
                system2_invoked=False,
                explanation="Rejected in System 1: listing is non-viable or unresolved.",
            )

        norm_id = candidate.canonical_id.strip().upper()
        distribution = self._engine.evaluate(
            norm_id,
            observations,
            liquidity_velocity_score=liquidity_velocity_score,
        )
        if distribution is None:
            return ValuationDecision(
                listing_id=candidate.listing_id,
                canonical_id=norm_id,
                outcome=RoutingOutcome.SYSTEM_1_REJECTED_NO_BENCHMARK,
                system2_invoked=False,
                explanation=f"Rejected in System 1: no reference price observations for '{norm_id}'.",
            )

        s1_estimate = self.compute_system1_estimate(candidate, distribution)
        if not s1_estimate.passed_system1_gate:
            return ValuationDecision(
                listing_id=candidate.listing_id,
                canonical_id=norm_id,
                outcome=RoutingOutcome.SYSTEM_1_REJECTED_LOW_MARGIN,
                system2_invoked=False,
                distribution=distribution,
                system1_estimate=s1_estimate,
                explanation=(
                    f"Rejected in System 1 (0 tokens): expected net profit "
                    f"{s1_estimate.expected_net_profit_eur:.2f} EUR "
                    f"({s1_estimate.expected_net_margin_ratio * 100:.1f}%)."
                ),
            )

        if not enable_system2 or self._system2_auditor is None:
            return ValuationDecision(
                listing_id=candidate.listing_id,
                canonical_id=norm_id,
                outcome=RoutingOutcome.SYSTEM_1_CANDIDATE_ONLY,
                system2_invoked=False,
                distribution=distribution,
                system1_estimate=s1_estimate,
                explanation="Passed System 1 gate; System 2 auditor not invoked.",
            )

        audit = await self._system2_auditor(candidate, distribution, s1_estimate)
        outcome = RoutingOutcome.SYSTEM_2_APPROVED if audit.approved else RoutingOutcome.SYSTEM_2_REJECTED
        return ValuationDecision(
            listing_id=candidate.listing_id,
            canonical_id=norm_id,
            outcome=outcome,
            system2_invoked=True,
            distribution=distribution,
            system1_estimate=s1_estimate,
            system2_audit=audit,
            explanation=audit.reasoning or f"System 2 audit completed ({outcome.value}).",
        )
