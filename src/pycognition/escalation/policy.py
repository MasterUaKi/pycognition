# File: src/pycognition/escalation/policy.py
# Version: 1.4.0 | Release Date: 2026-11-30
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition

from __future__ import annotations

from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class TierStrategy(str, Enum):
    """Тип вычислительного движка на конкретной ступени эскалации."""
    HEURISTIC_TEMPLATE = "HEURISTIC_TEMPLATE"  # Tier 0: 0 токенов, структурные шаблоны
    FAST_LLM = "FAST_LLM"                      # Tier 1: быстрая модель (например, deepseek-chat / gpt-4o-mini)
    REASONING_LLM = "REASONING_LLM"            # Tier 2: глубокая модель рассуждений с передачей диагностики


class EscalationTier(BaseModel):
    """Конфигурация одной ступени синтеза и самовосстановления навыков."""
    name: str
    strategy: TierStrategy
    model_name: Optional[str] = None
    provider: Optional[str] = None
    max_attempts: int = Field(default=1, ge=1, le=5)
    temperature: float = Field(default=0.0, ge=0.0, le=1.0)
    timeout_sec: float = Field(default=30.0, gt=0.0)


class EscalationBudget(BaseModel):
    """Ограничители ресурсов на один цикл кристаллизации или самовосстановления."""
    max_total_attempts: int = Field(default=4, ge=1, le=12)
    max_total_tokens: int = Field(default=16000, ge=0)
    max_total_latency_ms: float = Field(default=90000.0, gt=0.0)


class EscalationAttemptRecord(BaseModel):
    """Аудируемая запись одной попытки синтеза на заданной ступени."""
    attempt_index: int
    tier_name: str
    strategy: TierStrategy
    model_name: Optional[str] = None
    accepted: bool = False
    failure_stage: Optional[str] = None
    diagnostic_feedback: str = ""
    latency_ms: float = 0.0
    tokens_used: int = 0


class EscalationPolicy(BaseModel):
    """Упорядоченная политика эскалации от дешёвых методов к reasoning-моделям."""
    policy_name: str = "default_three_tier_escalation"
    tiers: List[EscalationTier] = Field(default_factory=list)
    budget: EscalationBudget = Field(default_factory=EscalationBudget)

    @classmethod
    def default_policy(
        cls,
        fast_model: str = "deepseek-chat",
        reasoning_model: str = "deepseek-reasoner",
        provider: str = "deepseek",
    ) -> "EscalationPolicy":
        """Создаёт стандартную 3-ступенчатую политику эскалации."""
        return cls(
            policy_name="three_tier_neuro_symbolic_escalation",
            tiers=[
                EscalationTier(
                    name="tier0_structural_template",
                    strategy=TierStrategy.HEURISTIC_TEMPLATE,
                    max_attempts=1,
                    temperature=0.0,
                    timeout_sec=5.0,
                ),
                EscalationTier(
                    name="tier1_fast_synthesizer",
                    strategy=TierStrategy.FAST_LLM,
                    provider=provider,
                    model_name=fast_model,
                    max_attempts=2,
                    temperature=0.1,
                    timeout_sec=35.0,
                ),
                EscalationTier(
                    name="tier2_reasoning_architect",
                    strategy=TierStrategy.REASONING_LLM,
                    provider=provider,
                    model_name=reasoning_model,
                    max_attempts=1,
                    temperature=0.0,
                    timeout_sec=60.0,
                ),
            ],
        )
