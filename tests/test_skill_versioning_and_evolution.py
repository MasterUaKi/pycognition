# File: tests/test_skill_versioning_and_evolution.py
# Version: 1.4.9 | Release Date: 2026-12-01
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Compact pytest suite for AST validation guards, VersionedSkillRegistry rollback, and SkillEvolutionEngine.
# DE: Kompakte Pytest-Suite für AST-Validierung, VersionedSkillRegistry-Rollback und SkillEvolutionEngine.

from __future__ import annotations

from pathlib import Path
import pytest

from pycognition.skill_evolution import MismatchObservation, SkillEvolutionEngine
from pycognition.skill_versioning import (
    VersionedSkillRegistry,
    compile_safe_skill,
    validate_skill_source,
)


def test_validate_skill_source_guards_against_invalid_and_unsafe_ast() -> None:
    """
    EN: Ensures non-string, empty, syntactically broken, or unsafe AST sources are rejected cleanly
        before compile() is ever called.
    DE: Stellt sicher, dass Nicht-Strings, leere Strings, Syntaxfehler und unsichere AST-Konstrukte
        sauber abgewiesen werden, bevor compile() aufgerufen wird.
    """
    invalid_inputs = [
        None,
        12345,
        {"code": "def run_system1(ctx): return ctx"},
        "",
        "   \n\t  ",
        "def run_system1(:\n    return 1",
        "import os\ndef run_system1(ctx):\n    return os.getcwd()",
        "from pathlib import Path\ndef run_system1(ctx):\n    return str(Path('.'))",
        "def run_system1(ctx):\n    return eval('1 + 1')",
        "def run_system1(ctx):\n    return ctx.__class__",
        "def wrong_entrypoint_name(ctx):\n    return 'HOLD'",
    ]

    for bad_source in invalid_inputs:
        res = validate_skill_source(bad_source, required_entrypoint="run_system1")
        assert res.ok is False
        assert len(res.errors) >= 1
        with pytest.raises(ValueError):
            compile_safe_skill(bad_source, required_entrypoint="run_system1")


def test_versioned_skill_registry_lifecycle_and_rollback(tmp_path: Path) -> None:
    """
    EN: Verifies candidate registration, activation, rollback to parent version, and disk persistence.
    DE: Prüft Kandidatenregistrierung, Aktivierung, Rollback auf Vorgängerversion und Persistenz.
    """
    reg_dir = tmp_path / "skill_registry"
    registry = VersionedSkillRegistry(reg_dir)

    code_v1 = (
        "def run_system1(ctx):\n"
        "    return 'BUY' if float(ctx.get('sentiment', 0.0)) >= 0.40 else 'HOLD'\n"
    )
    code_v2 = (
        "def run_system1(ctx):\n"
        "    return 'BUY' if float(ctx.get('sentiment', 0.0)) >= 0.85 else 'HOLD'\n"
    )

    rec_v1 = registry.register_candidate(
        skill_id="sentiment_gate",
        version="1.0.0",
        source_code=code_v1,
        retrospective_ref="retro_2026_11",
    )
    assert rec_v1.status == "candidate"
    assert registry.get_active("sentiment_gate") is None

    active_v1 = registry.activate("sentiment_gate", "1.0.0")
    assert active_v1.status == "active"
    fn_v1 = registry.load_active_callable("sentiment_gate")
    assert fn_v1({"sentiment": 0.50}) == "BUY"

    rec_v2 = registry.register_candidate(
        skill_id="sentiment_gate",
        version="1.1.0",
        source_code=code_v2,
    )
    assert rec_v2.parent_version == "1.0.0"
    registry.activate("sentiment_gate", "1.1.0")
    fn_v2 = registry.load_active_callable("sentiment_gate")
    assert fn_v2({"sentiment": 0.50}) == "HOLD"

    rolled = registry.rollback("sentiment_gate", reason="accuracy_drop_in_live_check")
    assert rolled.version == "1.0.0"
    assert rolled.status == "active"

    versions = {v.version: v.status for v in registry.list_versions("sentiment_gate")}
    assert versions == {"1.0.0": "active", "1.1.0": "rolled_back"}

    # Reload from disk to confirm state persistence.
    reloaded = VersionedSkillRegistry(reg_dir)
    fn_reloaded = reloaded.load_active_callable("sentiment_gate")
    assert fn_reloaded({"sentiment": 0.50}) == "BUY"


def test_skill_evolution_engine_discovers_dependencies_and_evolves(tmp_path: Path) -> None:
    """
    EN: Verifies System 2 error dependency discovery and synthesis of an AST-safe System 1 skill.
    DE: Prüft System-2-Abhängigkeitserkennung und Synthese eines AST-sicheren System-1-Skills.
    """
    registry = VersionedSkillRegistry(tmp_path / "evo_registry")
    engine = SkillEvolutionEngine(registry=registry, default_skill_id="sys1_market_policy")

    observations = [
        MismatchObservation(
            record_id="obs_1",
            subject_id="SAP.DE",
            predicted_direction="UP",
            actual_direction="DOWN",
            action_signal="BUY",
            predicted_delta_pct=0.9,
            actual_delta_pct=-1.5,
            calibrated_probability=0.68,
            matched_headlines_count=2,
            prev_sentiment_score=0.55,
            curr_sentiment_score=-0.35,
            used_fallback=True,
        ),
        MismatchObservation(
            record_id="obs_2",
            subject_id="SIE.DE",
            predicted_direction="UP",
            actual_direction="UP",
            action_signal="BUY",
            predicted_delta_pct=0.7,
            actual_delta_pct=1.1,
            calibrated_probability=0.71,
            matched_headlines_count=6,
            prev_sentiment_score=0.40,
            curr_sentiment_score=0.52,
            used_fallback=False,
        ),
    ]

    outcome = engine.evolve_skill(
        observations=observations,
        version="1.0.0",
        retrospective_ref="reconcile_2026_12_01",
    )

    pattern_ids = {d.pattern_id for d in outcome.dependencies}
    assert "low_headline_coverage" in pattern_ids
    assert "sentiment_shift_reversal" in pattern_ids
    assert "fallback_feed_instability" in pattern_ids
    assert outcome.activated is True
    assert outcome.candidate_accuracy == 1.0

    skill_fn = registry.load_active_callable("sys1_market_policy")
    assert skill_fn({"default_signal": "BUY", "matched_headlines_count": 1})["signal"] == "HOLD"
    assert (
        skill_fn(
            {
                "default_signal": "BUY",
                "matched_headlines_count": 5,
                "prev_sentiment_score": 0.55,
                "curr_sentiment_score": -0.35,
            }
        )["signal"]
        == "HOLD"
    )
    assert (
        skill_fn(
            {
                "default_signal": "BUY",
                "matched_headlines_count": 5,
                "prev_sentiment_score": 0.40,
                "curr_sentiment_score": 0.52,
                "used_fallback": False,
            }
        )["signal"]
        == "BUY"
    )


def test_skill_evolution_engine_blocks_regressive_candidate(tmp_path: Path) -> None:
    """
    EN: Ensures a candidate skill scoring worse than the active version is not activated.
    DE: Stellt sicher, dass ein schwächerer Kandidaten-Skill die aktive Version nicht verdrängt.
    """
    registry = VersionedSkillRegistry(tmp_path / "reg_guard")
    strong_code = (
        "def run_system1(ctx):\n"
        "    if int(ctx.get('matched_headlines_count', 0)) < 3:\n"
        "        return {'signal': 'HOLD'}\n"
        "    return {'signal': ctx.get('default_signal', 'HOLD')}\n"
    )
    registry.register_candidate(skill_id="guard_skill", version="1.0.0", source_code=strong_code)
    registry.activate("guard_skill", "1.0.0")

    engine = SkillEvolutionEngine(registry=registry, default_skill_id="guard_skill")
    obs = [
        MismatchObservation(
            record_id="m1",
            subject_id="NVDA.US",
            predicted_direction="UP",
            actual_direction="DOWN",
            action_signal="BUY",
            actual_delta_pct=-1.0,
            matched_headlines_count=1,
        )
    ]

    naive_bad_code = "def run_system1(ctx):\n    return {'signal': 'BUY'}\n"
    outcome = engine.evolve_skill(
        observations=obs,
        version="1.1.0",
        activate_if_improved=True,
        rollback_on_regression=True,
        custom_source_code=naive_bad_code,
    )

    assert outcome.baseline_accuracy == 1.0
    assert outcome.candidate_accuracy == 0.0
    assert outcome.activated is False
    active = registry.get_active("guard_skill")
    assert active is not None and active.version == "1.0.0"
