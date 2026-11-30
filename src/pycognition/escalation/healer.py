# File: src/pycognition/escalation/healer.py
# Version: 1.4.2 | Release Date: 2026-11-30
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Self-healing coordinator bridging verification HealingDirectives with AdaptiveSkillSynthesizer.
# DE: Self-Healing-Koordinator zur Verknüpfung von HealingDirectives mit dem AdaptiveSkillSynthesizer.

from __future__ import annotations

import inspect
from typing import Any, Awaitable, Callable, List, Optional, Tuple
from pydantic import BaseModel

from pycognition.escalation.adapter import AdaptivePolicyTuner, PolicyAdaptationDecision
from pycognition.escalation.synthesizer import AdaptiveSkillSynthesizer, SynthesisReport
from pycognition.skills.capability import SkillCapability
from pycognition.verification.root_cause import HealingActionType, HealingDirective


# Callback resolving sample input args for a target entity/source:
# (directive) -> Optional[Tuple[Any, ...]]
SampleArgsProviderFn = Callable[
    [HealingDirective],
    Awaitable[Optional[Tuple[Any, ...]]] | Optional[Tuple[Any, ...]],
]


class SelfHealingOutcome(BaseModel):
    """
    EN: Result of executing a self-healing response for a single HealingDirective.
    DE: Ergebnis der Selbstheilungsausführung für eine einzelne HealingDirective.
    """
    directive: HealingDirective
    triggered: bool
    adaptation: Optional[PolicyAdaptationDecision] = None
    synthesis: Optional[SynthesisReport] = None
    message: str = ""


class SkillSelfHealer:
    """
    EN: Translates RootCauseAnalyzer HealingDirectives into adaptive policy tuning
        and autonomous System 2 skill synthesis/refactoring.
    DE: Übersetzt HealingDirectives der RootCauseAnalyzer-Komponente in adaptive
        Policy-Anpassung und autonome System-2-Skill-Synthese/-Überarbeitung.
    """

    def __init__(
        self,
        synthesizer: AdaptiveSkillSynthesizer,
        capability_factory: Callable[[HealingDirective], SkillCapability],
        sample_args_provider: SampleArgsProviderFn,
        policy_tuner: Optional[AdaptivePolicyTuner] = None,
        task_builder: Optional[Callable[[HealingDirective], str]] = None,
    ) -> None:
        self.synthesizer = synthesizer
        self.capability_factory = capability_factory
        self.sample_args_provider = sample_args_provider
        self.tuner = policy_tuner or AdaptivePolicyTuner()
        self.task_builder = task_builder or self._default_task_builder
        self._prior_failures: List[Any] = []

    @staticmethod
    def _default_task_builder(directive: HealingDirective) -> str:
        return (
            f"Repair or synthesize deterministic extraction/processing skill for entity "
            f"'{directive.target_canonical_id}' (source={directive.recommended_source_id}). "
            f"Root cause: {directive.cause.value}. Rationale: {directive.rationale}"
        )

    async def handle_directive(self, directive: HealingDirective) -> SelfHealingOutcome:
        """
        EN: Evaluates a HealingDirective and runs adaptive synthesis when requested.
        DE: Bewertet eine HealingDirective und startet bei Bedarf adaptive Synthese.
        """
        if directive.action != HealingActionType.TRIGGER_SKILL_SYNTHESIS:
            return SelfHealingOutcome(
                directive=directive,
                triggered=False,
                message=f"Action {directive.action.value} does not trigger skill synthesis.",
            )

        adaptation = self.tuner.tune(
            policy=self.synthesizer.policy,
            recent_attempts=self._prior_failures[-6:],
        )

        args_out = self.sample_args_provider(directive)
        if inspect.isawaitable(args_out):
            sample_args = await args_out
        else:
            sample_args = args_out

        if not sample_args:
            return SelfHealingOutcome(
                directive=directive,
                triggered=False,
                adaptation=adaptation,
                message="No sample input arguments available for skill synthesis.",
            )

        capability = self.capability_factory(directive)
        task_desc = self.task_builder(directive)
        target_uri = directive.recommended_source_id or f"entity://{directive.target_canonical_id}"

        report = await self.synthesizer.synthesize_and_crystallize(
            task_description=task_desc,
            capability=capability,
            sample_args=sample_args,
            target_uri=target_uri,
        )

        for att in report.attempts:
            if not att.accepted:
                self._prior_failures.append(att)

        return SelfHealingOutcome(
            directive=directive,
            triggered=True,
            adaptation=adaptation,
            synthesis=report,
            message=(
                f"Synthesis {'succeeded' if report.succeeded else 'failed'} "
                f"after {report.total_attempts} attempt(s)."
            ),
        )
