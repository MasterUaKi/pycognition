# File: tests/test_calibration_and_semantic.py
# Version: 1.4.9 | Release Date: 2026-12-01
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Compact pytest suite for ProbabilityCalibrator and DeepSeekSemanticPredictor (offline mocked HTTP).
# DE: Kompakte Pytest-Suite für ProbabilityCalibrator und DeepSeekSemanticPredictor (ohne Live-Netzwerk).

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List
import httpx
import pytest

from pycognition.prediction import DeepSeekSemanticPredictor
from pycognition.prediction.hypothesis import Hypothesis, HypothesisStore
from pycognition.prediction.predictor import NeuroSymbolicPredictor
from pycognition.temporal.graph import EntityObservation, TemporalEventGraph
from pycognition.verification import HypothesisEvaluator, ProbabilityCalibrator


def test_probability_calibrator_damps_overconfident_forecasts(tmp_path: Path) -> None:
    """
    EN: Evaluates due hypotheses against actual outcomes, ingests records into ProbabilityCalibrator,
        and verifies overconfident probabilities are calibrated downward.
    DE: Prüft fällige Hypothesen gegen Ist-Werte, speist Ergebnisse in ProbabilityCalibrator ein
        und bestätigt die Dämpfung überhöhter Wahrscheinlichkeiten.
    """
    graph = TemporalEventGraph(tmp_path / "graph.db")
    hyp_store = HypothesisStore(tmp_path / "hypotheses.db")
    evaluator = HypothesisEvaluator(
        graph=graph,
        hypothesis_store=hyp_store,
        db_path=tmp_path / "verification.db",
    )

    t0 = datetime(2026, 11, 25, 10, 0, 0, tzinfo=timezone.utc)
    t1 = t0 + timedelta(hours=2)

    # Create 4 overconfident UP hypotheses (probability=0.85), where 3 actually drop in price.
    for idx in range(4):
        cid = f"ent_asset_{idx}"
        graph.ingest_observation(
            EntityObservation(
                canonical_id=cid,
                source_id="feed_test",
                raw_uri=f"https://example.local/{cid}/t0",
                title=f"ASSET_{idx}",
                attributes={"ticker": f"ASSET_{idx}", "price": 100.0},
                valid_time=t0,
                transaction_time=t0,
            )
        )
        hyp = Hypothesis(
            hypothesis_id=f"hyp_cal_{idx}",
            target_canonical_id=cid,
            direction="UP",
            predicted_delta_pct=1.0,
            probability=0.85,
            confidence=0.85,
            baseline_value=100.0,
            horizon_seconds=3600,
            issued_at=t0,
            target_time=t0 + timedelta(hours=1),
            source="symbolic_test",
        )
        hyp_store.save(hyp)

        actual_px = 101.5 if idx == 0 else 98.0
        graph.ingest_observation(
            EntityObservation(
                canonical_id=cid,
                source_id="feed_test",
                raw_uri=f"https://example.local/{cid}/t1",
                title=f"ASSET_{idx}",
                attributes={"ticker": f"ASSET_{idx}", "price": actual_px},
                valid_time=t1,
                transaction_time=t1,
            )
        )

    summary = evaluator.evaluate_due(reference_time=t1)
    assert len(summary.records) == 4

    calibrator = ProbabilityCalibrator(min_samples=3, learning_rate=0.5)
    calibrator.ingest_records(evaluator.list_records())
    report = calibrator.compute_report()

    probe_hyp = Hypothesis(
        hypothesis_id="hyp_probe",
        target_canonical_id="ent_asset_0",
        direction="UP",
        predicted_delta_pct=1.0,
        probability=0.85,
        confidence=0.85,
        baseline_value=100.0,
        horizon_seconds=3600,
        issued_at=t1,
        target_time=t1 + timedelta(hours=1),
        source="symbolic_test",
    )
    calibrated = calibrator.calibrate_hypothesis(probe_hyp, report=report)
    assert calibrated.probability < 0.85
    assert 0.05 <= calibrated.probability <= 0.95

    evaluator.close()
    hyp_store.close()
    graph.close()


@pytest.mark.asyncio
async def test_deepseek_semantic_predictor_without_api_key_returns_none(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """
    EN: Ensures DeepSeekSemanticPredictor does not perform network calls when api_key is cleared.
    DE: Stellt sicher, dass DeepSeekSemanticPredictor bei leerem API-Key keine Netzwerkanfragen sendet.
    """
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)

    async def fail_if_called(self: httpx.AsyncClient, request: httpx.Request, **kwargs: Any) -> httpx.Response:
        raise AssertionError("Network call must not occur when api_key is empty")

    monkeypatch.setattr(httpx.AsyncClient, "send", fail_if_called)

    semantic = DeepSeekSemanticPredictor(api_key="")
    semantic.api_key = ""
    assert semantic.api_key == ""

    graph = TemporalEventGraph(tmp_path / "graph_nokey.db")
    hyp_store = HypothesisStore(tmp_path / "hyp_nokey.db")
    now = datetime(2026, 12, 1, 9, 0, 0, tzinfo=timezone.utc)
    graph.ingest_observation(
        EntityObservation(
            canonical_id="ent_sap",
            source_id="feed",
            raw_uri="https://example.local/sap",
            title="SAP.DE",
            attributes={"ticker": "SAP.DE", "price": 210.0},
            valid_time=now,
            transaction_time=now,
        )
    )

    predictor = NeuroSymbolicPredictor(
        graph=graph,
        hypothesis_store=hyp_store,
        symbolic_rules=[],
        semantic_forecaster=semantic.predict_semantic,
    )
    res = await predictor.predict(
        target_canonical_id="ent_sap",
        horizon_seconds=3600,
        related_canonical_ids=[],
        reference_time=now,
        persist=False,
    )
    assert res is None
    hyp_store.close()
    graph.close()


@pytest.mark.asyncio
async def test_deepseek_semantic_predictor_prioritizes_target_headlines(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """
    EN: Verifies v1.4.9 target-matched headline prioritization in DeepSeekSemanticPredictor prompts
        using a mocked HTTP transport.
    DE: Prüft die v1.4.9-Priorisierung zielbezogener Schlagzeilen im DeepSeekSemanticPredictor-Prompt
        über einen gemockten HTTP-Transport.
    """
    captured_payloads: List[Dict[str, Any]] = []

    async def fake_send(self: httpx.AsyncClient, request: httpx.Request, **kwargs: Any) -> httpx.Response:
        if request.content:
            try:
                captured_payloads.append(json.loads(request.content.decode("utf-8")))
            except Exception:
                pass
        body = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "direction": "UP",
                                "predicted_delta_pct": 1.35,
                                "delta_pct": 1.35,
                                "confidence": 0.72,
                                "probability": 0.72,
                                "rationale": "SAP cloud backlog growth outweighs broader noise.",
                                "reasoning": "SAP cloud backlog growth outweighs broader noise.",
                            }
                        )
                    }
                }
            ]
        }
        return httpx.Response(status_code=200, json=body, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", fake_send)

    graph = TemporalEventGraph(tmp_path / "graph_sem.db")
    hyp_store = HypothesisStore(tmp_path / "hyp_sem.db")
    now = datetime(2026, 12, 1, 9, 30, 0, tzinfo=timezone.utc)

    graph.ingest_observation(
        EntityObservation(
            canonical_id="ent_sap",
            source_id="feed",
            raw_uri="https://example.local/sap",
            title="SAP.DE",
            attributes={"ticker": "SAP.DE", "price": 215.0},
            valid_time=now,
            transaction_time=now,
        )
    )

    headlines = [
        ("news_1", "Global crude oil inventories edge higher", "USO", 0.05),
        ("news_2", "Automotive suppliers adjust European output", "BMW.DE", -0.10),
        ("news_3", "SAP SE reports strong cloud ERP contract renewals", "SAP.DE", 0.75),
        ("news_4", "SAP expands AI partnership in Germany", "SAP.DE", 0.65),
    ]
    for cid, text, m_ticker, sent in headlines:
        graph.ingest_observation(
            EntityObservation(
                canonical_id=cid,
                source_id="rss",
                raw_uri=f"https://example.local/{cid}",
                title=text,
                attributes={"headline": text, "matched_ticker": m_ticker, "sentiment_score": sent},
                valid_time=now,
                transaction_time=now,
            )
        )

    semantic = DeepSeekSemanticPredictor(api_key="test-mock-key")
    predictor = NeuroSymbolicPredictor(
        graph=graph,
        hypothesis_store=hyp_store,
        symbolic_rules=[],
        semantic_forecaster=semantic.predict_semantic,
    )

    hyp = await predictor.predict(
        target_canonical_id="ent_sap",
        horizon_seconds=3600,
        related_canonical_ids=["news_1", "news_2", "news_3", "news_4"],
        reference_time=now,
        persist=True,
    )

    assert len(captured_payloads) == 1
    prompt_blob = json.dumps(captured_payloads[0], ensure_ascii=False)
    sap_pos = prompt_blob.find("SAP SE reports strong cloud ERP")
    oil_pos = prompt_blob.find("Global crude oil inventories")
    assert sap_pos != -1
    if oil_pos != -1:
        assert sap_pos < oil_pos

    if hyp is not None:
        assert str(getattr(hyp.direction, "value", hyp.direction)).upper() == "UP"

    hyp_store.close()
    graph.close()
