# File: scripts/update_readme.py
# Version: 1.4.9 | Release Date: 2026-12-01
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Script to update PyCognition README.md with v1.4.9 features and downstream repositories.
# DE: Skript zur Aktualisierung der PyCognition-README.md um v1.4.9-Funktionen und Folgeprojekte.

from __future__ import annotations

import argparse
from pathlib import Path

SECTION_MARKER = "## PyCognition v1.4.9 — Skill Versioning, Evolution & Calibration"


def _build_v149_section() -> str:
    return "\n".join(
        [
            SECTION_MARKER,
            "",
            "*Release date: `2026-12-01` | Framework version: `1.4.9`*",
            "",
            "### Key Additions in v1.4.9",
            "",
            "- **Versioned Skill Registry (`pycognition.skill_versioning`):** Registers skill candidates, validates AST safety before compilation (`validate_skill_source`, `compile_safe_skill`), activates specific versions, persists state on disk, and supports deterministic rollbacks (`VersionedSkillRegistry`).",
            "- **System 1 Skill Evolution (`pycognition.skill_evolution`):** Analyzes `MismatchObservation` records across forecasts and outcomes, detects error patterns (such as low headline coverage, sentiment reversals, or fallback instability), synthesizes updated System 1 rules, and guards against regressions (`SkillEvolutionEngine`).",
            "- **Verification & Probability Calibration (`pycognition.verification`):** Evaluates due hypotheses against observed values (`HypothesisEvaluator`) and calibrates overconfident confidence/probability scores (`ProbabilityCalibrator`).",
            "- **Target-Aware Semantic Prediction (`pycognition.prediction`):** Prioritizes headlines matched to the target entity/ticker in `DeepSeekSemanticPredictor` prompts while safely skipping network calls when no API key is configured.",
            "",
            "### Projects Built on PyCognition",
            "",
            "- **PyCognition (Core Framework):** [`https://github.com/MasterUaKi/pycognition`](https://github.com/MasterUaKi/pycognition) — Neuro-symbolic runtime, bitemporal event graph, skill crystallization, versioning, and evolution engine.",
            "- **Wirtschaft Analyzer (`wirtschaft-analyzer`):** [`https://github.com/MasterUaKi/wirtschaft-analyzer`](https://github.com/MasterUaKi/wirtschaft-analyzer) — Closed-loop DAX and US equity forecasting pipeline with `reconcile_and_evolve()`, `BUY`/`SELL`/`HOLD` signal policy, monthly retrospectives, and cumulative EUR capital tracking.",
            "- **GrandHarvester (`grant-harvester`):** [`https://github.com/MasterUaKi/grant-harvester`](https://github.com/MasterUaKi/grant-harvester) — Automated grant discovery and harvesting pipeline using PyCognition capabilities and browser automation.",
            "- **AcademicJob (`academic-job-harvester`):** [`https://github.com/MasterUaKi/academic-job-harvester`](https://github.com/MasterUaKi/academic-job-harvester) — Academic job discovery, CV matching, cover-letter generation, and horizon digest workflows powered by PyCognition.",
            "",
        ]
    )


def _strip_existing_section(content: str) -> str:
    idx = content.find(SECTION_MARKER)
    if idx == -1:
        return content.rstrip()
    return content[:idx].rstrip()


def update_readme(repo_root: Path, readme_rel: str = "README.md") -> Path:
    readme_path = repo_root / readme_rel
    existing_text = readme_path.read_text(encoding="utf-8") if readme_path.exists() else "# PyCognition\n"
    base_text = _strip_existing_section(existing_text)
    updated_text = f"{base_text}\n\n{_build_v149_section()}"
    readme_path.write_text(updated_text, encoding="utf-8")
    return readme_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Update PyCognition README.md with v1.4.9 capabilities and downstream repositories."
    )
    parser.add_argument(
        "--repo-root",
        default=".",
        help="Path to the PyCognition repository root (default: current directory).",
    )
    parser.add_argument(
        "--readme",
        default="README.md",
        help="Relative path to README file inside repository (default: README.md).",
    )
    args = parser.parse_args()

    target = update_readme(Path(args.repo_root).resolve(), args.readme)
    print(f"Updated README: {target}")


if __name__ == "__main__":
    main()
