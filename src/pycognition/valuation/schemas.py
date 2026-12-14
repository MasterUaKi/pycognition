# File: src/pycognition/valuation/schemas.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Pydantic schemas for cross-market valuation, dual-process routing, and closed-loop calibration.
# DE: Pydantic-Schemas für marktübergreifende Bewertung, Dual-Process-Routing und Kalibrierung.

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class MarketSourceType(str, Enum):
    """Classification of reference pricing data sources by empirical reliability."""

    COMPLETED_SALES = "completed_sales"
    PRICE_AGGREGATOR = "price_aggregator"
    EXPERT_FORUM = "expert_forum"
    CLASSIFIEDS_ACTIVE = "classifieds_active"


class RoutingOutcome(str, Enum):
    """Decision state produced by DualProcessArbitrageRouter."""

    SYSTEM_1_REJECTED_NON_VIABLE = "system_1_rejected_non_viable"
    SYSTEM_1_REJECTED_NO_BENCHMARK = "system_1_rejected_no_benchmark"
    SYSTEM_1_REJECTED_LOW_MARGIN = "system_1_rejected_low_margin"
    SYSTEM_1_CANDIDATE_ONLY = "system_1_candidate_only"
    SYSTEM_2_APPROVED = "system_2_approved"
    SYSTEM_2_REJECTED = "system_2_rejected"


class PriceObservation(BaseModel):
    """Single reference price point for a canonical entity from an external source."""

    canonical_id: str = Field(..., min_length=1)
    source_id: str = Field(..., min_length=1)
    source_type: MarketSourceType
    price_eur: float = Field(..., gt=0.0)
    trust_weight: float = Field(default=0.85, gt=0.0, le=1.0)
    age_hours: float = Field(default=0.0, ge=0.0)
    observed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("canonical_id")
    @classmethod
    def _normalize_id(cls, value: str) -> str:
        return value.strip().upper()


class ValuationDistribution(BaseModel):
    """Aggregated cross-market fair value statistics for a canonical entity."""

    canonical_id: str
    sample_count: int = Field(..., ge=1)
    trimmed_count: int = Field(..., ge=1)
    weighted_median_eur: float = Field(..., gt=0.0)
    q25_eur: float = Field(..., gt=0.0)
    q75_eur: float = Field(..., gt=0.0)
    min_eur: float = Field(..., gt=0.0)
    max_eur: float = Field(..., gt=0.0)
    liquidity_velocity_score: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="0.0 = slow-moving market, 1.0 = rapid sell-through observed in TemporalEventGraph",
    )
    confidence: float = Field(..., ge=0.0, le=1.0)
    source_breakdown: dict[str, int] = Field(default_factory=dict)


class ArbitragePolicy(BaseModel):
    """Thresholds, transaction costs, and risk buffers governing System 1 -> System 2 routing."""

    min_net_profit_eur: float = Field(default=35.0, ge=0.0)
    min_net_margin_ratio: float = Field(default=0.15, ge=0.0, le=1.0)
    resale_fee_ratio: float = Field(default=0.0, ge=0.0, le=0.5)
    inbound_shipping_eur: float = Field(default=6.99, ge=0.0)
    outbound_shipping_eur: float = Field(default=6.99, ge=0.0)
    packaging_and_handling_eur: float = Field(default=2.50, ge=0.0)
    base_risk_discount_ratio: float = Field(default=0.05, ge=0.0, le=0.5)
    min_benchmark_samples: int = Field(default=2, ge=1)
    min_valuation_confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class CandidateListing(BaseModel):
    """Input listing candidate combining price, seller metadata, and disentangled SKU/facets."""

    listing_id: str = Field(..., min_length=1)
    canonical_id: str | None = Field(default=None)
    title: str = Field(..., min_length=1)
    description: str = Field(default="")
    asking_price_eur: float = Field(..., gt=0.0)
    is_negotiable_vb: bool = Field(default=False)
    pickup_only: bool = Field(default=False)
    is_viable_item: bool = Field(default=True)
    effective_value_multiplier: float = Field(default=1.0, ge=0.0, le=1.5)
    seller_rating_score: float | None = Field(default=None, ge=0.0, le=1.0)
    seller_account_age_days: int | None = Field(default=None, ge=0)
    url: str = Field(default="")


class System1MarginEstimate(BaseModel):
    """Zero-token deterministic profitability projection computed by System 1."""

    benchmark_median_eur: float = Field(..., gt=0.0)
    condition_adjusted_resale_eur: float = Field(..., ge=0.0)
    calibrated_resale_eur: float = Field(..., ge=0.0)
    calibration_multiplier: float = Field(default=1.0, gt=0.0)
    total_acquisition_cost_eur: float = Field(..., gt=0.0)
    estimated_selling_costs_eur: float = Field(..., ge=0.0)
    expected_net_profit_eur: float
    expected_net_margin_ratio: float
    passed_system1_gate: bool


class System2DealAudit(BaseModel):
    """Deep reasoning audit returned by System 2 only for System 1 top candidates."""

    approved: bool
    fair_value_eur: float = Field(..., gt=0.0)
    recommended_offer_eur: float = Field(..., gt=0.0)
    hidden_defect_risk: float = Field(default=0.1, ge=0.0, le=1.0)
    seller_trust_score: float = Field(default=0.8, ge=0.0, le=1.0)
    negotiation_message: str = Field(default="")
    reasoning: str = Field(default="")


class ValuationDecision(BaseModel):
    """Final dual-process valuation and routing decision for a candidate listing."""

    listing_id: str
    canonical_id: str | None = None
    outcome: RoutingOutcome
    system2_invoked: bool = False
    distribution: ValuationDistribution | None = None
    system1_estimate: System1MarginEstimate | None = None
    system2_audit: System2DealAudit | None = None
    explanation: str = Field(default="")


class ClosedDealFeedback(BaseModel):
    """Observed real-world outcome used to calibrate future System 1 valuation multipliers."""

    listing_id: str = Field(..., min_length=1)
    canonical_id: str = Field(..., min_length=1)
    predicted_resale_eur: float = Field(..., gt=0.0)
    realized_value_eur: float = Field(..., gt=0.0)
    deal_completed: bool = Field(default=True)
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
