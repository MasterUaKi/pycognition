# File: src/pycognition/acquisition/rate_limiter.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Polite per-domain scheduler with log-normal human jitter, hourly caps, and circuit breaker.
# DE: Schonender Domain-Scheduler mit log-normalem Jitter, Stundenlimits und Circuit-Breaker.

from __future__ import annotations

import asyncio
import math
import random
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Awaitable, Callable
from urllib.parse import urlparse

from pycognition.acquisition.schemas import CircuitState, DomainRatePolicy

SleepFn = Callable[[float], Awaitable[None]]
ClockFn = Callable[[], float]


class AcquisitionThrottleError(RuntimeError):
    """Base error raised when a domain request is blocked by politeness guards."""


class DomainCircuitOpenError(AcquisitionThrottleError):
    """Raised when a domain circuit breaker is OPEN due to HTTP 429/403 or repeated failures."""

    def __init__(self, domain: str, retry_after_sec: float) -> None:
        self.domain = domain
        self.retry_after_sec = retry_after_sec
        super().__init__(
            f"Circuit breaker OPEN for domain '{domain}'. Retry after {retry_after_sec:.1f}s."
        )


class DomainRateLimitExceededError(AcquisitionThrottleError):
    """Raised when a domain reaches its rolling 1-hour request quota."""

    def __init__(self, domain: str, retry_after_sec: float) -> None:
        self.domain = domain
        self.retry_after_sec = retry_after_sec
        super().__init__(
            f"Hourly request cap reached for domain '{domain}'. Retry after {retry_after_sec:.1f}s."
        )


def extract_domain(url: str) -> str:
    """Extract normalized lowercase hostname without port from a URL."""
    parsed = urlparse(url)
    host = parsed.netloc or parsed.path.split("/")[0]
    return host.split(":")[0].strip().lower()


@dataclass
class _DomainRuntimeState:
    """Mutable per-domain scheduling and circuit-breaker state."""

    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_request_monotonic: float | None = None
    request_timestamps: deque[float] = field(default_factory=deque)
    consecutive_errors: int = 0
    circuit_state: CircuitState = CircuitState.CLOSED
    circuit_opened_at: float | None = None


class PoliteDomainScheduler:
    """Coordinates polite delays, hourly quotas, and circuit breakers independently per domain."""

    _HOUR_SEC: float = 3600.0
    _HARD_TRIP_STATUS_CODES: frozenset[int] = frozenset({403, 429})

    def __init__(
        self,
        default_policy: DomainRatePolicy | None = None,
        domain_policies: dict[str, DomainRatePolicy] | None = None,
        sleep_fn: SleepFn = asyncio.sleep,
        clock_fn: ClockFn = time.monotonic,
        rng: random.Random | None = None,
    ) -> None:
        self._default_policy = default_policy or DomainRatePolicy(domain="default")
        self._policies: dict[str, DomainRatePolicy] = {
            k.strip().lower(): v for k, v in (domain_policies or {}).items()
        }
        self._sleep = sleep_fn
        self._clock = clock_fn
        self._rng = rng or random.Random()
        self._states: dict[str, _DomainRuntimeState] = {}

    def register_policy(self, policy: DomainRatePolicy) -> None:
        """Register or override a DomainRatePolicy for a specific domain."""
        self._policies[policy.domain.strip().lower()] = policy

    def get_policy(self, domain: str) -> DomainRatePolicy:
        """Resolve the effective DomainRatePolicy for a domain."""
        normalized = domain.strip().lower()
        if normalized in self._policies:
            return self._policies[normalized]
        return self._default_policy.model_copy(update={"domain": normalized})

    def get_circuit_state(self, domain: str) -> CircuitState:
        """Inspect current circuit breaker state for a domain."""
        state = self._states.get(domain.strip().lower())
        return CircuitState.CLOSED if state is None else state.circuit_state

    def compute_human_delay(self, policy: DomainRatePolicy) -> float:
        """Sample a human-like inter-request delay using bounded log-normal jitter."""
        if policy.max_delay_sec <= 0.0:
            return 0.0
        if policy.max_delay_sec == policy.min_delay_sec:
            return policy.min_delay_sec

        low = max(policy.min_delay_sec, 1e-3)
        high = max(policy.max_delay_sec, low)
        mu = math.log(math.sqrt(low * high))
        sampled = self._rng.lognormvariate(mu, policy.jitter_sigma)
        return max(policy.min_delay_sec, min(policy.max_delay_sec, sampled))

    async def acquire(self, domain: str) -> float:
        """Wait politely for a request slot on the target domain and enforce quotas/breakers."""
        normalized = domain.strip().lower()
        policy = self.get_policy(normalized)
        state = self._states.setdefault(normalized, _DomainRuntimeState())

        async with state.lock:
            now = self._clock()

            # 1. Check circuit breaker state
            if state.circuit_state == CircuitState.OPEN:
                opened_at = state.circuit_opened_at or now
                elapsed = now - opened_at
                if elapsed < policy.cooldown_sec:
                    raise DomainCircuitOpenError(normalized, policy.cooldown_sec - elapsed)
                state.circuit_state = CircuitState.HALF_OPEN

            # 2. Prune timestamps older than 1 hour and enforce sliding cap
            cutoff = now - self._HOUR_SEC
            while state.request_timestamps and state.request_timestamps[0] <= cutoff:
                state.request_timestamps.popleft()

            if len(state.request_timestamps) >= policy.max_requests_per_hour:
                oldest = state.request_timestamps[0]
                retry_after = max(1.0, (oldest + self._HOUR_SEC) - now)
                raise DomainRateLimitExceededError(normalized, retry_after)

            # 3. Apply human jitter delay since previous request to this domain
            wait_applied = 0.0
            if state.last_request_monotonic is not None:
                target_gap = self.compute_human_delay(policy)
                elapsed_since_last = now - state.last_request_monotonic
                if elapsed_since_last < target_gap:
                    wait_applied = target_gap - elapsed_since_last
                    await self._sleep(wait_applied)

            actual_now = self._clock()
            state.last_request_monotonic = actual_now
            state.request_timestamps.append(actual_now)
            return wait_applied

    def record_success(self, domain: str) -> None:
        """Reset error counters and close circuit breaker after a healthy response."""
        normalized = domain.strip().lower()
        state = self._states.setdefault(normalized, _DomainRuntimeState())
        state.consecutive_errors = 0
        state.circuit_state = CircuitState.CLOSED
        state.circuit_opened_at = None

    def record_failure(self, domain: str, status_code: int | None = None) -> None:
        """Record an HTTP or transport failure and trip the circuit breaker if thresholds are met."""
        normalized = domain.strip().lower()
        policy = self.get_policy(normalized)
        state = self._states.setdefault(normalized, _DomainRuntimeState())
        state.consecutive_errors += 1

        hard_trip = status_code in self._HARD_TRIP_STATUS_CODES
        if hard_trip or state.consecutive_errors >= policy.max_consecutive_errors:
            state.circuit_state = CircuitState.OPEN
            state.circuit_opened_at = self._clock()
