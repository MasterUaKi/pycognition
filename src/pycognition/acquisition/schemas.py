# File: src/pycognition/acquisition/schemas.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Pydantic data models and policies for polite web acquisition and source discovery.
# DE: Pydantic-Datenmodelle und Richtlinien für schonende Datenerfassung und Quellenerkennung.

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class CircuitState(str, Enum):
    """Circuit breaker states for per-domain request protection."""

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class SourceCategory(str, Enum):
    """Classification of discovered reference valuation sources."""

    CLASSIFIEDS = "classifieds"
    COMPLETED_SALES = "completed_sales"
    PRICE_AGGREGATOR = "price_aggregator"
    EXPERT_FORUM = "expert_forum"
    OTHER = "other"


class DomainRatePolicy(BaseModel):
    """Per-domain throttling, jitter, caching, and circuit-breaker configuration."""

    domain: str = Field(..., min_length=1, description="Target hostname without scheme or port")
    min_delay_sec: float = Field(default=2.5, ge=0.0, description="Minimum human-like pause in seconds")
    max_delay_sec: float = Field(default=7.5, ge=0.0, description="Maximum human-like pause in seconds")
    jitter_sigma: float = Field(default=0.35, gt=0.0, description="Log-normal dispersion parameter")
    max_requests_per_hour: int = Field(default=60, ge=1, description="Sliding 60-minute request cap")
    max_consecutive_errors: int = Field(default=3, ge=1, description="Failure threshold before opening circuit")
    cooldown_sec: float = Field(default=300.0, ge=1.0, description="Cooldown duration when circuit is open")
    cache_ttl_sec: int = Field(default=3600, ge=0, description="Fresh cache lifetime in seconds")
    user_agent: str = Field(
        default=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        min_length=1,
    )
    extra_headers: dict[str, str] = Field(default_factory=dict)

    @field_validator("domain")
    @classmethod
    def _normalize_domain(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("max_delay_sec")
    @classmethod
    def _validate_delay_range(cls, max_val: float, info: Any) -> float:
        min_val = info.data.get("min_delay_sec", 0.0)
        if max_val < min_val:
            raise ValueError("max_delay_sec must be greater than or equal to min_delay_sec")
        return max_val


class FetchRequest(BaseModel):
    """Request specification for PoliteCrawlerEngine."""

    url: str = Field(..., min_length=1)
    domain_override: str | None = Field(default=None)
    use_cache: bool = Field(default=True)
    force_refresh: bool = Field(default=False)
    metadata: dict[str, Any] = Field(default_factory=dict)


class FetchResponse(BaseModel):
    """Normalized HTTP or cached acquisition response."""

    url: str
    final_url: str
    domain: str
    status_code: int
    content: str
    content_sha256: str
    from_cache: bool = False
    wait_applied_sec: float = 0.0
    elapsed_ms: float = 0.0
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    headers: dict[str, str] = Field(default_factory=dict)


class DiscoveredSource(BaseModel):
    """Reference pricing or forum source proposed by System 2."""

    source_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    domain: str = Field(..., min_length=1)
    category: SourceCategory = Field(default=SourceCategory.OTHER)
    search_url_template: str = Field(
        ...,
        min_length=1,
        description="URL template containing '{query}' placeholder",
    )
    trust_weight: float = Field(default=0.8, ge=0.0, le=1.0)
    rationale: str = Field(default="")

    @field_validator("domain")
    @classmethod
    def _normalize_source_domain(cls, value: str) -> str:
        return value.strip().lower()


class CrystallizedExtractorSpec(BaseModel):
    """Verified deterministic Python extractor crystallized for zero-token System 1 execution."""

    extractor_id: str = Field(..., min_length=1)
    source_id: str = Field(..., min_length=1)
    domain: str = Field(..., min_length=1)
    function_name: str = Field(default="extract_records")
    source_code: str = Field(..., min_length=1)
    code_sha256: str = Field(..., min_length=64, max_length=64)
    sample_url: str = Field(..., min_length=1)
    sample_records_count: int = Field(..., ge=1)
    verified_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
