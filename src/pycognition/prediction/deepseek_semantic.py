# File: src/pycognition/prediction/deepseek_semantic.py
# Version: 1.4.9 | Release Date: 2026-11-30
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: System 2 semantic predictor using DeepSeek API with entity-aware headline prioritization.
# DE: System-2-Semantik-Prädiktor mit DeepSeek-API und entitätsbezogener Priorisierung von Schlagzeilen.

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
import httpx

from pycognition.prediction.hypothesis import Hypothesis, PredictionDirection
from pycognition.prediction.predictor import PredictionContext


DEFAULT_DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEFAULT_SEMANTIC_MODEL = "deepseek-chat"


def _resolve_deepseek_key(explicit_key: Optional[str] = None) -> str:
    """
    EN: Resolves DEEPSEEK_API_KEY from explicit argument, environment, or nearby .env file.
    DE: Ermittelt DEEPSEEK_API_KEY aus Argument, Umgebungsvariable oder naheliegender .env-Datei.
    """
    if explicit_key and explicit_key.strip():
        return explicit_key.strip()
    env_val = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if env_val:
        return env_val

    candidates = [
        Path.cwd() / ".env",
        Path(__file__).resolve().parents[3] / ".env",
    ]
    for path in candidates:
        if not path.is_file():
            continue
        for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == "DEEPSEEK_API_KEY":
                return v.strip().strip('"').strip("'")
    return ""


def _extract_json_object(text: str) -> Dict[str, Any]:
    """
    EN: Extracts a JSON object from raw LLM response text (handling optional markdown fences).
    DE: Extrahiert ein JSON-Objekt aus einer LLM-Antwort (inkl. optionaler Code-Blöcke).
    """
    cleaned = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        cleaned = fenced.group(1)
    else:
        brace_match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if brace_match:
            cleaned = brace_match.group(0)
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("EN: Expected JSON object. DE: JSON-Objekt erwartet.")
    return parsed


def _collect_target_terms(ctx: PredictionContext) -> Set[str]:
    """
    EN: Collects lowercase identifier tokens and aliases for the target entity.
    DE: Sammelt Kleinschreib-Suchbegriffe und Aliase für die Zielentität.
    """
    terms: Set[str] = set()
    raw_candidates: List[Any] = [
        ctx.target_node.primary_title,
        ctx.target_node.canonical_id,
        ctx.target_node.attributes.get("ticker"),
        ctx.target_node.attributes.get("name"),
        ctx.target_node.attributes.get("company"),
        ctx.target_node.attributes.get("aliases"),
    ]
    for item in raw_candidates:
        if item is None:
            continue
        if isinstance(item, (list, tuple, set)):
            for sub in item:
                s = str(sub).strip().lower()
                if len(s) >= 2:
                    terms.add(s)
                    base = s.split(".")[0].strip()
                    if len(base) >= 2:
                        terms.add(base)
        else:
            s = str(item).strip().lower()
            if len(s) >= 2:
                terms.add(s)
                base = s.split(".")[0].strip()
                if len(base) >= 2:
                    terms.add(base)
    return terms


class DeepSeekSemanticPredictor:
    """
    EN: System 2 semantic predictor analyzing headlines and graph context via DeepSeek Chat API
        with deterministic entity-relevance ranking so target-matched headlines appear first.
    DE: System-2-Semantik-Prädiktor zur Analyse von Schlagzeilen via DeepSeek-API mit
        deterministischem Relevanz-Ranking für die Zielentität.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = DEFAULT_DEEPSEEK_BASE_URL,
        model_name: str = DEFAULT_SEMANTIC_MODEL,
        temperature: float = 0.1,
        timeout_sec: float = 45.0,
        client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self.api_key = _resolve_deepseek_key(api_key)
        self.base_url = base_url.rstrip("/")
        self.model_name = model_name
        self.temperature = temperature
        self.timeout_sec = timeout_sec
        self._external_client = client

    def _rank_headlines(self, ctx: PredictionContext) -> Tuple[List[str], int]:
        """
        EN: Ranks related headlines by relevance to target entity and returns (ordered_headlines, matched_count).
        DE: Sortiert verknüpfte Schlagzeilen nach Relevanz zur Zielentität und gibt (Liste, Trefferzahl) zurück.
        """
        terms = _collect_target_terms(ctx)
        scored: List[Tuple[int, int, str]] = []
        seen: Set[str] = set()

        for idx, rnode in enumerate(ctx.related_nodes):
            title = (rnode.primary_title or str(rnode.attributes.get("headline", ""))).strip()
            if not title or title == ctx.target_node.primary_title or title in seen:
                continue
            seen.add(title)

            lower_title = title.lower()
            matched_attr = str(rnode.attributes.get("matched_ticker") or "").strip().lower()
            score = 0
            if matched_attr and matched_attr in terms:
                score += 100
            for term in terms:
                if re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", lower_title):
                    score += 50
                elif term in lower_title:
                    score += 20

            scored.append((score, idx, title))

        scored.sort(key=lambda item: (-item[0], item[1]))
        matched_count = sum(1 for item in scored if item[0] > 0)
        ordered = [item[2] for item in scored]
        return ordered, matched_count

    async def predict_semantic(
        self,
        ctx: PredictionContext,
        horizon_seconds: int,
    ) -> Optional[Hypothesis]:
        """
        EN: Evaluates target node attributes and prioritized news headlines via DeepSeek and returns
            a Hypothesis or None if no directional signal is supported.
        DE: Bewertet Zielknoten und priorisierte Nachrichten über DeepSeek und liefert eine
            Hypothesis oder None bei fehlendem Richtungssignal.
        """
        if not self.api_key:
            return None

        raw_price = ctx.target_node.attributes.get("price")
        if raw_price is None:
            return None
        try:
            baseline_price = float(raw_price)
        except (TypeError, ValueError):
            return None
        if baseline_price <= 0.0:
            return None

        headlines, matched_count = self._rank_headlines(ctx)
        if not headlines:
            return None

        ticker = str(ctx.target_node.attributes.get("ticker") or ctx.target_node.primary_title)
        prompt_payload = {
            "instrument": ticker,
            "canonical_id": ctx.target_node.canonical_id,
            "baseline_price": baseline_price,
            "horizon_seconds": horizon_seconds,
            "target_matched_headlines_count": matched_count,
            "headlines": headlines[:25],
        }

        system_prompt = (
            "EN: You are a System 2 financial news analyst for PyCognition. "
            "Assess directional price impact over the given horizon from the prioritized headlines. "
            "Respond strictly with one JSON object: "
            '{"direction":"UP"|"DOWN"|"FLAT","expected_delta_pct":float,"probability":float,'
            '"confidence":float,"rationale":str}. '
            "Keep expected_delta_pct conservative (e.g. -3.0 to +3.0), probability and confidence in [0.0,1.0]. "
            "DE: Du bist ein System-2-Finanzanalyst für PyCognition und bewertest Nachrichten."
        )

        body = {
            "model": self.model_name,
            "temperature": self.temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(prompt_payload, ensure_ascii=False)},
            ],
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        own_client = self._external_client is None
        http = self._external_client or httpx.AsyncClient(timeout=self.timeout_sec)
        try:
            resp = await http.post(f"{self.base_url}/chat/completions", json=body, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            raw_content = str(data["choices"][0]["message"]["content"])
            parsed = _extract_json_object(raw_content)
        except Exception:
            return None
        finally:
            if own_client:
                await http.aclose()

        dir_str = str(parsed.get("direction", "FLAT")).upper().strip()
        if dir_str == "UP":
            direction = PredictionDirection.UP
        elif dir_str == "DOWN":
            direction = PredictionDirection.DOWN
        else:
            direction = PredictionDirection.FLAT

        try:
            delta_pct = float(parsed.get("expected_delta_pct", 0.0))
            prob = max(0.01, min(0.99, float(parsed.get("probability", 0.55))))
            conf = max(0.01, min(0.99, float(parsed.get("confidence", 0.55))))
        except (TypeError, ValueError):
            return None

        if direction == PredictionDirection.FLAT or abs(delta_pct) < 0.01:
            return None

        if direction == PredictionDirection.UP and delta_pct < 0:
            delta_pct = abs(delta_pct)
        elif direction == PredictionDirection.DOWN and delta_pct > 0:
            delta_pct = -abs(delta_pct)

        predicted_price = round(baseline_price * (1.0 + delta_pct / 100.0), 4)
        rationale_txt = str(parsed.get("rationale", "DeepSeek System 2 news assessment.")).strip()

        return Hypothesis.create(
            target_canonical_id=ctx.target_node.canonical_id,
            target_metric="price",
            direction=direction,
            predicted_delta_pct=round(delta_pct, 4),
            predicted_value=predicted_price,
            baseline_value=baseline_price,
            probability=round(prob, 4),
            confidence=round(conf, 4),
            horizon_seconds=horizon_seconds,
            issued_at=ctx.reference_time,
            rationale=(
                f"EN: DeepSeek System 2 ({self.model_name}): {rationale_txt} "
                f"DE: DeepSeek System 2 ({self.model_name})."
            ),
            metadata={
                "source": "deepseek_semantic_predictor",
                "model": self.model_name,
                "headlines_analyzed": len(headlines[:25]),
                "target_matched_headlines": matched_count,
            },
        )
