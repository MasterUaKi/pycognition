# File: src/pycognition/resolution/schemas.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Pydantic models and enums for faceted entity and condition disentanglement.
# DE: Pydantic-Modelle und Enums für facettierte Entitäts- und Zustandsauflösung.

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class ConditionSeverity(str, Enum):
    """Normalized functional and commercial condition tiers."""

    INTACT = "intact"
    MINOR_COSMETIC = "minor_cosmetic"
    INCOMPLETE_ACCESSORIES = "incomplete_accessories"
    UNVERIFIED_FUNCTION = "unverified_function"
    DEFECTIVE_FOR_PARTS = "defective_for_parts"
    NON_PRODUCT_ITEM = "non_product_item"


class FacetCategory(str, Enum):
    """Semantic dimension of an extracted modifier facet."""

    CONDITION = "condition"
    COMPLETENESS = "completeness"
    LOGISTICS = "logistics"
    LISTING_TYPE = "listing_type"
    RISK = "risk"


class ResolutionTrack(str, Enum):
    """Execution track that produced the canonical entity resolution."""

    SYSTEM_1_DETERMINISTIC = "system_1_deterministic"
    SYSTEM_1_ALIAS_MEMORY = "system_1_alias_memory"
    SYSTEM_2_NEURAL = "system_2_neural"
    UNRESOLVED = "unresolved"


class ExtractedFacet(BaseModel):
    """Single disentangled modifier (defect, completeness, logistics, or listing type)."""

    facet_id: str = Field(..., min_length=1)
    category: FacetCategory
    code: str = Field(..., min_length=1, description="Canonical facet code, e.g. DEFECTIVE, OVP_ONLY")
    severity: ConditionSeverity
    matched_phrase: str = Field(..., min_length=1)
    value_multiplier: float = Field(
        default=1.0,
        ge=0.0,
        le=1.5,
        description="Expected valuation multiplier relative to an intact complete unit",
    )
    is_disqualifying: bool = Field(
        default=False,
        description="If True, the listing should be excluded from standard arbitrage candidates",
    )
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class FacetRule(BaseModel):
    """Deterministic System 1 rule for detecting condition, completeness, or listing-type facets."""

    rule_id: str = Field(..., min_length=1)
    category: FacetCategory
    code: str = Field(..., min_length=1)
    severity: ConditionSeverity
    patterns: list[str] = Field(..., min_length=1)
    is_regex: bool = Field(default=False)
    value_multiplier: float = Field(default=1.0, ge=0.0, le=1.5)
    is_disqualifying: bool = Field(default=False)
    priority: int = Field(default=100)


class CanonicalEntityPattern(BaseModel):
    """Deterministic System 1 catalog rule mapping normalized tokens/regexes to a canonical SKU."""

    canonical_id: str = Field(..., min_length=1)
    entity_type: str = Field(default="hardware", min_length=1)
    display_name: str = Field(..., min_length=1)
    required_tokens: list[str] = Field(
        default_factory=list,
        description="All normalized tokens that must appear in the listing text",
    )
    regex_patterns: list[str] = Field(
        default_factory=list,
        description="Optional regex patterns; at least one must match if provided",
    )
    negative_tokens: list[str] = Field(
        default_factory=list,
        description="Tokens that disqualify this SKU (e.g. 'ti' or 'super' for base GPU)",
    )
    attributes: dict[str, Any] = Field(default_factory=dict)
    priority: int = Field(default=100)

    @field_validator("canonical_id")
    @classmethod
    def _normalize_canonical_id(cls, value: str) -> str:
        return value.strip().upper()


class System2DisentanglementProposal(BaseModel):
    """Structured output produced by System 2 when resolving an unknown or ambiguous listing."""

    canonical_id: str | None = Field(default=None)
    entity_type: str | None = Field(default=None)
    display_name: str | None = Field(default=None)
    attributes: dict[str, Any] = Field(default_factory=dict)
    facets: list[ExtractedFacet] = Field(default_factory=list)
    learned_alias_phrase: str | None = Field(
        default=None,
        description="Clean model phrase to memorize in System 1 alias store for future 0-token hits",
    )
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    reasoning: str = Field(default="")


class DisentangledEntityResult(BaseModel):
    """Complete result separating canonical entity identity from condition and risk facets."""

    raw_text: str
    normalized_text: str
    canonical_id: str | None = None
    entity_type: str | None = None
    display_name: str | None = None
    extracted_attributes: dict[str, Any] = Field(default_factory=dict)
    facets: list[ExtractedFacet] = Field(default_factory=list)
    overall_condition: ConditionSeverity = ConditionSeverity.INTACT
    effective_value_multiplier: float = Field(default=1.0, ge=0.0, le=1.5)
    is_viable_item: bool = True
    track: ResolutionTrack = ResolutionTrack.UNRESOLVED
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    unmatched_residual_tokens: list[str] = Field(default_factory=list)
    reasoning: str = Field(default="")
