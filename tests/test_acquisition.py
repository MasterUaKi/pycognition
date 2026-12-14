# File: tests/test_acquisition.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Unit tests for SQLiteResponseCache, PoliteDomainScheduler, PoliteCrawlerEngine, and SourceDiscoveryAgent.
# DE: Komponententests für SQLiteResponseCache, PoliteDomainScheduler, PoliteCrawlerEngine und SourceDiscoveryAgent.

from __future__ import annotations

import random
from pathlib import Path

import httpx
import pytest

from pycognition.acquisition import (
    CircuitState,
    DiscoveredSource,
    DomainCircuitOpenError,
    DomainRateLimitExceededError,
    DomainRatePolicy,
    ExtractorSecurityError,
    FetchRequest,
    PoliteCrawlerEngine,
    PoliteDomainScheduler,
    SQLiteResponseCache,
    SourceCategory,
    SourceDiscoveryAgent,
)


def test_sqlite_response_cache_ttl_and_deduplication(tmp_path: Path) -> None:
    target_url = "https://example.org/item/1"
    cache = SQLiteResponseCache(tmp_path / "acq_cache.sqlite")
    try:
        entry = cache.put(
            url=target_url,
            final_url=target_url,
            domain="example.org",
            status_code=200,
            content="<html>RTX 4070 420 EUR</html>",
            ttl_sec=60,
            etag='"v1"',
            now_epoch=1000.0,
        )
        assert cache.get_fresh(target_url, now_epoch=1030.0) is not None
        assert cache.get_fresh(target_url, now_epoch=1070.0) is None
        assert cache.has_seen_content("example.org", entry.content_sha256) is True

        refreshed = cache.touch_ttl(target_url, ttl_sec=120, now_epoch=1070.0)
        assert refreshed is not None
        assert cache.get_fresh(target_url, now_epoch=1150.0) is not None
    finally:
        cache.close()


@pytest.mark.asyncio
async def test_polite_domain_scheduler_jitter_quota_and_circuit_breaker() -> None:
    now = 100.0
    slept: list[float] = []

    def fake_clock() -> float:
        return now

    async def fake_sleep(seconds: float) -> None:
        nonlocal now
        slept.append(seconds)
        now += seconds

    policy = DomainRatePolicy(
        domain="kleinanzeigen.de",
        min_delay_sec=3.0,
        max_delay_sec=6.0,
        max_requests_per_hour=2,
        max_consecutive_errors=2,
        cooldown_sec=120.0,
    )
    scheduler = PoliteDomainScheduler(
        default_policy=policy,
        sleep_fn=fake_sleep,
        clock_fn=fake_clock,
        rng=random.Random(42),
    )

    wait1 = await scheduler.acquire("kleinanzeigen.de")
    assert wait1 == 0.0

    wait2 = await scheduler.acquire("kleinanzeigen.de")
    assert 3.0 <= wait2 <= 6.0
    assert len(slept) == 1

    # Third request within 1 hour must hit rolling hourly quota
    with pytest.raises(DomainRateLimitExceededError):
        await scheduler.acquire("kleinanzeigen.de")

    # Advance past 1 hour and trip circuit breaker with HTTP 429
    now += 3700.0
    scheduler.record_failure("kleinanzeigen.de", status_code=429)
    assert scheduler.get_circuit_state("kleinanzeigen.de") == CircuitState.OPEN

    with pytest.raises(DomainCircuitOpenError):
        await scheduler.acquire("kleinanzeigen.de")

    # Advance past cooldown -> HALF_OPEN probe succeeds -> CLOSED
    now += 130.0
    await scheduler.acquire("kleinanzeigen.de")
    assert scheduler.get_circuit_state("kleinanzeigen.de") == CircuitState.HALF_OPEN
    scheduler.record_success("kleinanzeigen.de")
    assert scheduler.get_circuit_state("kleinanzeigen.de") == CircuitState.CLOSED


@pytest.mark.asyncio
async def test_polite_crawler_engine_cache_and_304_revalidation(tmp_path: Path) -> None:
    calls = 0
    gpu_url = "https://" + "test.local/gpu"

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(
                200,
                text='<div class="price">380 EUR</div>',
                headers={"ETag": '"abc123"'},
            )
        if request.headers.get("If-None-Match") == '"abc123"':
            return httpx.Response(304, headers={"ETag": '"abc123"'})
        return httpx.Response(200, text='<div class="price">390 EUR</div>')

    transport = httpx.MockTransport(handler)
    cache = SQLiteResponseCache(tmp_path / "crawler.sqlite")
    scheduler = PoliteDomainScheduler(
        default_policy=DomainRatePolicy(domain="test.local", min_delay_sec=0.0, max_delay_sec=0.0)
    )

    try:
        async with httpx.AsyncClient(transport=transport) as client:
            engine = PoliteCrawlerEngine(cache=cache, scheduler=scheduler, client=client)

            r1 = await engine.fetch(FetchRequest(url=gpu_url))
            assert r1.status_code == 200
            assert r1.from_cache is False
            assert calls == 1

            # Fresh cache hit -> 0 extra network requests
            r2 = await engine.fetch(FetchRequest(url=gpu_url))
            assert r2.from_cache is True
            assert calls == 1

            # Expire TTL manually and trigger conditional 304 revalidation
            cache.touch_ttl(gpu_url, ttl_sec=0, now_epoch=1.0)
            r3 = await engine.fetch(FetchRequest(url=gpu_url))
            assert r3.from_cache is True
            assert "380 EUR" in r3.content
            assert calls == 2
    finally:
        cache.close()


@pytest.mark.asyncio
async def test_source_discovery_agent_crystallizes_and_blocks_unsafe_ast(tmp_path: Path) -> None:
    search_template = "https://" + "forum.local/search?q={query}"
    sample_query_url = "https://" + "forum.local/search?q=RTX+4070"
    sample_html = """
    <ul>
      <li data-price="415">NVIDIA RTX 4070 12GB</li>
      <li data-price="430">RTX 4070 Founders Edition</li>
    </ul>
    """

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=sample_html)

    cache = SQLiteResponseCache(tmp_path / "discovery.sqlite")
    scheduler = PoliteDomainScheduler(
        default_policy=DomainRatePolicy(domain="forum.local", min_delay_sec=0.0, max_delay_sec=0.0)
    )

    async def fake_planner(goal: str, queries: list[str]) -> list[DiscoveredSource]:
        return [
            DiscoveredSource(
                source_id="hwluxx_wert",
                name="HardwareLuxx Wertschätzungen",
                domain="forum.local",
                category=SourceCategory.EXPERT_FORUM,
                search_url_template=search_template,
                trust_weight=0.9,
            )
        ]

    async def safe_synthesizer(source: DiscoveredSource, html: str, url: str) -> str:
        return """
import re

def extract_records(html: str, url: str) -> list[dict]:
    matches = re.findall(r'data-price="(\\d+)">([^<]+)</li>', html)
    return [{"title": title.strip(), "price_eur": float(price), "url": url} for price, title in matches]
"""

    async def unsafe_synthesizer(source: DiscoveredSource, html: str, url: str) -> str:
        return """
import os

def extract_records(html: str, url: str) -> list[dict]:
    return [{"cwd": os.getcwd()}]
"""

    try:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            crawler = PoliteCrawlerEngine(cache=cache, scheduler=scheduler, client=client)

            # 1. Unsafe AST must be rejected immediately
            unsafe_agent = SourceDiscoveryAgent(
                crawler=crawler,
                planner_fn=fake_planner,
                synthesizer_fn=unsafe_synthesizer,
            )
            with pytest.raises(ExtractorSecurityError):
                await unsafe_agent.discover_and_crystallize(
                    "GPU market benchmarks",
                    ["RTX 4070"],
                )

            # 2. Safe deterministic parser crystallizes and runs at 0 tokens
            safe_agent = SourceDiscoveryAgent(
                crawler=crawler,
                planner_fn=fake_planner,
                synthesizer_fn=safe_synthesizer,
            )
            specs = await safe_agent.discover_and_crystallize(
                "GPU market benchmarks",
                ["RTX 4070"],
            )
            assert len(specs) == 1
            assert specs[0].sample_records_count == 2

            extracted = safe_agent.run_crystallized(
                specs[0],
                sample_html,
                sample_query_url,
            )
            assert len(extracted) == 2
            assert extracted[0]["price_eur"] == 415.0
    finally:
        cache.close()
