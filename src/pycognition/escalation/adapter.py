# File: src/pycognition/escalation/adapter.py
# Version: 1.4.2 | Release Date: 2026-11-30
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Adaptive escalation policy tuner adjusting tier temperatures and attempt budgets from failure telemetry.
# DE: Adaptiver Eskalations-Tuner zur Anpassung von Temperaturen und Versuchsbudgets aus Fehlertelemetrie.

from __future__ import annotations

from typing import List, Optional
from pydantic import BaseModel, Field

from pycognition.escalation.policy import (
    EscalationAttemptRecord,
    EscalationPolicy,
    TierStrategy,
)
from pycognition.skills.telemetry import SkillExecutionTelemetry


class PolicyAdaptationDecision(BaseModel):
    """
    EN: Auditable record of runtime adjustments applied to an EscalationPolicy.
    DE: Nachvollziehbare Protokollierung von Laufzeitanpassungen an einer EscalationPolicy.
    """
    adjusted: bool = False
    reason: str = ""
    prior_failures: int = 0
    corruption_ratio: float = 0.0
    max_temperature_applied: Optional[float] = None


class AdaptivePolicyTuner:
    """
    EN: Dynamically tunes EscalationPolicy parameters based on observed attempt failures
        and structural degradation telemetry before or during synthesis cycles.
    DE: Passt EscalationPolicy-Parameter dynamisch an beobachtete Fehlversuche und
        strukturelle Degradations-Telemetrie an.
    """

    def __init__(
        self,
        temperature_step: float = 0.1,
        max_temperature: float = 0.7,
        extra_attempts_on_degradation: int = 1,
    ) -> None:
        self.temperature_step = temperature_step
        self.max_temperature = max_temperature
        self.extra_attempts_on_degradation = extra_attempts_on_degradation

    def tune(
        self,
        policy: EscalationPolicy,
        recent_attempts: Optional[List[EscalationAttemptRecord]] = None,
        telemetry: Optional[SkillExecutionTelemetry] = None,
    ) -> PolicyAdaptationDecision:
        """
        EN: Mutates tier temperatures and attempt limits when prior attempts failed
            or telemetry indicates high structural corruption.
        DE: Passt Tier-Temperaturen und Versuchslimits an, wenn frühere Versuche
            fehlgeschlagen sind oder hohe strukturelle Korruption vorliegt.
        """
        attempts = recent_attempts or []
        failed_attempts = [a for a in attempts if not a.accepted]
        corruption = telemetry.corruption_ratio if telemetry is not None else 0.0

        if not failed_attempts and (telemetry is None or not telemetry.is_degraded):
            return PolicyAdaptationDecision(
                adjusted=False,
                reason="No prior failures or degradation detected; policy kept unchanged.",
                prior_failures=0,
                corruption_ratio=round(corruption, 4),
            )

        applied_temps: List[float] = []
        for tier in policy.tiers:
            if tier.strategy == TierStrategy.HEURISTIC_TEMPLATE:
                continue
            if len(failed_attempts) >= 1:
                next_temp = min(self.max_temperature, round(tier.temperature + self.temperature_step, 4))
                tier.temperature = next_temp
                applied_temps.append(next_temp)
            if telemetry is not None and telemetry.is_degraded and tier.strategy == TierStrategy.REASONING_LLM:
                tier.max_attempts = min(5, tier.max_attempts + self.extra_attempts_on_degradation)

        max_temp = max(applied_temps) if applied_temps else None
        return PolicyAdaptationDecision(
            adjusted=bool(applied_temps) or (telemetry is not None and telemetry.is_degraded),
            reason=(
                f"Tuned policy after {len(failed_attempts)} failed attempts "
                f"(corruption_ratio={corruption:.2%})."
            ),
            prior_failures=len(failed_attempts),
            corruption_ratio=round(corruption, 4),
            max_temperature_applied=max_temp,
        )
