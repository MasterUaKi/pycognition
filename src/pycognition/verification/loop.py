# File: src/pycognition/verification/loop.py
# Version: 1.4.1 | Release Date: 2026-11-30
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Closed-loop orchestration connecting hypothesis prediction, verification, root-cause analysis, and healing hooks.
# DE: Geschlossene Orchestrierung aus Hypothesenprognose, Verifikation, Ursachenanalyse und Healing-Hooks.

from __future__ import annotations

import inspect
from datetime import datetime, timezone
from typing import Awaitable, Callable, List, Optional
from pydantic import BaseModel, Field

from pycognition.prediction.hypothesis import Hypothesis
from pycognition.prediction.predictor import NeuroSymbolicPredictor
from pycognition.temporal.graph import TemporalEventGraph
from pycognition.verification.evaluator import EvaluationSummary, HypothesisEvaluator
from pycognition.verification.root_cause import HealingDirective, RootCauseAnalyzer


HealingHookFn = Callable[[HealingDirective], Awaitable[None] | None]


class ClosedLoopCycleResult(BaseModel):
    """
    EN: Aggregated outcome of a single closed-loop prediction, verification, and self-healing cycle.
    DE: Aggregiertes Ergebnis eines geschlossenen Zyklus aus Prognose, Verifikation und Selbstheilung.
    """
    cycle_time: datetime
    generated_hypotheses: List[Hypothesis] = Field(default_factory=list)
    evaluation: EvaluationSummary
    directives: List[HealingDirective] = Field(default_factory=list)
    healed_count: int = 0


class ClosedLoopOrchestrator:
    """
    EN: Coordinates NeuroSymbolicPredictor, HypothesisEvaluator, RootCauseAnalyzer,
        and optional self-healing callbacks in a continuous feedback loop.
    DE: Koordiniert NeuroSymbolicPredictor, HypothesisEvaluator, RootCauseAnalyzer
        und optionale Healing-Callbacks in einer geschlossenen Rückkopplungsschleife.
    """

    def __init__(
        self,
        graph: TemporalEventGraph,
        predictor: NeuroSymbolicPredictor,
        evaluator: HypothesisEvaluator,
        root_cause_analyzer: Optional[RootCauseAnalyzer] = None,
        healing_hook: Optional[HealingHookFn] = None,
    ) -> None:
        self.graph = graph
        self.predictor = predictor
        self.evaluator = evaluator
        self.root_cause = root_cause_analyzer or RootCauseAnalyzer()
        self.healing_hook = healing_hook

    async def run_cycle(
        self,
        target_canonical_ids: List[str],
        horizon_seconds: int = 3600,
        related_canonical_ids: Optional[List[str]] = None,
        reference_time: Optional[datetime] = None,
        emit_new_hypotheses: bool = True,
    ) -> ClosedLoopCycleResult:
        """
        EN: Verifies due hypotheses, diagnoses discrepancies, triggers healing hooks,
            and optionally emits new hypotheses for tracked entities.
        DE: Verifiziert fällige Hypothesen, diagnostiziert Abweichungen, löst Healing-Hooks aus
            und erzeugt optional neue Hypothesen für verfolgte Entitäten.
        """
        now = reference_time or datetime.now(timezone.utc)
        summary = self.evaluator.evaluate_due(reference_time=now)
        directives: List[HealingDirective] = []
        healed_count = 0

        for rec in summary.records:
            hyp = self.predictor.store.get(rec.hypothesis_id)
            node = self.graph.get_node(rec.target_canonical_id)
            if hyp is None:
                continue
            directive = self.root_cause.diagnose(
                hypothesis=hyp,
                record=rec,
                node=node,
                reference_time=now,
            )
            directives.append(directive)

            if directive.action.value != "NO_ACTION" and self.healing_hook is not None:
                hook_res = self.healing_hook(directive)
                if inspect.isawaitable(hook_res):
                    await hook_res
                healed_count += 1

        created_hypotheses: List[Hypothesis] = []
        if emit_new_hypotheses:
            for cid in target_canonical_ids:
                hyp = await self.predictor.predict(
                    target_canonical_id=cid,
                    horizon_seconds=horizon_seconds,
                    related_canonical_ids=related_canonical_ids,
                    reference_time=now,
                    persist=True,
                )
                if hyp is not None:
                    created_hypotheses.append(hyp)

        return ClosedLoopCycleResult(
            cycle_time=now,
            generated_hypotheses=created_hypotheses,
            evaluation=summary,
            directives=directives,
            healed_count=healed_count,
        )
