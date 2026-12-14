# File: src/pycognition/acquisition/__init__.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: [https://github.com/MasterUaKi/pycognition](https://github.com/MasterUaKi/pycognition)
# EN: Public exports for polite web acquisition, caching, rate limiting, and source crystallization.
# DE: Öffentliche Exporte für schonende Web-Erfassung, Caching, Ratenbegrenzung und Quell-Kristallisierung.

from pycognition.acquisition.cache import (
    CachedEntry,
    SQLiteResponseCache,
    compute_sha256,
)
from pycognition.acquisition.crawler import PoliteCrawlerEngine
from pycognition.acquisition.discovery import (
    CrystallizationSinkFn,
    ExternalASTAuditorFn,
    ExtractorSecurityError,
    ExtractorSynthesizerFn,
    ExtractorValidationError,
    RestrictedExtractorAuditor,
    SourceDiscoveryAgent,
    SourcePlannerFn,
)
from pycognition.acquisition.rate_limiter import (
    AcquisitionThrottleError,
    DomainCircuitOpenError,
    DomainRateLimitExceededError,
    PoliteDomainScheduler,
    extract_domain,
)
from pycognition.acquisition.schemas import (
    CircuitState,
    CrystallizedExtractorSpec,
    DiscoveredSource,
    DomainRatePolicy,
    FetchRequest,
    FetchResponse,
    SourceCategory,
)

__all__ = [
    "AcquisitionThrottleError",
    "CachedEntry",
    "CircuitState",
    "CrystallizationSinkFn",
    "CrystallizedExtractorSpec",
    "DiscoveredSource",
    "DomainCircuitOpenError",
    "DomainRateLimitExceededError",
    "DomainRatePolicy",
    "ExternalASTAuditorFn",
    "ExtractorSecurityError",
    "ExtractorSynthesizerFn",
    "ExtractorValidationError",
    "FetchRequest",
    "FetchResponse",
    "PoliteCrawlerEngine",
    "PoliteDomainScheduler",
    "RestrictedExtractorAuditor",
    "SQLiteResponseCache",
    "SourceCategory",
    "SourceDiscoveryAgent",
    "SourcePlannerFn",
    "compute_sha256",
    "extract_domain",
]
