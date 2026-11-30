# File: src/pycognition/escalation/synthesizer.py
# Version: 1.4.0 | Release Date: 2026-11-30
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition

from __future__ import annotations

import inspect
import re
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple
from pydantic import BaseModel, Field

from pycognition.escalation.policy import (
    EscalationAttemptRecord,
    EscalationPolicy,
    EscalationTier,
    TierStrategy,
)
from pycognition.skills.capability import SkillCapability
from pycognition.skills.crystallizer import CrystallizationResult, SkillCrystallizer


# Сигнатура коллбэка генерации кода для конкретной ступени:
# (tier, prompt, sample_payload_preview, prior_diagnostics) -> (python_code, tokens_used)
CodeGeneratorFn = Callable[
    [EscalationTier, str, str, List[str]],
    Awaitable[Tuple[str, int]] | Tuple[str, int],
]


class SynthesisReport(BaseModel):
    """Полный научный и инженерный отчёт о цикле адаптивного синтеза навыка."""
    skill_name: str
    target_uri: str
    succeeded: bool
    winning_tier: Optional[str] = None
    persisted_path: Optional[str] = None
    final_code: Optional[str] = None
    total_attempts: int = 0
    total_tokens_used: int = 0
    total_latency_ms: float = 0.0
    attempts: List[EscalationAttemptRecord] = Field(default_factory=list)
    crystallization: Optional[CrystallizationResult] = None


class AdaptiveSkillSynthesizer:
    """
    Оркестратор многоступенчатого синтеза и самовосстановления навыков Системы 1.
    Последовательно применяет ступени EscalationPolicy, проверяет каждый кандидат
    через SkillCrystallizer (ASTSafetyAuditor -> SkillSandbox -> TelemetryEvaluator)
    и передаёт структурированную диагностику ошибок на следующую ступень при сбое.
    """

    def __init__(
        self,
        crystallizer: SkillCrystallizer,
        policy: Optional[EscalationPolicy] = None,
        generators: Optional[Dict[TierStrategy, CodeGeneratorFn]] = None,
    ) -> None:
        self.crystallizer = crystallizer
        self.policy = policy or EscalationPolicy.default_policy()
        self.generators: Dict[TierStrategy, CodeGeneratorFn] = generators or {}

    def register_generator(self, strategy: TierStrategy, generator_fn: CodeGeneratorFn) -> None:
        """Регистрирует генератор кода для заданной стратегии ступени."""
        self.generators[strategy] = generator_fn

    @staticmethod
    def extract_python_block(raw_response: str) -> str:
        """Извлекает чистый Python-код из ответа LLM, удаляя markdown-разметку."""
        text = raw_response.strip()
        fenced = re.search(r"```(?:python)?\s*\n(.*?)```", text, re.DOTALL | re.IGNORECASE)
        if fenced:
            return fenced.group(1).strip()
        return text

    @staticmethod
    def build_synthesis_prompt(
        task_description: str,
        capability: SkillCapability,
        target_uri: str,
        sample_preview: str,
        prior_diagnostics: List[str],
    ) -> str:
        """Формирует строгий промпт для синтеза или рефакторинга процедурного навыка."""
        allowed_mods = ", ".join(sorted(capability.allowed_modules))
        base = (
            f"Synthesize a deterministic Python 3.11+ function `{capability.required_entrypoint}` "
            f"for target source `{target_uri}`.\n"
            f"Task specification: {task_description}\n"
            f"Allowed imports ONLY: [{allowed_mods}].\n"
            f"Forbidden: eval, exec, compile, open, os, sys, subprocess, network libraries.\n"
            f"Return ONLY valid Python code defining `def {capability.required_entrypoint}(...) -> list[dict]`.\n\n"
            f"Sample input snippet:\n{sample_preview[:3500]}\n"
        )
        if prior_diagnostics:
            diag_block = "\n---\n".join(prior_diagnostics[-3:])
            base += (
                "\nCRITICAL: Previous synthesis attempts FAILED verification. "
                "Fix all root causes listed in the diagnostic trace below:\n"
                f"{diag_block}\n"
            )
        return base

    async def synthesize_and_crystallize(
        self,
        task_description: str,
        capability: SkillCapability,
        sample_args: Tuple[Any, ...],
        target_uri: str = "sandbox://target",
        baseline_valid_count: int = 0,
        max_allowed_corruption: float = 0.20,
    ) -> SynthesisReport:
        """Запускает многоступенчатый цикл синтеза с контролем бюджета и диагностикой отказов."""
        report = SynthesisReport(
            skill_name=capability.skill_name,
            target_uri=target_uri,
            succeeded=False,
        )

        sample_preview = repr(sample_args[0]) if sample_args else ""
        prior_diagnostics: List[str] = []
        attempt_counter = 0

        for tier in self.policy.tiers:
            generator = self.generators.get(tier.strategy)
            if generator is None:
                continue

            for _ in range(tier.max_attempts):
                if attempt_counter >= self.policy.budget.max_total_attempts:
                    return report
                if report.total_tokens_used >= self.policy.budget.max_total_tokens:
                    return report
                if report.total_latency_ms >= self.policy.budget.max_total_latency_ms:
                    return report

                attempt_counter += 1
                t0 = time.perf_counter()

                prompt = self.build_synthesis_prompt(
                    task_description=task_description,
                    capability=capability,
                    target_uri=target_uri,
                    sample_preview=sample_preview,
                    prior_diagnostics=prior_diagnostics,
                )

                try:
                    gen_out = generator(tier, prompt, sample_preview, list(prior_diagnostics))
                    if inspect.isawaitable(gen_out):
                        raw_code, tokens_used = await gen_out
                    else:
                        raw_code, tokens_used = gen_out
                except Exception as exc:
                    latency_ms = (time.perf_counter() - t0) * 1000.0
                    diag = f"Generator exception on {tier.name}: {type(exc).__name__}: {exc}"
                    prior_diagnostics.append(diag)
                    report.total_attempts = attempt_counter
                    report.total_latency_ms += latency_ms
                    report.attempts.append(
                        EscalationAttemptRecord(
                            attempt_index=attempt_counter,
                            tier_name=tier.name,
                            strategy=tier.strategy,
                            model_name=tier.model_name,
                            accepted=False,
                            failure_stage="GENERATOR_ERROR",
                            diagnostic_feedback=diag,
                            latency_ms=latency_ms,
                            tokens_used=0,
                        )
                    )
                    continue

                clean_code = self.extract_python_block(raw_code)
                cryst_result = self.crystallizer.crystallize(
                    source_code=clean_code,
                    capability=capability,
                    sample_args=sample_args,
                    target_uri=target_uri,
                    baseline_valid_count=baseline_valid_count,
                    max_allowed_corruption=max_allowed_corruption,
                    source_label=f"AdaptiveEscalation:{tier.name}",
                )

                latency_ms = (time.perf_counter() - t0) * 1000.0
                report.total_attempts = attempt_counter
                report.total_tokens_used += int(tokens_used)
                report.total_latency_ms += latency_ms

                if cryst_result.accepted:
                    report.succeeded = True
                    report.winning_tier = tier.name
                    report.persisted_path = cryst_result.persisted_path
                    report.final_code = clean_code
                    report.crystallization = cryst_result
                    report.attempts.append(
                        EscalationAttemptRecord(
                            attempt_index=attempt_counter,
                            tier_name=tier.name,
                            strategy=tier.strategy,
                            model_name=tier.model_name,
                            accepted=True,
                            latency_ms=latency_ms,
                            tokens_used=int(tokens_used),
                        )
                    )
                    return report

                diag_msg = cryst_result.reason
                if cryst_result.telemetry is not None:
                    diag_msg += "\n" + cryst_result.telemetry.to_diagnostic_prompt()

                prior_diagnostics.append(diag_msg)
                report.crystallization = cryst_result
                report.attempts.append(
                    EscalationAttemptRecord(
                        attempt_index=attempt_counter,
                        tier_name=tier.name,
                        strategy=tier.strategy,
                        model_name=tier.model_name,
                        accepted=False,
                        failure_stage="CRYSTALLIZATION_GATE",
                        diagnostic_feedback=diag_msg,
                        latency_ms=latency_ms,
                        tokens_used=int(tokens_used),
                    )
                )

        return report
