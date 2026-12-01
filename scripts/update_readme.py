# File: scripts/update_readme.py
# Version: 1.4.9 | Release Date: 2026-12-01
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Audits existing PyCognition README.md, updates outdated version references, and writes v1.4.9 docs & ecosystem links.
# DE: Prüft die bestehende PyCognition-README.md, aktualisiert Versionsangaben und ergänzt v1.4.9-Funktionen & Projekte.

from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import List, Tuple

LEGACY_HEADER = "## PyCognition v1.4.9 — Skill Versioning, Evolution & Calibration"
BLOCK_START = "<!-- PYCOGNITION_V149_START -->"
BLOCK_END = "<!-- PYCOGNITION_V149_END -->"


def audit_readme(content: str) -> List[str]:
    """
    EN: Inspects existing README.md text and returns human-readable audit findings.
    DE: Analysiert den bestehenden README.md-Text und gibt strukturierte Prüfhinweise zurück.
    """
    findings: List[str] = []
    old_versions = sorted(set(re.findall(r"\bv?1\.4\.[0-8]\b", content)))
    if old_versions:
        findings.append(f"Found older 1.4.x version references: {', '.join(old_versions)}")

    required_topics = [
        ("VersionedSkillRegistry", "pycognition.skill_versioning / VersionedSkillRegistry"),
        ("SkillEvolutionEngine", "pycognition.skill_evolution / SkillEvolutionEngine"),
        ("ProbabilityCalibrator", "pycognition.verification / ProbabilityCalibrator"),
        ("test_skill_versioning_and_evolution.py", "v1.4.9 versioning & evolution test suite"),
        ("wirtschaft-analyzer", "Wirtschaft Analyzer repository link"),
        ("grant-harvester", "GrandHarvester repository link"),
        ("academic-job-harvester", "AcademicJob repository link"),
    ]
    for needle, label in required_topics:
        if needle not in content:
            findings.append(f"Missing section/reference: {label}")

    if not findings:
        findings.append("README.md already contains all v1.4.9 markers; refreshing managed block.")
    return findings


def _upgrade_version_badges_and_headers(content: str) -> Tuple[str, int]:
    """
    EN: Updates version badges and top-level version headers from 1.4.0..1.4.8 to 1.4.9
        while leaving explicit changelog bullet lines intact.
    DE: Aktualisiert Versions-Badges und Hauptüberschriften von 1.4.0..1.4.8 auf 1.4.9,
        ohne Changelog-Einträge zu verändern.
    """
    replacements = 0
    updated_lines: List[str] = []
    for line in content.splitlines():
        stripped = line.lstrip()
        is_changelog_item = stripped.startswith(("- v1.4.", "* v1.4.", "- `v1.4.", "* `v1.4."))
        if not is_changelog_item:
            new_line, count = re.subn(r"(\bv?1\.4\.[0-8]\b)", lambda m: "v1.4.9" if m.group(0).startswith("v") else "1.4.9", line)
            replacements += count
            updated_lines.append(new_line)
        else:
            updated_lines.append(line)
    return "\n".join(updated_lines), replacements


def _strip_previous_managed_blocks(content: str) -> str:
    """
    EN: Removes previously generated v1.4.9 blocks (both marker-wrapped and legacy header) for idempotency.
    DE: Entfernt zuvor erzeugte v1.4.9-Blöcke für eine idempotente Aktualisierung.
    """
    text = content
    if BLOCK_START in text and BLOCK_END in text:
        before, rest = text.split(BLOCK_START, 1)
        _, after = rest.split(BLOCK_END, 1)
        text = f"{before.rstrip()}\n\n{after.lstrip()}".strip()

    legacy_idx = text.find(LEGACY_HEADER)
    if legacy_idx != -1:
        text = text[:legacy_idx].rstrip()

    return text.rstrip()


def _build_managed_v149_block() -> str:
    return "\n".join(
        [
            BLOCK_START,
            LEGACY_HEADER,
            "",
            "*Release date: `2026-12-01` | Framework version: `1.4.9` | Author: Oleh Riabtsev (`MasterUaKi`)*",
            "",
            "### 1. New Capabilities & Architecture Updates (`v1.4.9`)",
            "",
            "- **Versioned Skill Registry (`pycognition.skill_versioning`):** Registers System 1 skill candidates, enforces AST safety validation before `compile()` (`validate_skill_source`, `compile_safe_skill`), manages version lifecycles (`candidate` -> `active` -> `rolled_back`), verifies SHA-256 hashes, persists registry state on disk, and supports deterministic rollbacks (`VersionedSkillRegistry`).",
            "- **System 1 Skill Evolution (`pycognition.skill_evolution`):** Evaluates `MismatchObservation` records from retrospective System 2 checks, discovers recurring failure dependencies (`low_headline_coverage`, `sentiment_shift_reversal`, `fallback_feed_instability`), synthesizes updated System 1 policies, and blocks degraded candidates via regression gating (`SkillEvolutionEngine`).",
            "- **Verification & Probability Calibration (`pycognition.verification`):** Evaluates due bitemporal hypotheses against observed outcomes (`HypothesisEvaluator`) and calibrates overconfident confidence/probability estimates (`ProbabilityCalibrator`, `ClosedLoopOrchestrator`, `RootCauseAnalyzer`).",
            "- **Target-Aware Semantic Prediction (`pycognition.prediction`):** Prioritizes headlines matched to the target entity/ticker in `DeepSeekSemanticPredictor` prompts and guarantees zero network calls when `DEEPSEEK_API_KEY` is unset.",
            "",
            "### 2. Test Suites & Empirical Benchmark Results (`v1.4.9`)",
            "",
            "| Verification Layer | Suite / Pipeline | Verified Scope & Results (`2026-12-01`) |",
            "| :--- | :--- | :--- |",
            "| **Skill Versioning & Evolution** | `tests/test_skill_versioning_and_evolution.py` | 4/4 passing: AST safety guards, disk persistence, version rollback, dependency discovery, and regression blocking |",
            "| **Calibration & Semantic Predictor** | `tests/test_calibration_and_semantic.py` | 3/3 passing: overconfidence damping via `ProbabilityCalibrator`, offline API-key guard, and target-ticker headline ordering |",
            "| **Core Runtime & Memory** | `tests/unit/` (`llm_deliberator`, `meta_arbiter`, `procedural_runner`, `skill_registry`) | 29/29 passing with `asyncio_default_fixture_loop_scope = \"function\"` configured in `pyproject.toml` |",
            "| **Closed-Loop Portfolio Validation** | `wirtschaft-analyzer v0.3.6` (10 DAX & US equities) | Ingested 10 live quote feeds + 829 RSS headlines/cycle, reconciled 9 decisions (6 mismatches), synthesized & activated `sys1_market_signal_skill v1.1.0` |",
            "",
            "### 3. Ecosystem & Repositories Built on PyCognition",
            "",
            "- **PyCognition (Core Framework):** [`https://github.com/MasterUaKi/pycognition`](https://github.com/MasterUaKi/pycognition) — Neuro-symbolic cognitive runtime, bitemporal event graph, AST-guarded skill crystallization, versioning, and evolution engine.",
            "- **Wirtschaft Analyzer (`wirtschaft-analyzer`):** [`https://github.com/MasterUaKi/wirtschaft-analyzer`](https://github.com/MasterUaKi/wirtschaft-analyzer) — Modular closed-loop DAX & US stock forecasting pipeline (`v0.3.6`) with `reconcile_and_evolve()`, `BUY`/`SELL`/`HOLD` signal policy, monthly retrospectives, and daily `17 EUR` cumulative capital tracking.",
            "- **GrandHarvester (`grant-harvester`):** [`https://github.com/MasterUaKi/grant-harvester`](https://github.com/MasterUaKi/grant-harvester) — Automated grant discovery and harvesting workflows combining PyCognition capabilities with browser automation.",
            "- **AcademicJob (`academic-job-harvester`):** [`https://github.com/MasterUaKi/academic-job-harvester`](https://github.com/MasterUaKi/academic-job-harvester) — Academic job discovery, CV matching, cover-letter generation, and H1–H3 horizon digest workflows powered by PyCognition.",
            BLOCK_END,
            "",
        ]
    )


def update_readme(repo_root: Path, readme_rel: str = "README.md", dry_run: bool = False) -> Tuple[Path, List[str], int]:
    readme_path = repo_root / readme_rel
    existing_text = readme_path.read_text(encoding="utf-8") if readme_path.exists() else "# PyCognition\n"
    findings = audit_readme(existing_text)

    cleaned_base = _strip_previous_managed_blocks(existing_text)
    upgraded_base, version_updates = _upgrade_version_badges_and_headers(cleaned_base)
    updated_text = f"{upgraded_base}\n\n{_build_managed_v149_block()}"

    if not dry_run:
        readme_path.write_text(updated_text, encoding="utf-8")
    return readme_path, findings, version_updates


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Audit and update PyCognition README.md with v1.4.9 capabilities, benchmarks, and downstream repos."
    )
    parser.add_argument("--repo-root", default=".", help="Path to PyCognition repository root.")
    parser.add_argument("--readme", default="README.md", help="Relative path to README file.")
    parser.add_argument("--dry-run", action="store_true", help="Audit README without writing changes.")
    args = parser.parse_args()

    target, findings, ver_count = update_readme(
        Path(args.repo_root).resolve(),
        readme_rel=args.readme,
        dry_run=args.dry_run,
    )
    print(f"README target: {target} (dry_run={args.dry_run})")
    print(f"Version tags normalized to v1.4.9: {ver_count}")
    for item in findings:
        print(f"  - {item}")


if __name__ == "__main__":
    main()
