# File: src/pycognition/resolution/facet_extractor.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Deterministic System 1 extractor for condition, completeness, logistics, and listing-type facets.
# DE: Deterministischer System-1-Extraktor für Zustands-, Vollständigkeits-, Logistik- und Angebotsfacetten.

from __future__ import annotations

import re
from dataclasses import dataclass

from pycognition.resolution.memory import FacetedAliasStore
from pycognition.resolution.normalizer import normalize_listing_text
from pycognition.resolution.schemas import (
    ConditionSeverity,
    ExtractedFacet,
    FacetRule,
)

_SEVERITY_RANK: dict[ConditionSeverity, int] = {
    ConditionSeverity.INTACT: 0,
    ConditionSeverity.MINOR_COSMETIC: 1,
    ConditionSeverity.INCOMPLETE_ACCESSORIES: 2,
    ConditionSeverity.UNVERIFIED_FUNCTION: 3,
    ConditionSeverity.DEFECTIVE_FOR_PARTS: 4,
    ConditionSeverity.NON_PRODUCT_ITEM: 5,
}


@dataclass(frozen=True, slots=True)
class FacetEvaluationSummary:
    """Aggregated condition and valuation impact computed from extracted facets."""

    facets: list[ExtractedFacet]
    overall_condition: ConditionSeverity
    effective_value_multiplier: float
    is_viable_item: bool


class SymbolicFacetExtractor:
    """Applies deterministic rules and learned facet aliases to isolate condition and risk signals."""

    def __init__(
        self,
        rules: list[FacetRule] | None = None,
        alias_store: FacetedAliasStore | None = None,
        allow_defective_items: bool = False,
    ) -> None:
        self._rules = sorted(rules or [], key=lambda r: r.priority)
        self._alias_store = alias_store
        self._allow_defective_items = allow_defective_items

    def register_rule(self, rule: FacetRule) -> None:
        """Add a deterministic FacetRule and maintain priority ordering."""
        self._rules.append(rule)
        self._rules.sort(key=lambda r: r.priority)

    def extract(self, raw_text: str, normalized_text: str | None = None) -> FacetEvaluationSummary:
        """Extract all matching facets from text and compute aggregate severity and value multiplier."""
        norm = normalize_listing_text(raw_text) if normalized_text is None else normalized_text
        padded_norm = f" {norm} "
        by_code: dict[str, ExtractedFacet] = {}

        # 1. Evaluate deterministic FacetRules
        for rule in self._rules:
            matched_phrase = self._match_rule_phrase(rule, raw_text, norm, padded_norm)
            if matched_phrase is None:
                continue

            candidate = ExtractedFacet(
                facet_id=f"facet_{rule.rule_id}",
                category=rule.category,
                code=rule.code,
                severity=rule.severity,
                matched_phrase=matched_phrase,
                value_multiplier=rule.value_multiplier,
                is_disqualifying=rule.is_disqualifying,
                confidence=1.0,
            )
            self._merge_facet(by_code, candidate)

        # 2. Evaluate learned slang facets from SQLite memory
        if self._alias_store is not None:
            for learned in self._alias_store.match_learned_facets(norm):
                self._merge_facet(by_code, learned)

        facets = list(by_code.values())
        return self.summarize_facets(facets, allow_defective_items=self._allow_defective_items)

    @staticmethod
    def _match_rule_phrase(
        rule: FacetRule,
        raw_text: str,
        norm_text: str,
        padded_norm: str,
    ) -> str | None:
        for pattern in rule.patterns:
            if rule.is_regex:
                match = re.search(pattern, raw_text, flags=re.IGNORECASE)
                if match:
                    return match.group(0).strip()
                match_norm = re.search(pattern, norm_text, flags=re.IGNORECASE)
                if match_norm:
                    return match_norm.group(0).strip()
            else:
                norm_pat = normalize_listing_text(pattern)
                if norm_pat and f" {norm_pat} " in padded_norm:
                    return norm_pat
        return None

    @staticmethod
    def _merge_facet(by_code: dict[str, ExtractedFacet], candidate: ExtractedFacet) -> None:
        existing = by_code.get(candidate.code)
        if existing is None:
            by_code[candidate.code] = candidate
            return
        # Keep the more conservative (harsher) severity / lower multiplier
        if (
            _SEVERITY_RANK[candidate.severity] > _SEVERITY_RANK[existing.severity]
            or candidate.value_multiplier < existing.value_multiplier
            or (candidate.is_disqualifying and not existing.is_disqualifying)
        ):
            by_code[candidate.code] = candidate

    @staticmethod
    def summarize_facets(
        facets: list[ExtractedFacet],
        *,
        allow_defective_items: bool = False,
    ) -> FacetEvaluationSummary:
        """Compute aggregate severity, value multiplier, and listing viability."""
        if not facets:
            return FacetEvaluationSummary(
                facets=[],
                overall_condition=ConditionSeverity.INTACT,
                effective_value_multiplier=1.0,
                is_viable_item=True,
            )

        worst_severity = ConditionSeverity.INTACT
        multiplier = 1.0
        has_disqualifying = False

        for facet in facets:
            if _SEVERITY_RANK[facet.severity] > _SEVERITY_RANK[worst_severity]:
                worst_severity = facet.severity
            multiplier *= facet.value_multiplier
            if facet.is_disqualifying:
                has_disqualifying = True

        clamped_multiplier = round(max(0.0, min(1.5, multiplier)), 4)

        if worst_severity == ConditionSeverity.NON_PRODUCT_ITEM or has_disqualifying:
            viable = False
        elif worst_severity == ConditionSeverity.DEFECTIVE_FOR_PARTS and not allow_defective_items:
            viable = False
        else:
            viable = True

        return FacetEvaluationSummary(
            facets=facets,
            overall_condition=worst_severity,
            effective_value_multiplier=clamped_multiplier,
            is_viable_item=viable,
        )
