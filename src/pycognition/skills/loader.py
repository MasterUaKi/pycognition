# File: src/pycognition/skills/loader.py
# Version: 1.4.6 | Release Date: 2026-11-30
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Dynamic loader and AST verifier for crystallized System 1 skill modules on disk.
# DE: Dynamischer Loader und AST-Verifizierer für kristallisierte System-1-Skills auf der Festplatte.

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from pycognition.skills.capability import ASTSafetyAuditor, SkillCapability


class SkillLoadError(Exception):
    """
    EN: Raised when a crystallized skill module fails AST audit or dynamic import.
    DE: Wird ausgelöst, wenn ein kristallisiertes Skill-Modul AST-Audit oder Import nicht besteht.
    """
    pass


class CrystallizedSkillLoader:
    """
    EN: Loads AST-verified skill modules from a registry directory into callable System 1 handlers.
    DE: Lädt AST-geprüfte Skill-Module aus einem Registry-Verzeichnis als System-1-Handler.
    """

    def __init__(self, registry_dir: Path | str) -> None:
        self.registry_dir = Path(registry_dir)
        self._callables: Dict[str, Callable[..., Any]] = {}

    @property
    def loaded_skills(self) -> Dict[str, Callable[..., Any]]:
        return dict(self._callables)

    def load_skill(
        self,
        skill_name: str,
        capability: Optional[SkillCapability] = None,
    ) -> Callable[..., Any]:
        """
        EN: Audits, imports, and caches a single skill module from registry_dir.
        DE: Prüft, importiert und cacht ein einzelnes Skill-Modul aus registry_dir.
        """
        file_path = self.registry_dir / f"{skill_name}.py"
        if not file_path.is_file():
            raise SkillLoadError(
                f"EN: Skill file not found: {file_path}. DE: Skill-Datei nicht gefunden: {file_path}."
            )

        source_code = file_path.read_text(encoding="utf-8-sig")
        cap = capability or SkillCapability(skill_name=skill_name, required_entrypoint="extract")

        auditor = ASTSafetyAuditor(cap)
        violations = auditor.audit(source_code)
        if violations:
            raise SkillLoadError(
                f"EN: AST audit failed for '{skill_name}': {'; '.join(violations)}. "
                f"DE: AST-Audit fehlgeschlagen für '{skill_name}'."
            )

        module_name = f"pycognition.crystallized.{skill_name}"
        try:
            spec = importlib.util.spec_from_file_location(module_name, file_path)
            if spec is None or spec.loader is None:
                raise SkillLoadError(f"EN: Cannot create module spec for {file_path}.")
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)
        except Exception as exc:
            sys.modules.pop(module_name, None)
            raise SkillLoadError(
                f"EN: Failed importing '{skill_name}': {type(exc).__name__}: {exc}."
            ) from exc

        handler = getattr(module, cap.required_entrypoint, None)
        if not callable(handler):
            raise SkillLoadError(
                f"EN: Entrypoint '{cap.required_entrypoint}' is not callable in {file_path.name}."
            )

        self._callables[skill_name] = handler
        return handler

    def load_all(self, default_entrypoint: str = "extract") -> Dict[str, Callable[..., Any]]:
        """
        EN: Loads all non-private skill files from registry_dir and returns a name-to-callable map.
        DE: Lädt alle nicht-privaten Skill-Dateien aus registry_dir als Name-Callable-Mapping.
        """
        if not self.registry_dir.exists():
            return {}

        for file_path in sorted(self.registry_dir.glob("*.py")):
            if file_path.name.startswith("_"):
                continue
            skill_name = file_path.stem
            try:
                self.load_skill(
                    skill_name=skill_name,
                    capability=SkillCapability(
                        skill_name=skill_name,
                        required_entrypoint=default_entrypoint,
                    ),
                )
            except SkillLoadError:
                continue

        return self.loaded_skills
