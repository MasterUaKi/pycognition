# File: src/pycognition/acquisition/crawler.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Async polite HTTP acquisition engine integrating SQLite cache and per-domain scheduler.
# DE: Asynchrone schonende HTTP-Erfassungs-Engine mit SQLite-Cache und Domain-Scheduler.

from __future__ import annotations

import time
from datetime import datetime, timezone

import httpx

from pycognition.acquisition.cache import SQLiteResponseCache, compute_sha256
from pycognition.acquisition.rate_limiter import PoliteDomainScheduler, extract_domain
from pycognition.acquisition.schemas import FetchRequest, FetchResponse


class PoliteCrawlerEngine:
    """Executes respectful HTTP GET requests with caching, conditional revalidation, and throttling."""

    def __init__(
        self,
        cache: SQLiteResponseCache,
        scheduler: PoliteDomainScheduler,
        client: httpx.AsyncClient | None = None,
        timeout_sec: float = 20.0,
    ) -> None:
        self._cache = cache
        self._scheduler = scheduler
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_sec),
            follow_redirects=True,
        )

    async def __aenter__(self) -> PoliteCrawlerEngine:
        return self

    async def __aexit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        """Close the internal HTTP client if owned by this engine."""
        if self._owns_client:
            await self._client.aclose()

    async def fetch(self, request: FetchRequest) -> FetchResponse:
        """Fetch a URL politely, serving fresh cached payloads without network traffic."""
        domain = (request.domain_override or extract_domain(request.url)).strip().lower()
        policy = self._scheduler.get_policy(domain)

        # 1. Serve fresh local cache hit immediately (0 network calls, 0 delay)
        if request.use_cache and not request.force_refresh:
            fresh = self._cache.get_fresh(request.url)
            if fresh is not None:
                return FetchResponse(
                    url=fresh.url,
                    final_url=fresh.final_url,
                    domain=fresh.domain,
                    status_code=fresh.status_code,
                    content=fresh.content,
                    content_sha256=fresh.content_sha256,
                    from_cache=True,
                    wait_applied_sec=0.0,
                    elapsed_ms=0.0,
                    fetched_at=datetime.fromtimestamp(fresh.fetched_at_epoch, tz=timezone.utc),
                )

        # 2. Prepare headers (including conditional revalidation headers when stale entry exists)
        stale = self._cache.get_stale(request.url) if request.use_cache else None
        headers: dict[str, str] = {
            "User-Agent": policy.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
            "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
            **policy.extra_headers,
        }
        if stale is not None and not request.force_refresh:
            if stale.etag:
                headers["If-None-Match"] = stale.etag
            if stale.last_modified:
                headers["If-Modified-Since"] = stale.last_modified

        # 3. Wait politely according to per-domain schedule and circuit breaker
        wait_sec = await self._scheduler.acquire(domain)
        t0 = time.perf_counter()

        try:
            response = await self._client.get(request.url, headers=headers)
        except httpx.HTTPError:
            self._scheduler.record_failure(domain, status_code=None)
            raise

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        resp_headers = {k.lower(): v for k, v in response.headers.items()}

        # 4. Handle HTTP 304 Not Modified by extending local TTL
        if response.status_code == 304 and stale is not None:
            self._scheduler.record_success(domain)
            refreshed = self._cache.touch_ttl(request.url, policy.cache_ttl_sec) or stale
            return FetchResponse(
                url=refreshed.url,
                final_url=refreshed.final_url,
                domain=refreshed.domain,
                status_code=refreshed.status_code,
                content=refreshed.content,
                content_sha256=refreshed.content_sha256,
                from_cache=True,
                wait_applied_sec=wait_sec,
                elapsed_ms=elapsed_ms,
                headers=resp_headers,
            )

        # 5. Track rate-limit / block / server errors in the domain circuit breaker
        if response.status_code in {403, 429} or response.status_code >= 500:
            self._scheduler.record_failure(domain, status_code=response.status_code)
            content_text = response.text
            return FetchResponse(
                url=request.url,
                final_url=str(response.url),
                domain=domain,
                status_code=response.status_code,
                content=content_text,
                content_sha256=compute_sha256(content_text),
                from_cache=False,
                wait_applied_sec=wait_sec,
                elapsed_ms=elapsed_ms,
                headers=resp_headers,
            )

        # 6. Persist successful response in SQLite cache
        self._scheduler.record_success(domain)
        content_text = response.text
        final_url = str(response.url)
        content_hash = compute_sha256(content_text)

        if request.use_cache and 200 <= response.status_code < 300:
            self._cache.put(
                url=request.url,
                final_url=final_url,
                domain=domain,
                status_code=response.status_code,
                content=content_text,
                ttl_sec=policy.cache_ttl_sec,
                etag=resp_headers.get("etag"),
                last_modified=resp_headers.get("last-modified"),
            )

        return FetchResponse(
            url=request.url,
            final_url=final_url,
            domain=domain,
            status_code=response.status_code,
            content=content_text,
            content_sha256=content_hash,
            from_cache=False,
            wait_applied_sec=wait_sec,
            elapsed_ms=elapsed_ms,
            headers=resp_headers,
        )
