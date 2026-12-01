# File: src/pycognition/skill_versioning.py
# Version: 1.4.9 | Release Date: 2026-12-01
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Safe AST validation/compilation guard and versioned skill registry with rollback for System 1 execution.
# DE: Sichere AST-Validierung/Kompilierung und versioniertes Skill-Registry mit Rollback für System-1-Ausführung.

from __future__ import annotations

import ast
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set
from pydantic import BaseModel, Field


_FORBIDDEN_CALL_NAMES: Set[str] = {
    "eval",
    "exec",
    "compile",
    "__import__",
    "open",
    "input",
    "breakpoint",
    "getattr",
    "setattr",
    "delattr",
    "vars",
    "locals",
    "globals",
}

_SAFE_BUILTINS: Dict[str, Any] = {
    "abs": abs,
    "min": min,
    "max": max,
    "round": round,
    "len": len,
    "float": float,
    "int": int,
    "bool": bool,
    "str": str,
    "dict": dict,
    "list": list,
    "sorted": sorted,
    "any": any,
    "all": all,
    "True": True,
    "False": False,
    "None": None,
}


class AstValidationResult(BaseModel):
    """
    EN: Result of pre-compilation type, syntax, and AST safety inspection.
    DE: Ergebnis der Typ-, Syntax- und AST-Sicherheitsprüfung vor dem Kompilieren.
    """

    ok: bool
    errors: List[str] = Field(default_factory=list)
    sha256: Optional[str] = None
    entrypoint_found: bool = False


class SkillVersionRecord(BaseModel):
    """
    EN: Immutable metadata record for a single version of a System 1 skill.
    DE: Unveränderlicher Metadaten-Eintrag für eine Version eines System-1-Skills.
    """

    skill_id: str
    version: str
    parent_version: Optional[str] = None
    status: str = "candidate"  # candidate | active | rolled_back | deprecated
    entrypoint: str = "run_system1"
    source_code: str
    sha256: str
    created_at: str
    activated_at: Optional[str] = None
    retrospective_ref: Optional[str] = None
    notes: Optional[str] = None


def compute_source_sha256(source: str) -> str:
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def validate_skill_source(
    source: Any,
    *,
    required_entrypoint: str = "run_system1",
    allow_expression_only: bool = False,
) -> AstValidationResult:
    """
    EN: Validates that `source` is a non-empty string, parses cleanly via ast.parse,
        and contains only safe AST constructs before any compilation occurs.
    DE: Prüft, dass `source` ein nicht-leerer String ist, parst sauber per ast.parse
        und erlaubt nur sichere AST-Knoten vor einer Kompilierung.
    """
    errors: List[str] = []

    if not isinstance(source, str):
        errors.append(
            f"EN: Source must be a string, got {type(source).__name__}. "
            f"DE: Quellcode muss ein String sein, erhalten: {type(source).__name__}."
        )
        return AstValidationResult(ok=False, errors=errors, sha256=None, entrypoint_found=False)

    if not source.strip():
        errors.append(
            "EN: Source code is empty or whitespace-only; skipping ast.parse. "
            "DE: Quellcode ist leer; ast.parse wird übersprungen."
        )
        return AstValidationResult(ok=False, errors=errors, sha256=None, entrypoint_found=False)

    digest = compute_source_sha256(source)

    try:
        tree = ast.parse(source, mode="exec")
    except SyntaxError as exc:
        errors.append(
            f"EN: SyntaxError during ast.parse at line {exc.lineno}: {exc.msg}. "
            f"DE: SyntaxError bei ast.parse in Zeile {exc.lineno}: {exc.msg}."
        )
        return AstValidationResult(ok=False, errors=errors, sha256=digest, entrypoint_found=False)
    except Exception as exc:
        errors.append(
            f"EN: Unexpected error during ast.parse: {exc}. "
            f"DE: Unerwarteter Fehler bei ast.parse: {exc}."
        )
        return AstValidationResult(ok=False, errors=errors, sha256=digest, entrypoint_found=False)

    has_entrypoint = False
    has_expr = False

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal, ast.Try, ast.With, ast.AsyncWith)):
            errors.append(
                f"EN: Forbidden AST construct {type(node).__name__} in skill code. "
                f"DE: Verbotenes AST-Element {type(node).__name__} im Skill-Code."
            )
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__"):
                errors.append(
                    f"EN: Access to dunder attribute '{node.attr}' is forbidden. "
                    f"DE: Zugriff auf Dunder-Attribut '{node.attr}' ist verboten."
                )
        elif isinstance(node, ast.Name):
            if node.id.startswith("__"):
                errors.append(
                    f"EN: Access to dunder identifier '{node.id}' is forbidden. "
                    f"DE: Zugriff auf Dunder-Bezeichner '{node.id}' ist verboten."
                )
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in _FORBIDDEN_CALL_NAMES:
                errors.append(
                    f"EN: Forbidden call to '{node.func.id}()'. "
                    f"DE: Verbotener Aufruf von '{node.func.id}()'."
                )
            elif isinstance(node.func, ast.Attribute) and node.func.attr in _FORBIDDEN_CALL_NAMES:
                errors.append(
                    f"EN: Forbidden attribute call '.{node.func.attr}()'. "
                    f"DE: Verbotener Attributaufruf '.{node.func.attr}()'."
                )
        elif isinstance(node, ast.FunctionDef) and node.name == required_entrypoint:
            has_entrypoint = True
        elif isinstance(node, ast.Expr):
            has_expr = True

    if not has_entrypoint and not (allow_expression_only and has_expr):
        errors.append(
            f"EN: Required entrypoint function '{required_entrypoint}' not found. "
            f"DE: Erforderliche Einstiegsfunktion '{required_entrypoint}' nicht gefunden."
        )

    return AstValidationResult(
        ok=len(errors) == 0,
        errors=errors,
        sha256=digest,
        entrypoint_found=has_entrypoint,
    )


def compile_safe_skill(
    source: Any,
    *,
    required_entrypoint: str = "run_system1",
    filename: str = "<pycognition_skill>",
) -> Callable[..., Any]:
    """
    EN: Validates and compiles a System 1 skill function into a restricted namespace.
    DE: Validiert und kompiliert eine System-1-Skill-Funktion in einen eingeschränkten Namensraum.
    """
    check = validate_skill_source(source, required_entrypoint=required_entrypoint)
    if not check.ok or not isinstance(source, str):
        raise ValueError("; ".join(check.errors) or "Invalid skill source")

    tree = ast.parse(source, mode="exec")
    code_obj = compile(tree, filename=filename, mode="exec")
    namespace: Dict[str, Any] = {"__builtins__": dict(_SAFE_BUILTINS)}
    exec(code_obj, namespace)

    fn = namespace.get(required_entrypoint)
    if not callable(fn):
        raise ValueError(f"Entrypoint '{required_entrypoint}' is not callable")
    return fn


class VersionedSkillRegistry:
    """
    EN: Manages versioned System 1 skills on disk with candidate registration, activation, and rollback.
    DE: Verwaltet versionierte System-1-Skills auf der Festplatte inkl. Registrierung, Aktivierung und Rollback.
    """

    def __init__(self, registry_dir: Path | str) -> None:
        self.registry_dir = Path(registry_dir)
        self.registry_dir.mkdir(parents=True, exist_ok=True)
        self._state_path = self.registry_dir / "skill_versions.json"
        self._records: List[SkillVersionRecord] = []
        self._load()

    def _load(self) -> None:
        if not self._state_path.exists():
            self._records = []
            return
        raw = json.loads(self._state_path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            self._records = [SkillVersionRecord.model_validate(item) for item in raw]

    def _save(self) -> None:
        self._state_path.write_text(
            json.dumps([r.model_dump() for r in self._records], indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def register_candidate(
        self,
        *,
        skill_id: str,
        version: str,
        source_code: Any,
        entrypoint: str = "run_system1",
        parent_version: Optional[str] = None,
        retrospective_ref: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> SkillVersionRecord:
        """
        EN: Validates `source_code` with AST guards and registers a new candidate skill version.
        DE: Validiert `source_code` per AST-Prüfung und registriert eine neue Kandidatenversion.
        """
        check = validate_skill_source(source_code, required_entrypoint=entrypoint)
        if not check.ok or not isinstance(source_code, str) or not check.sha256:
            raise ValueError("; ".join(check.errors) or "Skill source failed AST validation")

        # Also verify compilation succeeds cleanly.
        compile_safe_skill(source_code, required_entrypoint=entrypoint, filename=f"<skill:{skill_id}:{version}>")

        inferred_parent = parent_version
        if inferred_parent is None:
            active = self.get_active(skill_id)
            if active is not None:
                inferred_parent = active.version

        now_iso = datetime.now(timezone.utc).isoformat()
        record = SkillVersionRecord(
            skill_id=skill_id,
            version=version,
            parent_version=inferred_parent,
            status="candidate",
            entrypoint=entrypoint,
            source_code=source_code,
            sha256=check.sha256,
            created_at=now_iso,
            retrospective_ref=retrospective_ref,
            notes=notes,
        )
        self._records = [
            r for r in self._records if not (r.skill_id == skill_id and r.version == version)
        ]
        self._records.append(record)
        self._save()
        return record

    def activate(self, skill_id: str, version: str) -> SkillVersionRecord:
        """
        EN: Promotes `version` to active for `skill_id` and archives any prior active version.
        DE: Aktiviert `version` für `skill_id` und setzt eine zuvor aktive Version auf deprecated.
        """
        target: Optional[SkillVersionRecord] = None
        now_iso = datetime.now(timezone.utc).isoformat()

        for rec in self._records:
            if rec.skill_id != skill_id:
                continue
            if rec.version == version:
                rec.status = "active"
                rec.activated_at = now_iso
                target = rec
            elif rec.status == "active":
                rec.status = "deprecated"

        if target is None:
            raise KeyError(f"Skill version '{skill_id}:{version}' not found")

        self._save()
        return target

    def rollback(
        self,
        skill_id: str,
        target_version: Optional[str] = None,
        reason: Optional[str] = None,
    ) -> SkillVersionRecord:
        """
        EN: Rolls back `skill_id` to `target_version` (or most recent prior/parent version) and marks
            the superseded active version as `rolled_back`.
        DE: Führt ein Rollback für `skill_id` auf `target_version` (oder Vorgängerversion) aus
            und markiert die abgelöste Version als `rolled_back`.
        """
        skill_records = [r for r in self._records if r.skill_id == skill_id]
        if not skill_records:
            raise KeyError(f"No versions registered for skill '{skill_id}'")

        current_active = next((r for r in skill_records if r.status == "active"), None)
        if current_active is not None:
            current_active.status = "rolled_back"
            if reason:
                current_active.notes = f"{current_active.notes or ''} | rollback_reason: {reason}".strip(" |")

        chosen: Optional[SkillVersionRecord] = None
        if target_version is not None:
            chosen = next((r for r in skill_records if r.version == target_version), None)
            if chosen is None:
                raise KeyError(f"Target rollback version '{skill_id}:{target_version}' not found")
        else:
            if current_active and current_active.parent_version:
                chosen = next((r for r in skill_records if r.version == current_active.parent_version), None)
            if chosen is None:
                candidates = [r for r in reversed(skill_records) if r is not current_active]
                if not candidates:
                    raise RuntimeError(f"No fallback version available for rollback of '{skill_id}'")
                chosen = candidates[0]

        chosen.status = "active"
        chosen.activated_at = datetime.now(timezone.utc).isoformat()
        self._save()
        return chosen

    def get_active(self, skill_id: str) -> Optional[SkillVersionRecord]:
        for rec in reversed(self._records):
            if rec.skill_id == skill_id and rec.status == "active":
                return rec
        return None

    def load_active_callable(self, skill_id: str) -> Callable[..., Any]:
        """
        EN: Compiles and returns the callable entrypoint of the currently active version for `skill_id`.
        DE: Kompiliert und liefert den aufrufbaren Einstiegspunkt der aktuell aktiven Skill-Version.
        """
        active = self.get_active(skill_id)
        if active is None:
            raise KeyError(f"No active version for skill '{skill_id}'")
        return compile_safe_skill(
            active.source_code,
            required_entrypoint=active.entrypoint,
            filename=f"<active:{skill_id}:{active.version}>",
        )

    def list_versions(self, skill_id: Optional[str] = None) -> List[SkillVersionRecord]:
        if skill_id is None:
            return list(self._records)
        return [r for r in self._records if r.skill_id == skill_id]
