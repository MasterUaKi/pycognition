# File: src/pycognition/acquisition/discovery.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: System 2 -> System 1 autonomous source discovery and deterministic parser crystallization.
# DE: System 2 -> System 1 autonome Quellenerkennung und deterministische Parser-Kristallisierung.

from __future__ import annotations

import ast
import datetime
import html as html_lib
import json
import math
import re
import statistics
import urllib.parse
from typing import Any, Awaitable, Callable

from pycognition.acquisition.cache import compute_sha256
from pycognition.acquisition.crawler import PoliteCrawlerEngine
from pycognition.acquisition.schemas import (
    CrystallizedExtractorSpec,
    DiscoveredSource,
    FetchRequest,
)

SourcePlannerFn = Callable[[str, list[str]], Awaitable[list[DiscoveredSource]]]
ExtractorSynthesizerFn = Callable[[DiscoveredSource, str, str], Awaitable[str]]
ExternalASTAuditorFn = Callable[[str], None]
CrystallizationSinkFn = Callable[[CrystallizedExtractorSpec], Awaitable[None] | None]


class ExtractorSecurityError(ValueError):
    """Raised when synthesized extractor code violates AST safety boundaries."""


class ExtractorValidationError(RuntimeError):
    """Raised when synthesized extractor fails execution or produces invalid output."""


class RestrictedExtractorAuditor:
    """AST static analyzer permitting only pure deterministic standard-library parsing."""

    ALLOWED_IMPORTS: frozenset[str] = frozenset(
        {
            "re",
            "json",
            "html",
            "math",
            "datetime",
            "urllib",
            "urllib.parse",
            "statistics",
            "typing",
        }
    )

    FORBIDDEN_CALLS: frozenset[str] = frozenset(
        {
            "eval",
            "exec",
            "compile",
            "open",
            "__import__",
            "getattr",
            "setattr",
            "delattr",
            "globals",
            "locals",
            "vars",
            "input",
            "breakpoint",
        }
    )

    def audit(self, source_code: str, expected_entrypoint: str = "extract_records") -> None:
        """Validate AST safety and verify presence of the expected extractor entrypoint."""
        try:
            tree = ast.parse(source_code)
        except SyntaxError as exc:
            raise ExtractorSecurityError(f"Syntax error in synthesized extractor: {exc}") from exc

        has_entrypoint = False

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == expected_entrypoint:
                has_entrypoint = True

            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name not in self.ALLOWED_IMPORTS:
                        raise ExtractorSecurityError(f"Disallowed import: '{alias.name}'")

            elif isinstance(node, ast.ImportFrom):
                module_name = node.module or ""
                if module_name not in self.ALLOWED_IMPORTS:
                    raise ExtractorSecurityError(f"Disallowed from-import: '{module_name}'")

            elif isinstance(node, ast.Attribute):
                if node.attr.startswith("__"):
                    raise ExtractorSecurityError(f"Disallowed dunder attribute access: '{node.attr}'")

            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id in self.FORBIDDEN_CALLS:
                    raise ExtractorSecurityError(f"Disallowed builtin call: '{node.func.id}'")

        if not has_entrypoint:
            raise ExtractorSecurityError(
                f"Synthesized code must define top-level function '{expected_entrypoint}(html, url)'."
            )


class SourceDiscoveryAgent:
    """Discovers reference valuation sources via System 2 and crystallizes System 1 extractors."""

    _SAFE_BUILTINS: dict[str, Any] = {
        "abs": abs,
        "all": all,
        "any": any,
        "bool": bool,
        "dict": dict,
        "enumerate": enumerate,
        "filter": filter,
        "float": float,
        "int": int,
        "isinstance": isinstance,
        "len": len,
        "list": list,
        "map": map,
        "max": max,
        "min": min,
        "range": range,
        "round": round,
        "set": set,
        "sorted": sorted,
        "str": str,
        "sum": sum,
        "tuple": tuple,
        "zip": zip,
        "Exception": Exception,
        "ValueError": ValueError,
        "KeyError": KeyError,
        "TypeError": TypeError,
    }

    def __init__(
        self,
        crawler: PoliteCrawlerEngine,
        planner_fn: SourcePlannerFn,
        synthesizer_fn: ExtractorSynthesizerFn,
        external_auditor: ExternalASTAuditorFn | None = None,
        crystallization_sink: CrystallizationSinkFn | None = None,
    ) -> None:
        self._crawler = crawler
        self._planner_fn = planner_fn
        self._synthesizer_fn = synthesizer_fn
        self._auditor = RestrictedExtractorAuditor()
        self._external_auditor = external_auditor
        self._sink = crystallization_sink

    @staticmethod
    def build_sample_url(source: DiscoveredSource, query: str) -> str:
        """Render a search URL from a source's '{query}' template."""
        encoded = urllib.parse.quote_plus(query.strip())
        if "{query}" in source.search_url_template:
            return source.search_url_template.replace("{query}", encoded)
        return source.search_url_template

    def _build_restricted_globals(self) -> dict[str, Any]:
        def _safe_import(
            name: str,
            globals_: Any = None,
            locals_: Any = None,
            fromlist: tuple[str, ...] = (),
            level: int = 0,
        ) -> Any:
            if level != 0 or name not in RestrictedExtractorAuditor.ALLOWED_IMPORTS:
                raise ExtractorSecurityError(f"Runtime import blocked: '{name}'")
            if name == "re":
                return re
            if name == "json":
                return json
            if name == "html":
                return html_lib
            if name == "math":
                return math
            if name == "datetime":
                return datetime
            if name == "statistics":
                return statistics
            if name in {"urllib", "urllib.parse"}:
                return urllib if name == "urllib" else urllib.parse
            if name == "typing":
                import typing

                return typing
            raise ExtractorSecurityError(f"Unsupported safe module: '{name}'")

        builtins_copy = dict(self._SAFE_BUILTINS)
        builtins_copy["__import__"] = _safe_import
        return {"__builtins__": builtins_copy}

    def compile_extractor(
        self,
        source_code: str,
        function_name: str = "extract_records",
    ) -> Callable[[str, str], list[dict[str, Any]]]:
        """Audit and compile synthesized extractor source code into a callable System 1 function."""
        self._auditor.audit(source_code, expected_entrypoint=function_name)
        if self._external_auditor is not None:
            self._external_auditor(source_code)

        sandbox_globals = self._build_restricted_globals()
        exec(compile(source_code, "<crystallized_extractor>", "exec"), sandbox_globals)

        fn = sandbox_globals.get(function_name)
        if not callable(fn):
            raise ExtractorValidationError(f"Entrypoint '{function_name}' is not callable.")
        return fn  # type: ignore[return-value]

    def run_crystallized(
        self,
        spec: CrystallizedExtractorSpec,
        html: str,
        url: str,
    ) -> list[dict[str, Any]]:
        """Execute a verified CrystallizedExtractorSpec deterministically at zero LLM tokens."""
        actual_hash = compute_sha256(spec.source_code)
        if actual_hash != spec.code_sha256:
            raise ExtractorSecurityError(
                f"Integrity mismatch for extractor '{spec.extractor_id}': SHA-256 changed."
            )

        extractor_fn = self.compile_extractor(spec.source_code, function_name=spec.function_name)
        records = extractor_fn(html, url)
        if not isinstance(records, list) or not all(isinstance(r, dict) for r in records):
            raise ExtractorValidationError(
                f"Extractor '{spec.extractor_id}' must return list[dict[str, Any]]."
            )
        return records

    async def discover_and_crystallize(
        self,
        domain_goal: str,
        sample_queries: list[str],
    ) -> list[CrystallizedExtractorSpec]:
        """Use System 2 to discover benchmark sources, synthesize parsers, and verify them."""
        if not sample_queries:
            raise ValueError("At least one sample query is required for source discovery.")

        candidates = await self._planner_fn(domain_goal, sample_queries)
        crystallized: list[CrystallizedExtractorSpec] = []
        primary_query = sample_queries[0]

        for source in candidates:
            sample_url = self.build_sample_url(source, primary_query)
            response = await self._crawler.fetch(
                FetchRequest(url=sample_url, domain_override=source.domain)
            )
            if response.status_code < 200 or response.status_code >= 300 or not response.content.strip():
                continue

            raw_code = await self._synthesizer_fn(source, response.content, sample_url)
            cleaned_code = self._strip_markdown_fences(raw_code)

            extractor_fn = self.compile_extractor(cleaned_code, function_name="extract_records")
            records = extractor_fn(response.content, sample_url)
            if not isinstance(records, list) or len(records) == 0:
                raise ExtractorValidationError(
                    f"Synthesized extractor for '{source.source_id}' returned zero records on sample."
                )
            if not all(isinstance(item, dict) for item in records):
                raise ExtractorValidationError(
                    f"Synthesized extractor for '{source.source_id}' returned non-dict items."
                )

            spec = CrystallizedExtractorSpec(
                extractor_id=f"ext_{source.source_id}",
                source_id=source.source_id,
                domain=source.domain,
                function_name="extract_records",
                source_code=cleaned_code,
                code_sha256=compute_sha256(cleaned_code),
                sample_url=sample_url,
                sample_records_count=len(records),
            )
            if self._sink is not None:
                maybe_awaitable = self._sink(spec)
                if maybe_awaitable is not None:
                    await maybe_awaitable

            crystallized.append(spec)

        return crystallized

    @staticmethod
    def _strip_markdown_fences(code: str) -> str:
        text = code.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            return "\n".join(lines).strip()
        return text
