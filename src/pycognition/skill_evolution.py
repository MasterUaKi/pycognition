# File: src/pycognition/skill_evolution.py
# Version: 1.4.9 | Release Date: 2026-12-01
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: System 2 discrepancy analyzer, dependency miner, and skill synthesizer targeting System 1 via VersionedSkillRegistry.
# DE: System-2-Abweichungsanalyzer, Dependency-Miner und Skill-Synthesizer für System 1 über VersionedSkillRegistry.

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from pydantic import BaseModel, Field

from pycognition.skill_versioning import (
    SkillVersionRecord,
    VersionedSkillRegistry,
    compile_safe_skill,
    validate_skill_source,
)


class MismatchObservation(BaseModel):
    """
    EN: Single forecast-vs-actual discrepancy episode used by System 2 to discover dependencies.
    DE: Einzelne Abweichung zwischen Prognose und Fakt für die Abhängigkeitsanalyse durch System 2.
    """

    record_id: str
    subject_id: str
    predicted_direction: str = "FLAT"
    actual_direction: str = "FLAT"
    action_signal: str = "HOLD"
    predicted_delta_pct: float = 0.0
    actual_delta_pct: float = 0.0
    calibrated_probability: float = 0.5
    matched_headlines_count: int = 0
    prev_sentiment_score: Optional[float] = None
    curr_sentiment_score: Optional[float] = None
    used_fallback: bool = False
    extra_context: Dict[str, Any] = Field(default_factory=dict)


class DiscoveredDependency(BaseModel):
    """
    EN: Structured error dependency mined across forecast-vs-actual discrepancies.
    DE: Strukturierte Fehlerabhängigkeit aus Abweichungen zwischen Prognose und Fakt.
    """

    pattern_id: str
    description: str
    support_count: int = 0
    mismatch_rate: float = 0.0
    sentiment_shift_threshold: float = 0.25
    min_headlines_threshold: int = 3
    block_fallback_signals: bool = False
    dampen_opposite_sentiment_shift: bool = True


class EvolutionSynthesisOutcome(BaseModel):
    """
    EN: Result of dependency discovery, System 1 code synthesis, validation, and registry update.
    DE: Ergebnis aus Abhängigkeitsanalyse, System-1-Code-Synthese, Validierung und Registry-Update.
    """

    skill_id: str
    version: str
    synthesized_at: str
    dependencies: List[DiscoveredDependency] = Field(default_factory=list)
    source_code: str
    baseline_accuracy: Optional[float] = None
    candidate_accuracy: Optional[float] = None
    activated: bool = False
    rolled_back_from: Optional[str] = None
    record: Optional[SkillVersionRecord] = None
    notes: List[str] = Field(default_factory=list)


def _infer_correct(obs: MismatchObservation) -> bool:
    pred = str(obs.predicted_direction or "FLAT").upper()
    act = str(obs.actual_direction or "FLAT").upper()
    if pred == "FLAT" and act == "FLAT":
        return True
    if pred == "UP" and obs.actual_delta_pct > 0.0:
        return True
    if pred == "DOWN" and obs.actual_delta_pct < 0.0:
        return True
    return pred == act


def _build_default_system1_skill_code(
    *,
    min_headlines: int,
    sentiment_shift_threshold: float,
    block_fallback: bool,
    dampen_shift: bool,
) -> str:
    """
    EN: Generates clean, AST-safe Python source defining `run_system1(ctx: dict) -> dict`.
    DE: Erzeugt sauberen, AST-sicheren Python-Quellcode mit `run_system1(ctx: dict) -> dict`.
    """
    block_fb_line = "    if block_fallback and bool(ctx.get('used_fallback', False)):\n        return {'signal': 'HOLD', 'reason': 'system1_skill_fallback_blocked'}\n" if block_fallback else ""
    shift_guard_code = ""
    if dampen_shift:
        shift_guard_code = (
            "    prev_s = ctx.get('prev_sentiment_score')\n"
            "    curr_s = ctx.get('curr_sentiment_score')\n"
            "    if prev_s is not None and curr_s is not None:\n"
            "        shift = float(curr_s) - float(prev_s)\n"
            "        if sig == 'BUY' and shift <= -shift_thr:\n"
            "            return {'signal': 'HOLD', 'reason': 'system1_skill_bearish_sentiment_reversal'}\n"
            "        if sig == 'SELL' and shift >= shift_thr:\n"
            "            return {'signal': 'HOLD', 'reason': 'system1_skill_bullish_sentiment_reversal'}\n"
        )

    return (
        "def run_system1(ctx):\n"
        f"    min_hl = {int(min_headlines)}\n"
        f"    shift_thr = {float(sentiment_shift_threshold):.4f}\n"
        f"    block_fallback = {bool(block_fallback)}\n"
        "    sig = str(ctx.get('default_signal') or 'HOLD').upper()\n"
        "    hl = int(ctx.get('matched_headlines_count') or 0)\n"
        "    if hl < min_hl:\n"
        "        return {'signal': 'HOLD', 'reason': 'system1_skill_low_headlines'}\n"
        f"{block_fb_line}"
        f"{shift_guard_code}"
        "    return {'signal': sig, 'reason': 'system1_skill_confirmed'}\n"
    )


class SkillEvolutionEngine:
    """
    EN: Discovers error dependencies from forecast-vs-actual mismatches, synthesizes
        System 1 skills, evaluates them against observed episodes, and registers versions
        in VersionedSkillRegistry with rollback support.
    DE: Erkennt Fehlerabhängigkeiten aus Prognose-Fakt-Abweichungen, synthetisiert
        System-1-Skills, prüft sie an Beobachtungen und verwaltet Versionen im
        VersionedSkillRegistry inkl. Rollback.
    """

    def __init__(
        self,
        registry: VersionedSkillRegistry,
        default_skill_id: str = "sys1_evolved_policy",
    ) -> None:
        self.registry = registry
        self.default_skill_id = default_skill_id

    def discover_dependencies(
        self,
        observations: List[MismatchObservation],
    ) -> List[DiscoveredDependency]:
        """
        EN: Mines recurring failure patterns across discrepancy observations.
        DE: Ermittelt wiederkehrende Fehlermuster über Abweichungsbeobachtungen.
        """
        if not observations:
            return []

        mismatches = [o for o in observations if not _infer_correct(o)]
        total = len(observations)
        disc: List[DiscoveredDependency] = []

        low_hl_mismatches = [o for o in mismatches if int(o.matched_headlines_count or 0) < 3]
        if len(low_hl_mismatches) >= 1:
            disc.append(
                DiscoveredDependency(
                    pattern_id="low_headline_coverage",
                    description=(
                        "EN: Mismatches occur when matched headlines are scarce (<3). "
                        "DE: Abweichungen treten bei wenigen passenden Schlagzeilen (<3) auf."
                    ),
                    support_count=len(low_hl_mismatches),
                    mismatch_rate=round(len(low_hl_mismatches) / total, 4),
                    min_headlines_threshold=3,
                )
            )

        reversal_mismatches: List[MismatchObservation] = []
        for o in mismatches:
            if o.prev_sentiment_score is not None and o.curr_sentiment_score is not None:
                shift = float(o.curr_sentiment_score) - float(o.prev_sentiment_score)
                if (str(o.action_signal).upper() == "BUY" and shift <= -0.25) or (
                    str(o.action_signal).upper() == "SELL" and shift >= 0.25
                ):
                    reversal_mismatches.append(o)
        if len(reversal_mismatches) >= 1:
            disc.append(
                DiscoveredDependency(
                    pattern_id="sentiment_shift_reversal",
                    description=(
                        "EN: Opposing sentiment shift between prior and current observation invalidated signal. "
                        "DE: Gegenläufiger Sentiment-Wechsel zwischen vorheriger und aktueller Beobachtung."
                    ),
                    support_count=len(reversal_mismatches),
                    mismatch_rate=round(len(reversal_mismatches) / total, 4),
                    sentiment_shift_threshold=0.25,
                    dampen_opposite_sentiment_shift=True,
                )
            )

        fb_mismatches = [o for o in mismatches if bool(o.used_fallback)]
        if len(fb_mismatches) >= 1:
            disc.append(
                DiscoveredDependency(
                    pattern_id="fallback_feed_instability",
                    description=(
                        "EN: Errors concentrated in fallback-assisted observations; gate fallback signals on HOLD. "
                        "DE: Fehler gehäuft bei Fallback-Daten; Fallback-Signale auf HOLD setzen."
                    ),
                    support_count=len(fb_mismatches),
                    mismatch_rate=round(len(fb_mismatches) / total, 4),
                    block_fallback_signals=True,
                )
            )

        if not disc and mismatches:
            disc.append(
                DiscoveredDependency(
                    pattern_id="general_directional_noise",
                    description=(
                        "EN: General directional mismatches observed; enforce minimum headline gating and shift check. "
                        "DE: Allgemeine Richtungsabweichungen; Mindest-Schlagzeilen und Sentiment-Shift prüfen."
                    ),
                    support_count=len(mismatches),
                    mismatch_rate=round(len(mismatches) / total, 4),
                )
            )

        return disc

    def _evaluate_skill_on_observations(
        self,
        fn: Any,
        observations: List[MismatchObservation],
    ) -> Optional[float]:
        """
        EN: Measures how often a skill holds or reverses bad signals vs keeping good ones.
        DE: Bewertet das Verhalten eines Skills auf Beobachtungen (Vermeidung falscher Signale).
        """
        if not observations:
            return None
        good_decisions = 0
        for obs in observations:
            was_correct = _infer_correct(obs)
            ctx = {
                "subject_id": obs.subject_id,
                "default_signal": str(obs.action_signal or "HOLD").upper(),
                "matched_headlines_count": int(obs.matched_headlines_count or 0),
                "prev_sentiment_score": obs.prev_sentiment_score,
                "curr_sentiment_score": obs.curr_sentiment_score,
                "used_fallback": bool(obs.used_fallback),
                "predicted_delta_pct": float(obs.predicted_delta_pct or 0.0),
                "actual_delta_pct": float(obs.actual_delta_pct or 0.0),
            }
            out = fn(ctx)
            emitted = str(out.get("signal") if isinstance(out, dict) else out).upper()
            if was_correct:
                if emitted == str(obs.action_signal or "HOLD").upper():
                    good_decisions += 1
            else:
                if emitted == "HOLD":
                    good_decisions += 1
        return round(good_decisions / len(observations), 4)

    def evolve_skill(
        self,
        *,
        observations: List[MismatchObservation],
        version: str,
        skill_id: Optional[str] = None,
        activate_if_improved: bool = True,
        rollback_on_regression: bool = True,
        retrospective_ref: Optional[str] = None,
        custom_source_code: Optional[str] = None,
    ) -> EvolutionSynthesisOutcome:
        """
        EN: Discovers dependencies, synthesizes or validates a System 1 skill, tests it on
            `observations`, registers it in VersionedSkillRegistry, and activates or rolls back.
        DE: Erkennt Abhängigkeiten, synthetisiert oder prüft einen System-1-Skill, testet ihn
            an `observations`, registriert ihn im Registry und aktiviert oder rollt zurück.
        """
        sid = skill_id or self.default_skill_id
        deps = self.discover_dependencies(observations)

        min_hl = max([3] + [d.min_headlines_threshold for d in deps])
        shift_thr = min([0.25] + [d.sentiment_shift_threshold for d in deps])
        block_fb = any(d.block_fallback_signals for d in deps)
        dampen_shift = any(d.dampen_opposite_sentiment_shift for d in deps)

        code = custom_source_code or _build_default_system1_skill_code(
            min_headlines=min_hl,
            sentiment_shift_threshold=shift_thr,
            block_fallback=block_fb,
            dampen_shift=dampen_shift,
        )

        validation = validate_skill_source(code, required_entrypoint="run_system1")
        if not validation.ok:
            raise ValueError("; ".join(validation.errors) or "Synthesized skill failed AST check")

        candidate_fn = compile_safe_skill(code, required_entrypoint="run_system1", filename=f"<evolved:{sid}:{version}>")

        baseline_acc: Optional[float] = None
        active_rec = self.registry.get_active(sid)
        if active_rec is not None:
            try:
                active_fn = self.registry.load_active_callable(sid)
                baseline_acc = self._evaluate_skill_on_observations(active_fn, observations)
            except Exception:
                baseline_acc = None

        candidate_acc = self._evaluate_skill_on_observations(candidate_fn, observations)

        notes: List[str] = [
            f"EN: Discovered {len(deps)} dependency pattern(s) across {len(observations)} observation(s). "
            f"DE: {len(deps)} Abhängigkeitsmuster über {len(observations)} Beobachtung(en) erkannt."
        ]

        record = self.registry.register_candidate(
            skill_id=sid,
            version=version,
            source_code=code,
            entrypoint="run_system1",
            retrospective_ref=retrospective_ref,
            notes=" | ".join(notes),
        )

        activated = False
        rolled_back_from: Optional[str] = None

        should_activate = activate_if_improved
        if should_activate and baseline_acc is not None and candidate_acc is not None:
            if candidate_acc < baseline_acc and rollback_on_regression:
                should_activate = False
                notes.append(
                    f"EN: Candidate score ({candidate_acc:.4f}) below active ({baseline_acc:.4f}); keeping prior active skill. "
                    f"DE: Kandidaten-Score ({candidate_acc:.4f}) unter aktivem Skill ({baseline_acc:.4f}); vorherige Version bleibt aktiv."
                )

        if should_activate:
            prior_active = self.registry.get_active(sid)
            record = self.registry.activate(sid, version)
            activated = True
            if prior_active is not None and prior_active.version != version:
                rolled_back_from = prior_active.version

        return EvolutionSynthesisOutcome(
            skill_id=sid,
            version=version,
            synthesized_at=datetime.now(timezone.utc).isoformat(),
            dependencies=deps,
            source_code=code,
            baseline_accuracy=baseline_acc,
            candidate_accuracy=candidate_acc,
            activated=activated,
            rolled_back_from=rolled_back_from,
            record=record,
            notes=notes,
        )
