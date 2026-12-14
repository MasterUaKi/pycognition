# File: src/pycognition/resolution/resolver.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Neuro-symbolic dual-process entity & condition resolver (System 1 -> System 2 -> Memory).
# DE: Neuro-symbolischer Dual-Process-Entitäts- und Zustands-Resolver (System 1 -> System 2 -> Speicher).

from __future__ import annotations

import re
from typing import Awaitable, Callable

from pycognition.resolution.facet_extractor import SymbolicFacetExtractor
from pycognition.resolution.memory import FacetedAliasStore
from pycognition.resolution.normalizer import (
    compute_residual_tokens,
    normalize_listing_text,
    tokenize_normalized,
)
from pycognition.resolution.schemas import (
    CanonicalEntityPattern,
    DisentangledEntityResult,
    ExtractedFacet,
    ResolutionTrack,
    System2DisentanglementProposal,
)

System2DisentanglerFn = Callable[
    [str, str, list[ExtractedFacet]],
    Awaitable[System2DisentanglementProposal],
]


class FacetedEntityResolver:
    """Disentangles canonical entity identity from condition/risk facets across System 1 and System 2."""

    def __init__(
        self,
        *,
        catalog_patterns: list[CanonicalEntityPattern] | None = None,
        facet_extractor: SymbolicFacetExtractor | None = None,
        alias_store: FacetedAliasStore | None = None,
        system2_resolver: System2DisentanglerFn | None = None,
        min_system1_confidence: float = 0.75,
        allow_defective_items: bool = False,
    ) -> None:
        self._patterns = sorted(catalog_patterns or [], key=lambda p: p.priority)
        self._alias_store = alias_store or FacetedAliasStore(":memory:")
        self._facet_extractor = facet_extractor or SymbolicFacetExtractor(
            alias_store=self._alias_store,
            allow_defective_items=allow_defective_items,
        )
        self._system2_resolver = system2_resolver
        self._min_system1_confidence = min_system1_confidence
        self._allow_defective_items = allow_defective_items

    def register_pattern(self, pattern: CanonicalEntityPattern) -> None:
        """Register a deterministic System 1 canonical entity pattern."""
        self._patterns.append(pattern)
        self._patterns.sort(key=lambda p: p.priority)

    async def resolve(
        self,
        title: str,
        description: str = "",
        *,
        enable_system2: bool = True,
    ) -> DisentangledEntityResult:
        """Resolve canonical entity and condition facets using System 1 first and System 2 only if needed."""
        raw_text = f"{title.strip()} {description.strip()}".strip()
        normalized_text = normalize_listing_text(raw_text)
        tokens = set(tokenize_normalized(normalized_text))

        # Stage 1: Deterministic System 1 condition/defect/listing-type facet extraction (0 tokens)
        facet_summary = self._facet_extractor.extract(raw_text, normalized_text=normalized_text)
        consumed_phrases = [f.matched_phrase for f in facet_summary.facets]

        # Stage 2A: Check learned System 1 alias memory (0 tokens)
        learned_alias = self._alias_store.lookup_entity_in_text(normalized_text)
        if learned_alias is not None and learned_alias.confidence >= self._min_system1_confidence:
            consumed_phrases.append(learned_alias.normalized_phrase)
            return DisentangledEntityResult(
                raw_text=raw_text,
                normalized_text=normalized_text,
                canonical_id=learned_alias.canonical_id,
                entity_type=learned_alias.entity_type,
                display_name=learned_alias.display_name,
                extracted_attributes=dict(learned_alias.attributes),
                facets=facet_summary.facets,
                overall_condition=facet_summary.overall_condition,
                effective_value_multiplier=facet_summary.effective_value_multiplier,
                is_viable_item=facet_summary.is_viable_item,
                track=ResolutionTrack.SYSTEM_1_ALIAS_MEMORY,
                confidence=learned_alias.confidence,
                unmatched_residual_tokens=compute_residual_tokens(normalized_text, consumed_phrases),
                reasoning=f"Matched memorized alias '{learned_alias.normalized_phrase}'.",
            )

        # Stage 2B: Check deterministic catalog patterns (0 tokens)
        matched_pattern = self._match_catalog_pattern(raw_text, normalized_text, tokens)
        if matched_pattern is not None:
            consumed_phrases.extend(matched_pattern.required_tokens)
            return DisentangledEntityResult(
                raw_text=raw_text,
                normalized_text=normalized_text,
                canonical_id=matched_pattern.canonical_id,
                entity_type=matched_pattern.entity_type,
                display_name=matched_pattern.display_name,
                extracted_attributes=dict(matched_pattern.attributes),
                facets=facet_summary.facets,
                overall_condition=facet_summary.overall_condition,
                effective_value_multiplier=facet_summary.effective_value_multiplier,
                is_viable_item=facet_summary.is_viable_item,
                track=ResolutionTrack.SYSTEM_1_DETERMINISTIC,
                confidence=1.0,
                unmatched_residual_tokens=compute_residual_tokens(normalized_text, consumed_phrases),
                reasoning=f"Matched deterministic rule '{matched_pattern.canonical_id}'.",
            )

        # Stage 3: Short-circuit non-viable listings (e.g. empty box / wanted ad) before System 2
        if not facet_summary.is_viable_item:
            return DisentangledEntityResult(
                raw_text=raw_text,
                normalized_text=normalized_text,
                canonical_id=None,
                entity_type=None,
                display_name=None,
                extracted_attributes={},
                facets=facet_summary.facets,
                overall_condition=facet_summary.overall_condition,
                effective_value_multiplier=facet_summary.effective_value_multiplier,
                is_viable_item=False,
                track=ResolutionTrack.SYSTEM_1_DETERMINISTIC,
                confidence=1.0,
                unmatched_residual_tokens=compute_residual_tokens(normalized_text, consumed_phrases),
                reasoning="Short-circuited in System 1: listing disqualified by condition/listing facet.",
            )

        # Stage 4: Escalate ambiguous viable listing to System 2 and crystallize result into memory
        if enable_system2 and self._system2_resolver is not None:
            proposal = await self._system2_resolver(raw_text, normalized_text, facet_summary.facets)

            merged_facets_by_code = {f.code: f for f in facet_summary.facets}
            for new_facet in proposal.facets:
                if new_facet.code not in merged_facets_by_code:
                    merged_facets_by_code[new_facet.code] = new_facet
                    self._alias_store.remember_facet_alias(new_facet.matched_phrase, new_facet)

            final_facets = list(merged_facets_by_code.values())
            final_summary = SymbolicFacetExtractor.summarize_facets(
                final_facets,
                allow_defective_items=self._allow_defective_items,
            )

            if proposal.canonical_id and proposal.learned_alias_phrase:
                self._alias_store.remember_entity_alias(
                    proposal.learned_alias_phrase,
                    canonical_id=proposal.canonical_id,
                    entity_type=proposal.entity_type or "hardware",
                    display_name=proposal.display_name or proposal.canonical_id,
                    attributes=proposal.attributes,
                    confidence=proposal.confidence,
                )
                consumed_phrases.append(proposal.learned_alias_phrase)

            consumed_phrases.extend(f.matched_phrase for f in final_facets)
            return DisentangledEntityResult(
                raw_text=raw_text,
                normalized_text=normalized_text,
                canonical_id=proposal.canonical_id.strip().upper() if proposal.canonical_id else None,
                entity_type=proposal.entity_type,
                display_name=proposal.display_name,
                extracted_attributes=dict(proposal.attributes),
                facets=final_summary.facets,
                overall_condition=final_summary.overall_condition,
                effective_value_multiplier=final_summary.effective_value_multiplier,
                is_viable_item=final_summary.is_viable_item,
                track=ResolutionTrack.SYSTEM_2_NEURAL if proposal.canonical_id else ResolutionTrack.UNRESOLVED,
                confidence=proposal.confidence,
                unmatched_residual_tokens=compute_residual_tokens(normalized_text, consumed_phrases),
                reasoning=proposal.reasoning or "Resolved via System 2 neuro-symbolic deliberation.",
            )

        return DisentangledEntityResult(
            raw_text=raw_text,
            normalized_text=normalized_text,
            canonical_id=None,
            entity_type=None,
            display_name=None,
            extracted_attributes={},
            facets=facet_summary.facets,
            overall_condition=facet_summary.overall_condition,
            effective_value_multiplier=facet_summary.effective_value_multiplier,
            is_viable_item=facet_summary.is_viable_item,
            track=ResolutionTrack.UNRESOLVED,
            confidence=0.0,
            unmatched_residual_tokens=compute_residual_tokens(normalized_text, consumed_phrases),
            reasoning="No deterministic pattern matched and System 2 escalation was disabled or unavailable.",
        )

    def _match_catalog_pattern(
        self,
        raw_text: str,
        normalized_text: str,
        tokens: set[str],
    ) -> CanonicalEntityPattern | None:
        for pattern in self._patterns:
            neg_tokens = {normalize_listing_text(t) for t in pattern.negative_tokens if t.strip()}
            if neg_tokens and (tokens & neg_tokens):
                continue

            req_tokens = [normalize_listing_text(t) for t in pattern.required_tokens if t.strip()]
            if req_tokens and not all(req in tokens for req in req_tokens):
                continue

            if pattern.regex_patterns:
                regex_ok = any(
                    re.search(rx, raw_text, flags=re.IGNORECASE)
                    or re.search(rx, normalized_text, flags=re.IGNORECASE)
                    for rx in pattern.regex_patterns
                )
                if not regex_ok:
                    continue

            if req_tokens or pattern.regex_patterns:
                return pattern
        return None
