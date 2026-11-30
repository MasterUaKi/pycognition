# File: src/pycognition/prediction/predictor.py
# Version: 1.4.0 | Release Date: 2026-11-30
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition

from __future__ import annotations

import inspect
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional
from pydantic import BaseModel, Field

from pycognition.prediction.hypothesis import (
    EvidenceLink,
    Hypothesis,
    HypothesisStore,
    PredictionDirection,
)
from pycognition.temporal.graph import (
    EntityNode,
    StateTransitionEdge,
    TemporalEventGraph,
)


class PredictionContext(BaseModel):
    """Срез состояния целевой сущности и связанных событий из TemporalEventGraph."""
    target_node: EntityNode
    target_history: List[StateTransitionEdge] = Field(default_factory=list)
    related_nodes: List[EntityNode] = Field(default_factory=list)
    related_edges: List[StateTransitionEdge] = Field(default_factory=list)
    reference_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# Символическое правило Системы 1: принимает PredictionContext и горизонт,
# возвращает готовую Hypothesis или None (если нужна эскалация в Систему 2).
SymbolicRuleFn = Callable[[PredictionContext, int], Optional[Hypothesis]]

# Нейросетевой предиктор Системы 2: принимает PredictionContext и горизонт,
# возвращает готовую Hypothesis.
SemanticForecastFn = Callable[
    [PredictionContext, int],
    Awaitable[Optional[Hypothesis]] | Optional[Hypothesis],
]


class NeuroSymbolicPredictor:
    """
    Двухуровневый нейро-символический генератор гипотез поверх TemporalEventGraph.
    Сначала применяет детерминированные символические правила (Система 1),
    а при их недостаточности или высокой неопределённости делегирует синтез
    гипотезы семантической модели (Система 2) с сохранением доказательной базы.
    """

    def __init__(
        self,
        graph: TemporalEventGraph,
        hypothesis_store: Optional[HypothesisStore] = None,
        symbolic_rules: Optional[List[SymbolicRuleFn]] = None,
        semantic_forecaster: Optional[SemanticForecastFn] = None,
        min_symbolic_confidence: float = 0.75,
    ) -> None:
        self.graph = graph
        self.store = hypothesis_store or HypothesisStore(":memory:")
        self.symbolic_rules: List[SymbolicRuleFn] = symbolic_rules or []
        self.semantic_forecaster = semantic_forecaster
        self.min_symbolic_confidence = min_symbolic_confidence

    def register_symbolic_rule(self, rule_fn: SymbolicRuleFn) -> None:
        """Регистрирует детерминированное правило прогнозирования Системы 1."""
        self.symbolic_rules.append(rule_fn)

    def build_context(
        self,
        target_canonical_id: str,
        related_canonical_ids: Optional[List[str]] = None,
        history_limit: int = 20,
        reference_time: Optional[datetime] = None,
    ) -> PredictionContext:
        """Собирает срез узлов и переходов из TemporalEventGraph для целевой сущности."""
        node = self.graph.get_node(target_canonical_id)
        if node is None:
            raise ValueError(f"Entity '{target_canonical_id}' not found in TemporalEventGraph.")

        target_history = self.graph.get_history(target_canonical_id)[-history_limit:]
        rel_nodes: List[EntityNode] = []
        rel_edges: List[StateTransitionEdge] = []

        for rid in related_canonical_ids or []:
            rnode = self.graph.get_node(rid)
            if rnode is not None:
                rel_nodes.append(rnode)
                rel_edges.extend(self.graph.get_history(rid)[-history_limit:])

        return PredictionContext(
            target_node=node,
            target_history=target_history,
            related_nodes=rel_nodes,
            related_edges=rel_edges,
            reference_time=reference_time or datetime.now(timezone.utc),
        )

    @staticmethod
    def extract_default_evidence(ctx: PredictionContext, max_links: int = 5) -> List[EvidenceLink]:
        """Формирует базовый список доказательных ссылок из последних переходов графа."""
        links: List[EvidenceLink] = []
        combined = [*ctx.target_history[-max_links:], *ctx.related_edges[-max_links:]]
        combined.sort(key=lambda e: e.valid_time, reverse=True)

        for edge in combined[:max_links]:
            links.append(
                EvidenceLink(
                    canonical_id=edge.canonical_id,
                    edge_id=edge.edge_id,
                    source_id=edge.source_id,
                    summary=f"{edge.transition.value}: {edge.delta}",
                    weight=1.0,
                    observed_at=edge.valid_time,
                )
            )
        return links

    async def predict(
        self,
        target_canonical_id: str,
        horizon_seconds: int,
        related_canonical_ids: Optional[List[str]] = None,
        reference_time: Optional[datetime] = None,
        persist: bool = True,
    ) -> Optional[Hypothesis]:
        """Генерирует и при необходимости сохраняет проверяемую гипотезу на горизонт horizon_seconds."""
        ctx = self.build_context(
            target_canonical_id=target_canonical_id,
            related_canonical_ids=related_canonical_ids,
            reference_time=reference_time,
        )

        # Уровень 1: Символические правила Системы 1
        best_symbolic: Optional[Hypothesis] = None
        for rule in self.symbolic_rules:
            candidate = rule(ctx, horizon_seconds)
            if candidate is not None:
                if best_symbolic is None or candidate.confidence > best_symbolic.confidence:
                    best_symbolic = candidate

        if best_symbolic is not None and best_symbolic.confidence >= self.min_symbolic_confidence:
            if not best_symbolic.evidence:
                best_symbolic.evidence = self.extract_default_evidence(ctx)
            best_symbolic.metadata.setdefault("track", "SYSTEM_1_SYMBOLIC")
            if persist:
                self.store.save(best_symbolic)
            return best_symbolic

        # Уровень 2: Семантическое рассуждение Системы 2
        if self.semantic_forecaster is not None:
            forecast = self.semantic_forecaster(ctx, horizon_seconds)
            if inspect.isawaitable(forecast):
                forecast = await forecast

            if forecast is not None:
                if not forecast.evidence:
                    forecast.evidence = self.extract_default_evidence(ctx)
                forecast.metadata.setdefault("track", "SYSTEM_2_NEURAL")
                if persist:
                    self.store.save(forecast)
                return forecast

        if best_symbolic is not None:
            if not best_symbolic.evidence:
                best_symbolic.evidence = self.extract_default_evidence(ctx)
            best_symbolic.metadata.setdefault("track", "SYSTEM_1_FALLBACK")
            if persist:
                self.store.save(best_symbolic)
            return best_symbolic

        return None
