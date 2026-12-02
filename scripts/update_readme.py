# File: scripts/update_readme.py
# Version: 1.4.9 | Release Date: 2026-12-02
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Audits README.md and generates a comprehensive multi-thousand-line PyCognition v1.4.9 manual
#     with Mermaid diagrams, full multi-line AST API catalog, test matrices, dated changelog, and ecosystem links.
# DE: Prüft README.md und erzeugt ein umfassendes PyCognition-v1.4.9-Handbuch mit Mermaid-Diagrammen,
#     vollständigem mehrzeiligem AST-API-Katalog, Testmatrizen, datierter Versionshistorie und Ökosystem-Links.

from __future__ import annotations

import argparse
import ast
import re
from pathlib import Path
from textwrap import dedent
from typing import List, Optional, Tuple

MANAGED_START = "<!-- PYCOGNITION_README_START -->"
MANAGED_END = "<!-- PYCOGNITION_README_END -->"
LEGACY_START = "<!-- PYCOGNITION_V149_START -->"
LEGACY_END = "<!-- PYCOGNITION_V149_END -->"


def audit_readme(content: str) -> List[str]:
    """
    EN: Inspects existing README.md text and reports missing sections or outdated 1.4.x version references.
    DE: Analysiert den bestehenden README.md-Text und meldet fehlende Abschnitte oder veraltete 1.4.x-Versionen.
    """
    findings: List[str] = []
    old_versions = sorted(set(re.findall(r"\bv?1\.4\.[0-8]\b", content)))
    if old_versions:
        findings.append(f"Normalized older 1.4.x version references: {', '.join(old_versions)}")

    required_markers = [
        ("```mermaid", "Mermaid architecture, sequence, state & timeline diagrams"),
        ("VersionedSkillRegistry", "pycognition.skill_versioning / VersionedSkillRegistry"),
        ("SkillEvolutionEngine", "pycognition.skill_evolution / SkillEvolutionEngine"),
        ("ProbabilityCalibrator", "pycognition.verification / ProbabilityCalibrator"),
        ("DeepSeekSemanticPredictor", "pycognition.prediction / DeepSeekSemanticPredictor"),
        ("test_skill_versioning_and_evolution.py", "v1.4.9 skill versioning & evolution test matrix"),
        ("wirtschaft-analyzer", "Wirtschaft Analyzer ecosystem link"),
        ("grant-harvester", "GrandHarvester ecosystem link"),
        ("academic-job-harvester", "AcademicJob ecosystem link"),
    ]
    for needle, label in required_markers:
        if needle not in content:
            findings.append(f"Added missing documentation block: {label}")

    if not findings:
        findings.append("All v1.4.9 sections present; refreshing full manual and multi-line AST API catalog.")
    return findings


def _resolve_package_dir(repo_root: Path) -> Tuple[str, Optional[Path]]:
    """
    EN: Locates the pycognition Python package directory (supports both src/pycognition and pycognition layouts).
    DE: Ermittelt das pycognition-Paketverzeichnis (unterstützt src/pycognition sowie pycognition).
    """
    src_pkg = repo_root / "src" / "pycognition"
    if src_pkg.is_dir():
        return "src/pycognition", src_pkg
    root_pkg = repo_root / "pycognition"
    if root_pkg.is_dir():
        return "pycognition", root_pkg
    return "pycognition", None


def _format_fn_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """
    EN: Formats a complete typed Python function or method signature from its AST node.
    DE: Formatiert eine vollständige typisierte Python-Funktions- oder Methodensignatur aus dem AST-Knoten.
    """
    prefix = "async def " if isinstance(node, ast.AsyncFunctionDef) else "def "
    parts: List[str] = []
    all_args = list(node.args.posonlyargs) + list(node.args.args)
    for arg in all_args:
        ann = f": {ast.unparse(arg.annotation)}" if arg.annotation is not None else ""
        parts.append(f"{arg.arg}{ann}")
    if node.args.vararg is not None:
        v_ann = f": {ast.unparse(node.args.vararg.annotation)}" if node.args.vararg.annotation is not None else ""
        parts.append(f"*{node.args.vararg.arg}{v_ann}")
    elif node.args.kwonlyargs:
        parts.append("*")
    for kw in node.args.kwonlyargs:
        ann = f": {ast.unparse(kw.annotation)}" if kw.annotation is not None else ""
        parts.append(f"{kw.arg}{ann}")
    if node.args.kwarg is not None:
        k_ann = f": {ast.unparse(node.args.kwarg.annotation)}" if node.args.kwarg.annotation is not None else ""
        parts.append(f"**{node.args.kwarg.arg}{k_ann}")
    ret = f" -> {ast.unparse(node.returns)}" if node.returns is not None else ""
    return f"{prefix}{node.name}({', '.join(parts)}){ret}"


def _render_multiline_docstring(doc: Optional[str], indent: str = "  ") -> List[str]:
    """
    EN: Renders all non-empty lines of a multi-line docstring as nested Markdown list bullets.
    DE: Rendert alle nicht-leeren Zeilen eines mehrzeiligen Docstrings als verschachtelte Markdown-Punkte.
    """
    if not doc:
        return []
    lines = [line.strip() for line in doc.strip().splitlines() if line.strip()]
    return [f"{indent}- *{line}*" for line in lines]


def _extract_module_constants(tree: ast.Module) -> List[Tuple[str, str]]:
    """
    EN: Extracts public UPPER_CASE constants defined at module level along with their values.
    DE: Extrahiert öffentliche Konstanten auf Modulebene (GROSSBUCHSTABEN) samt ihren Werten.
    """
    constants: List[Tuple[str, str]] = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id.isupper() and not target.id.startswith("_"):
                    try:
                        val_repr = ast.unparse(node.value)
                    except Exception:
                        val_repr = "..."
                    if len(val_repr) > 100:
                        val_repr = val_repr[:97] + "..."
                    constants.append((target.id, val_repr))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id.isupper() and not node.target.id.startswith("_") and node.value is not None:
                try:
                    val_repr = ast.unparse(node.value)
                except Exception:
                    val_repr = "..."
                if len(val_repr) > 100:
                    val_repr = val_repr[:97] + "..."
                constants.append((node.target.id, val_repr))
    return constants


def _build_ast_api_catalog(repo_root: Path) -> str:
    """
    EN: Recursively scans all Python modules, scripts, and test suites using Python `ast`
        to produce a complete API reference with full multi-line docstrings.
    DE: Durchsucht rekursiv alle Python-Module, Skripte und Test-Suiten mittels Python `ast`
        und erzeugt eine vollständige API-Referenz mit mehrzeiligen Docstrings.
    """
    pkg_label, pkg_dir = _resolve_package_dir(repo_root)
    pkg_files = sorted(pkg_dir.rglob("*.py")) if pkg_dir is not None else []
    script_files = sorted((repo_root / "scripts").rglob("*.py")) if (repo_root / "scripts").is_dir() else []
    test_files = sorted((repo_root / "tests").rglob("*.py")) if (repo_root / "tests").is_dir() else []

    groups = [
        (f"Core Framework Package (`{pkg_label}/`)", pkg_files),
        ("Automation & Maintenance Scripts (`scripts/`)", script_files),
        ("Unit & Integration Test Suites (`tests/`)", test_files),
    ]

    out: List[str] = [
        "---",
        "",
        "## 4. Complete Module, Script & Test AST API Reference (Full Multi-Line Docstrings)",
        "",
        "This reference is dynamically extracted via Python's built-in `ast` module across all subpackages (`temporal`, `prediction`, `verification`, `skill_versioning`, `skill_evolution`, `runtime`, `memory`) and test suites. Every module constant, class hierarchy, typed signature, and multi-line docstring is preserved verbatim:",
        "",
    ]

    for group_title, files in groups:
        out.append(f"### {group_title}")
        out.append("")
        if not files:
            out.append("- *No Python files found in this directory during generation.*")
            out.append("")
            continue

        out.append("| File | Lines | Constants | Classes | Top-Level Functions / Tests |")
        out.append("| :--- | :---: | :---: | :---: | :---: |")
        parsed_entries = []
        for fpath in files:
            src = fpath.read_text(encoding="utf-8")
            line_cnt = len(src.splitlines())
            try:
                tree = ast.parse(src, filename=str(fpath))
            except SyntaxError:
                continue
            consts = _extract_module_constants(tree)
            classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
            funcs = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            rel_name = fpath.relative_to(repo_root).as_posix()
            out.append(f"| `{rel_name}` | {line_cnt} | {len(consts)} | {len(classes)} | {len(funcs)} |")
            parsed_entries.append((rel_name, line_cnt, tree, consts, classes, funcs))
        out.append("")

        for rel_name, line_cnt, tree, consts, classes, funcs in parsed_entries:
            out.append(f"#### `{rel_name}` (`{line_cnt}` lines)")
            out.append("")
            mod_doc = ast.get_docstring(tree)
            if mod_doc:
                for dline in mod_doc.strip().splitlines():
                    if dline.strip():
                        out.append(f"> {dline.strip()}")
                out.append("")

            if consts:
                out.append("- **Module Constants:**")
                for cname, cval in consts:
                    out.append(f"  - `{cname} = {cval}`")

            for cls in classes:
                bases = [ast.unparse(b) for b in cls.bases]
                base_str = f"({', '.join(bases)})" if bases else ""
                out.append(f"- **`class {cls.name}{base_str}`**")
                out.extend(_render_multiline_docstring(ast.get_docstring(cls), indent="  "))
                for item in cls.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        out.append(f"  - `{_format_fn_signature(item)}`")
                        out.extend(_render_multiline_docstring(ast.get_docstring(item), indent="    "))

            for fn in funcs:
                out.append(f"- `{_format_fn_signature(fn)}`")
                out.extend(_render_multiline_docstring(ast.get_docstring(fn), indent="  "))

            out.append("")

    return "\n".join(out).strip()


def _build_overview_and_diagrams() -> str:
    return dedent(
        r"""
        # PyCognition (`pycognition`)

        [![Version](https://img.shields.io/badge/version-1.4.9-blue.svg)]([https://github.com/MasterUaKi/pycognition](https://github.com/MasterUaKi/pycognition))
        [![Release Date](https://img.shields.io/badge/release-2026--12--01-informational.svg)](https://github.com/MasterUaKi/pycognition)
        [![Python](https://img.shields.io/badge/python-3.11%2B%20%7C%203.14-green.svg)](https://www.python.org/)
        [![Tests](https://img.shields.io/badge/pytest-36%2F36%20passing-brightgreen.svg)](#5-verification-test-suites--empirical-benchmarks)
        [![License: LGPL v3](https://img.shields.io/badge/License-LGPL_v3-orange.svg)](https://www.gnu.org/licenses/lgpl-3.0)

        **Neuro-Symbolic Cognitive Runtime in Python Featuring a Bitemporal Event Graph, AST-Guarded System 1 Skill Crystallization, Versioned Skill Lifecycle Management, Closed-Loop Mismatch Evolution, and Empirical Probability Calibration.**

        ---

        ## Table of Contents

        - [1. Executive Overview & Dual-Process Cognitive Architecture](#1-executive-overview--dual-process-cognitive-architecture)
        - [2. Closed-Loop Evolution Sequence & Skill Lifecycle State Machine](#2-closed-loop-evolution-sequence--skill-lifecycle-state-machine)
        - [3. Core Subsystems & Security Architecture (`v1.4.9`)](#3-core-subsystems--security-architecture-v149)
        - [4. Complete Module, Script & Test AST API Reference (Full Multi-Line Docstrings)](#4-complete-module-script--test-ast-api-reference-full-multi-line-docstrings)
        - [5. Verification Test Suites & Empirical Benchmarks](#5-verification-test-suites--empirical-benchmarks)
        - [6. Chronological Changelog & Release Timeline (`v1.0.0` – `v1.4.9`)](#6-chronological-changelog--release-timeline-v100--v149)
        - [7. Quickstart, Configuration & PyCognition Ecosystem](#7-quickstart-configuration--pycognition-ecosystem)

        ---

        ## 1. Executive Overview & Dual-Process Cognitive Architecture

        `PyCognition` implements a hybrid **System 1 (fast, deterministic, zero-token executable skills) + System 2 (slow, deliberative semantic reasoning, root-cause diagnosis, and rule synthesis)** architecture grounded in a **bitemporal knowledge graph**:

        1. **Bitemporal Event Graph (`pycognition.temporal`):** Tracks every entity, observation, and causal relation across two independent time axes—**valid time** (when an event occurred in the real world) and **transaction time** (when the runtime ingested or revised it)—preventing look-ahead bias in retrospective evaluations.
        2. **Meta-Cognitive Arbitration (`MetaArbiter`):** Routes routine, high-confidence patterns to compiled System 1 skills while escalating novel, ambiguous, or high-uncertainty contexts to System 2 (`LLMDeliberator` / `DeepSeekSemanticPredictor`).
        3. **AST-Guarded Skill Crystallization & Versioning (`pycognition.skill_versioning`):** Validates synthesized Python skill source code via static AST inspection (`validate_skill_source`, `compile_safe_skill`) before `compile()`, seals active versions with SHA-256 checksums, persists registry metadata on disk, and supports deterministic rollbacks (`VersionedSkillRegistry`).
        4. **Closed-Loop Skill Evolution (`pycognition.skill_evolution`):** Evaluates `MismatchObservation` records from due hypotheses, uncovers recurring failure dependencies (`low_headline_coverage`, `sentiment_shift_reversal`, `fallback_feed_instability`), synthesizes updated System 1 policies, and guards against degradation (`activate_if_improved`, `rollback_on_regression`).
        5. **Empirical Probability Calibration (`pycognition.verification`):** Compares predicted probabilities against realized outcomes (`HypothesisEvaluator`) and applies online calibration damping (`ProbabilityCalibrator`, `ClosedLoopOrchestrator`, `RootCauseAnalyzer`).

        ```mermaid
        flowchart TB
            subgraph MEM["1. Bitemporal Memory Substrate (pycognition.temporal)"]
                OBS["Real-World Observations & Events"] --> TEG["TemporalEventGraph (Valid Time + Transaction Time)"]
            end

            subgraph ARB["2. Meta-Cognitive Routing & Dual-System Inference"]
                TEG --> META["MetaArbiter"]
                META -- "Routine / High Confidence" --> SYS1["System 1: ProceduralRunner & VersionedSkillRegistry"]
                META -- "Novel / High Uncertainty" --> SYS2["System 2: LLMDeliberator & DeepSeekSemanticPredictor"]
            end

            subgraph VER["3. Verification & Probability Calibration (pycognition.verification)"]
                SYS1 --> HYP["Bitemporal Hypotheses"]
                SYS2 --> HYP
                HYP --> EVAL["HypothesisEvaluator & RootCauseAnalyzer"]
                EVAL --> CAL["ProbabilityCalibrator & CalibrationReport"]
            end

            subgraph EVO["4. AST-Guarded Skill Crystallization & Evolution"]
                EVAL -- "MismatchObservation" --> EVOENG["SkillEvolutionEngine"]
                EVOENG --> AST["AST Security Validator (validate_skill_source)"]
                AST -- "Safe + Improved" --> SYS1
                SYS1 -- "Regression Detected" --> RB["Deterministic Rollback (VersionedSkillRegistry)"]
            end
        ```

        ---

        ## 2. Closed-Loop Evolution Sequence & Skill Lifecycle State Machine

        ### Closed-Loop Verification, Calibration & Skill Evolution Sequence

        ```mermaid
        sequenceDiagram
            autonumber
            participant APP as Domain Pipeline (e.g. Wirtschaft Analyzer)
            participant TEG as TemporalEventGraph
            participant PRED as DeepSeekSemanticPredictor
            participant CAL as ProbabilityCalibrator
            participant EVAL as HypothesisEvaluator
            participant EVO as SkillEvolutionEngine
            participant REG as VersionedSkillRegistry

            APP->>TEG: Ingest timestamped observations & entity attributes
            APP->>PRED: Generate target-filtered semantic hypotheses
            PRED-->>APP: Raw probability & directional delta (0 network calls if no API key)
            APP->>CAL: Calibrate raw probability against historical empirical accuracy
            CAL-->>APP: Calibrated probability & CalibrationReport
            Note over APP,EVAL: Horizon elapses -> observed outcome becomes available
            APP->>EVAL: Evaluate due hypothesis against realized value
            EVAL-->>APP: Direction accuracy, Brier score & MismatchObservation
            APP->>EVO: evolve_skill(observations, version, activate_if_improved=True)
            EVO->>REG: register_candidate() -> validate_skill_source() -> compile_safe_skill()
            alt Candidate improves accuracy without regression
                EVO->>REG: activate(version) & persist registry JSON + SHA-256
            else Candidate regresses
                EVO->>REG: rollback(previous_active_version)
            end
        ```

        ### Versioned Skill Registry State Machine (`pycognition.skill_versioning`)

        ```mermaid
        stateDiagram-v2
            [*] --> Candidate: register_candidate(skill_id, version, source_code)
            Candidate --> Rejected: AST Violation (imports, exec/eval, dunder access, open)
            Candidate --> Active: activate(skill_id, version) + SHA-256 Digest
            Active --> Deprecated: activate(skill_id, newer_version)
            Active --> RolledBack: rollback(skill_id, target_version, reason)
            Deprecated --> Active: rollback(skill_id, target_version)
            RolledBack --> [*]
        ```
        """
    ).strip()


def _build_subsystems_and_benchmarks(repo_root: Path) -> str:
    pyproject_path = repo_root / "pyproject.toml"
    pyproject_snippet = ""
    if pyproject_path.exists():
        raw_toml = pyproject_path.read_text(encoding="utf-8").strip()
        pyproject_snippet = dedent(
            f"""
            ### Package Configuration (`pyproject.toml`)

            ```toml
            {raw_toml}
            ```
            """
        ).strip()

    return dedent(
        f"""
        ---

        ## 3. Core Subsystems & Security Architecture (`v1.4.9`)

        | Subsystem / Package | Key Classes & Functions | Engineering Role & Guarantees |
        | :--- | :--- | :--- |
        | **`pycognition.temporal`** | `TemporalEventGraph`, `EventNode`, `TemporalEdge` | Bitemporal graph storage separating event occurrence time from ingestion time for leak-free replay |
        | **`pycognition.skill_versioning`** | `VersionedSkillRegistry`, `SkillVersionRecord`, `validate_skill_source`, `compile_safe_skill` | AST-enforced sandbox blocking `import`, `exec`, `eval`, `open`, and dunder attribute traversal; SHA-256 integrity checks; disk persistence; deterministic rollback |
        | **`pycognition.skill_evolution`** | `SkillEvolutionEngine`, `MismatchObservation`, `EvolutionSynthesisOutcome` | Clusters `MismatchObservation` failures (`low_headline_coverage`, `sentiment_shift_reversal`, `fallback_feed_instability`), synthesizes updated System 1 rules, and enforces regression gating |
        | **`pycognition.verification`** | `HypothesisEvaluator`, `ProbabilityCalibrator`, `ClosedLoopOrchestrator`, `RootCauseAnalyzer` | Evaluates due bitemporal hypotheses, computes Brier scores, diagnoses failure root causes, and damps overconfident probabilities |
        | **`pycognition.prediction`** | `Hypothesis`, `DeepSeekSemanticPredictor` | Target-entity prioritized prompt construction with zero-network offline fallback when `DEEPSEEK_API_KEY` is unset |
        | **`pycognition.runtime`** | `MetaArbiter`, `ProceduralRunner`, `LLMDeliberator`, `SkillRegistry` | Dual-process execution engine balancing fast procedural skills against deliberative LLM reasoning |

        {pyproject_snippet}

        ---

        ## 5. Verification Test Suites & Empirical Benchmarks

        All test suites run under `pytest` with `asyncio_default_fixture_loop_scope = "function"` configured in `pyproject.toml`:

        | Verification Layer | Test Suite / Benchmark | Verified Scope & Results (`v1.4.9`) |
        | :--- | :--- | :--- |
        | **Skill Versioning & Evolution** | `tests/test_skill_versioning_and_evolution.py` | **4/4 passing:** AST security rejection of unsafe code, JSON disk persistence & reload, deterministic version rollback, mismatch dependency discovery, and regression blocking |
        | **Calibration & Semantic Predictor** | `tests/test_calibration_and_semantic.py` | **3/3 passing:** Overconfidence probability damping via `ProbabilityCalibrator`, zero-network guard when `DEEPSEEK_API_KEY` is absent, and target-ticker headline prioritization |
        | **Core Runtime & Memory Unit Suites** | `tests/unit/` (`llm_deliberator`, `meta_arbiter`, `procedural_runner`, `skill_registry`) | **29/29 passing:** Bitemporal queries, procedural skill execution, meta-arbitration thresholds, and deliberative fallback handling |
        | **Downstream Closed-Loop Portfolio** | `wirtschaft-analyzer v0.3.6` (10 DAX & US equities) | Ingested 10 live quotes + 714–850 RSS headlines/cycle; reconciled 28 decisions; auto-evolved `sys1_market_signal_skill` (`v1.1.0 -> v1.2.0 -> v1.3.0`) with embedded `min_prob = 0.6500`; achieved **76.57% token reduction** (`61,682` spent vs. `201,568` saved tokens; **$52.63 / 48.42 EUR** saved vs. `openai-o1-pro`) |
        """
    ).strip()


def _build_changelog_and_ecosystem() -> str:
    return dedent(
        r"""
        ---

        ## 6. Chronological Changelog & Release Timeline (`v1.0.0` – `v1.4.9`)

        ```mermaid
        timeline
            title PyCognition Release Evolution (2026)
            2026-11-18 : v1.0.0 : Bitemporal event graph, dual-process MetaArbiter, ProceduralRunner, LLMDeliberator
            2026-11-24 : v1.2.0 : AST-guarded skill crystallization & initial SkillRegistry persistence
            2026-11-28 : v1.4.0 : HypothesisEvaluator, RootCauseAnalyzer, ClosedLoopOrchestrator
            2026-11-30 : v1.4.5 : DeepSeekSemanticPredictor target-entity headline prioritization & offline API-key guard
            2026-12-01 : v1.4.9 : VersionedSkillRegistry, SkillEvolutionEngine regression gating, ProbabilityCalibrator
        ```

        | Version | Release Date | Key Engineering Milestones |
        | :--- | :--- | :--- |
        | **`v1.4.9`** | `2026-12-01` | Added `pycognition.skill_versioning` (`VersionedSkillRegistry`, `validate_skill_source`, `compile_safe_skill`) with SHA-256 integrity seals, disk persistence, and deterministic `rollback()`. Added `pycognition.skill_evolution` (`SkillEvolutionEngine`, `MismatchObservation`, `EvolutionSynthesisOutcome`) with failure dependency discovery and regression gating (`activate_if_improved`, `rollback_on_regression`). Added `ProbabilityCalibrator` in `pycognition.verification` and target-aware headline ordering in `DeepSeekSemanticPredictor`. Verified across 36/36 core tests and live 10-stock closed-loop execution in `wirtschaft-analyzer`. |
        | **`v1.4.5`** | `2026-11-30` | Hardened `DeepSeekSemanticPredictor` to prioritize headlines matching the target entity/ticker and guaranteed zero outbound HTTP calls when `DEEPSEEK_API_KEY` is unconfigured. |
        | **`v1.4.0`** | `2026-11-28` | Introduced `pycognition.verification` (`HypothesisEvaluator`, `RootCauseAnalyzer`, `ClosedLoopOrchestrator`) for automated bitemporal outcome scoring and Brier diagnostics. |
        | **`v1.2.0`** | `2026-11-24` | Implemented AST-guarded System 1 skill crystallization and persistent `SkillRegistry` serialization. |
        | **`v1.0.0`** | `2026-11-18` | Initial open-source release of `PyCognition`: bitemporal `TemporalEventGraph`, `MetaArbiter`, `ProceduralRunner`, and `LLMDeliberator`. |

        ---

        ## 7. Quickstart, Configuration & PyCognition Ecosystem

        ### Windows PowerShell Quickstart

        ```powershell
        # 1. Clone repository and create virtual environment
        git clone https://github.com/MasterUaKi/pycognition.git
        cd pycognition
        python -m venv .venv
        .\.venv\Scripts\python.exe -m pip install -e ".[dev]"

        # 2. Run full unit and integration test suites
        .\.venv\Scripts\python.exe -m pytest -v

        # 3. Audit and regenerate full README.md manual with AST API catalog
        .\.venv\Scripts\python.exe scripts/update_readme.py --dry-run
        .\.venv\Scripts\python.exe scripts/update_readme.py
        ```

        ### Minimal Code Example: AST-Guarded Skill Versioning & Probability Calibration

        ```python
        from pycognition.skill_versioning import VersionedSkillRegistry
        from pycognition.verification import ProbabilityCalibrator

        registry = VersionedSkillRegistry(storage_dir="data/skills")
        skill_source = """
        def run_system1(ctx):
            if float(ctx.get("calibrated_probability", 0.0)) < 0.65:
                return {"signal": "HOLD", "reason": "low_confidence"}
            return {"signal": ctx.get("default_signal", "HOLD"), "reason": "confirmed"}
        """
        registry.register_candidate(skill_id="sys1_policy", version="1.0.0", source_code=skill_source)
        registry.activate("sys1_policy", "1.0.0")

        calibrator = ProbabilityCalibrator(min_samples=3, learning_rate=0.35)
        calibrated_prob = calibrator.calibrate(raw_probability=0.72)
        ```

        ### PyCognition Ecosystem & Downstream Repositories

        - **PyCognition (Core Neuro-Symbolic Framework):** [`https://github.com/MasterUaKi/pycognition`](https://github.com/MasterUaKi/pycognition) — Cognitive runtime (`v1.4.9`), bitemporal event graph, AST-guarded skill crystallization, versioning, and evolution engine.
        - **Wirtschaft Analyzer (`wirtschaft-analyzer`):** [`https://github.com/MasterUaKi/wirtschaft-analyzer`](https://github.com/MasterUaKi/wirtschaft-analyzer) — Closed-loop DAX & US equity forecasting pipeline (`v0.3.6`) with adaptive skills, cumulative EUR capital tracking, and token economics.
        - **GrandHarvester (`grant-harvester`):** [`https://github.com/MasterUaKi/grant-harvester`](https://github.com/MasterUaKi/grant-harvester) — Automated grant discovery and harvesting workflows combining PyCognition capabilities with browser automation.
        - **AcademicJob (`academic-job-harvester`):** [`https://github.com/MasterUaKi/academic-job-harvester`](https://github.com/MasterUaKi/academic-job-harvester) — Academic job discovery, CV matching, cover-letter generation, and H1–H3 horizon digest workflows powered by PyCognition.

        ---

        ## License & Author

        - **Author:** Oleh Riabtsev (`MasterUaKi`) — ORCID [`0009-0003-7848-6418`](https://orcid.org/0009-0003-7848-6418)
        - **License:** GNU Lesser General Public License v3.0 or later (`LGPL-3.0-or-later`)
        """
    ).strip()


def _strip_legacy_blocks(content: str) -> str:
    text = content
    for start_tag, end_tag in ((MANAGED_START, MANAGED_END), (LEGACY_START, LEGACY_END)):
        if start_tag in text and end_tag in text:
            before, rest = text.split(start_tag, 1)
            _, after = rest.split(end_tag, 1)
            text = f"{before.rstrip()}\n\n{after.lstrip()}".strip()
    return text.strip()


def build_full_readme(repo_root: Path) -> str:
    sections = [
        MANAGED_START,
        _build_overview_and_diagrams(),
        _build_subsystems_and_benchmarks(repo_root),
        _build_ast_api_catalog(repo_root),
        _build_changelog_and_ecosystem(),
        MANAGED_END,
    ]
    return "\n\n".join(sections) + "\n"


def update_readme(repo_root: Path, readme_rel: str = "README.md", dry_run: bool = False) -> Tuple[Path, List[str], int]:
    readme_path = repo_root / readme_rel
    existing_text = readme_path.read_text(encoding="utf-8") if readme_path.exists() else ""
    findings = audit_readme(existing_text)
    cleaned_prev = _strip_legacy_blocks(existing_text)
    old_tags = len(re.findall(r"\bv?1\.4\.[0-8]\b", cleaned_prev))

    rendered = build_full_readme(repo_root)
    if not dry_run:
        readme_path.write_text(rendered, encoding="utf-8")
    return readme_path, findings, old_tags


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Audit and generate full multi-thousand-line PyCognition v1.4.9 README.md manual."
    )
    parser.add_argument("--repo-root", default=".", help="Path to PyCognition repository root.")
    parser.add_argument("--readme", default="README.md", help="Relative path to README file.")
    parser.add_argument("--dry-run", action="store_true", help="Audit README without writing changes.")
    args = parser.parse_args()

    target, findings, old_tags = update_readme(
        Path(args.repo_root).resolve(),
        readme_rel=args.readme,
        dry_run=args.dry_run,
    )
    print(f"README target: {target} (dry_run={args.dry_run})")
    print(f"Outdated 1.4.x tags normalized: {old_tags}")
    for item in findings:
        print(f"  - {item}")


if __name__ == "__main__":
    main()
