# File: src/pycognition/escalation/__init__.py
# Version: 1.4.2 | Release Date: 2026-11-30
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Public exports for multi-tier escalation policies, adaptive tuning, synthesis, and self-healing.
# DE: Öffentliche Exporte für Eskalations-Policies, adaptives Tuning, Synthese und Self-Healing.

from pycognition.escalation.adapter import (
    AdaptivePolicyTuner,
    PolicyAdaptationDecision,
)
from pycognition.escalation.deepseek_generator import (
    DEFAULT_DEEPSEEK_BASE_URL,
    DEFAULT_FAST_MODEL,
    DEFAULT_REASONING_MODEL,
    DeepSeekSkillGenerator,
)
from pycognition.escalation.healer import (
    SampleArgsProviderFn,
    SelfHealingOutcome,
    SkillSelfHealer,
)
from pycognition.escalation.policy import (
    EscalationAttemptRecord,
    EscalationBudget,
    EscalationPolicy,
    EscalationTier,
    TierStrategy,
)
from pycognition.escalation.synthesizer import (
    AdaptiveSkillSynthesizer,
    CodeGeneratorFn,
    SynthesisReport,
)

__all__ = [
    "AdaptivePolicyTuner",
    "AdaptiveSkillSynthesizer",
    "CodeGeneratorFn",
    "DEFAULT_DEEPSEEK_BASE_URL",
    "DEFAULT_FAST_MODEL",
    "DEFAULT_REASONING_MODEL",
    "DeepSeekSkillGenerator",
    "EscalationAttemptRecord",
    "EscalationBudget",
    "EscalationPolicy",
    "EscalationTier",
    "PolicyAdaptationDecision",
    "SampleArgsProviderFn",
    "SelfHealingOutcome",
    "SkillSelfHealer",
    "SynthesisReport",
    "TierStrategy",
]
