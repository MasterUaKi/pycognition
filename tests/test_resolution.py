# File: tests/test_resolution.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Unit tests for pycognition.resolution faceted SKU and defect disentanglement.
# DE: Komponententests für pycognition.resolution facettierte SKU- und Defekt-Trennung.

from __future__ import annotations

from pathlib import Path

import pytest

from pycognition.resolution import (
    CanonicalEntityPattern,
    ConditionSeverity,
    ExtractedFacet,
    FacetCategory,
    FacetRule,
    FacetedAliasStore,
    FacetedEntityResolver,
    ResolutionTrack,
    SymbolicFacetExtractor,
    System2DisentanglementProposal,
    normalize_listing_text,
)


def _build_sample_rules() -> list[FacetRule]:
    return [
        FacetRule(
            rule_id="ovp_only",
            category=FacetCategory.LISTING_TYPE,
            code="OVP_ONLY",
            severity=ConditionSeverity.NON_PRODUCT_ITEM,
            patterns=["nur ovp", "ovp ohne karte", "leerkarton"],
            value_multiplier=0.0,
            is_disqualifying=True,
            priority=10,
        ),
        FacetRule(
            rule_id="defective_bastler",
            category=FacetCategory.CONDITION,
            code="DEFECTIVE",
            severity=ConditionSeverity.DEFECTIVE_FOR_PARTS,
            patterns=["defekt", "bastler", "für bastler", "fuer bastler", "kein bild"],
            value_multiplier=0.35,
            is_disqualifying=False,
            priority=20,
        ),
        FacetRule(
            rule_id="missing_psu",
            category=FacetCategory.COMPLETENESS,
            code="NO_PSU",
            severity=ConditionSeverity.INCOMPLETE_ACCESSORIES,
            patterns=["ohne netzteil", "ohne kabel"],
            value_multiplier=0.88,
            is_disqualifying=False,
            priority=30,
        ),
        FacetRule(
            rule_id="pickup_only",
            category=FacetCategory.LOGISTICS,
            code="PICKUP_ONLY",
            severity=ConditionSeverity.INTACT,
            patterns=["nur abholung", "kein versand"],
            value_multiplier=0.95,
            is_disqualifying=False,
            priority=40,
        ),
    ]


def _build_sample_catalog() -> list[CanonicalEntityPattern]:
    return [
        CanonicalEntityPattern(
            canonical_id="GPU_NVIDIA_RTX_4070_TI_12GB",
            entity_type="gpu",
            display_name="NVIDIA GeForce RTX 4070 Ti 12GB",
            required_tokens=["rtx", "4070", "ti"],
            negative_tokens=["super"],
            attributes={"brand": "NVIDIA", "vram_gb": 12},
            priority=10,
        ),
        CanonicalEntityPattern(
            canonical_id="GPU_NVIDIA_RTX_4070_12GB",
            entity_type="gpu",
            display_name="NVIDIA GeForce RTX 4070 12GB",
            required_tokens=["rtx", "4070"],
            negative_tokens=["ti", "super"],
            attributes={"brand": "NVIDIA", "vram_gb": 12},
            priority=20,
        ),
    ]


def test_normalize_listing_text_separates_glued_model_suffixes() -> None:
    norm = normalize_listing_text("ASUS TUF RTX4070Ti 12GB GDDR6X - Top Zustand!")
    assert norm == "asus tuf rtx 4070 ti 12 gb gddr 6 x top zustand"


@pytest.mark.asyncio
async def test_disentangles_canonical_sku_from_defect_and_completeness_facets() -> None:
    extractor = SymbolicFacetExtractor(rules=_build_sample_rules(), allow_defective_items=False)
    resolver = FacetedEntityResolver(
        catalog_patterns=_build_sample_catalog(),
        facet_extractor=extractor,
        allow_defective_items=False,
    )

    # 1. Intact GPU with pickup-only logistics facet
    intact = await resolver.resolve(
        "MSI Ventus RTX 4070 12GB",
        "Voll funktionsfähig, nur Abholung in Vechta.",
    )
    assert intact.canonical_id == "GPU_NVIDIA_RTX_4070_12GB"
    assert intact.overall_condition == ConditionSeverity.INTACT
    assert intact.is_viable_item is True
    assert intact.effective_value_multiplier == 0.95
    assert intact.track == ResolutionTrack.SYSTEM_1_DETERMINISTIC

    # 2. Same SKU, but defective ("für Bastler") -> same canonical_id, marked non-viable
    broken = await resolver.resolve(
        "Gigabyte RTX4070Ti 12GB für Bastler / defekt",
        "Lüfter drehen, kein Bild.",
    )
    assert broken.canonical_id == "GPU_NVIDIA_RTX_4070_TI_12GB"
    assert broken.overall_condition == ConditionSeverity.DEFECTIVE_FOR_PARTS
    assert broken.is_viable_item is False
    assert broken.effective_value_multiplier == 0.35


@pytest.mark.asyncio
async def test_short_circuits_non_product_box_listing_without_system2_tokens() -> None:
    system2_calls = 0

    async def expensive_system2(
        raw_text: str,
        normalized_text: str,
        facets: list[ExtractedFacet],
    ) -> System2DisentanglementProposal:
        nonlocal system2_calls
        system2_calls += 1
        return System2DisentanglementProposal(canonical_id="SHOULD_NOT_RUN")

    extractor = SymbolicFacetExtractor(rules=_build_sample_rules())
    resolver = FacetedEntityResolver(
        catalog_patterns=[],
        facet_extractor=extractor,
        system2_resolver=expensive_system2,
    )

    res = await resolver.resolve(
        "NVIDIA RTX 5090 Founders Edition - NUR OVP / Leerkarton!",
        "Keine Grafikkarte enthalten, nur Sammlerbox.",
    )
    assert res.overall_condition == ConditionSeverity.NON_PRODUCT_ITEM
    assert res.is_viable_item is False
    assert res.effective_value_multiplier == 0.0
    assert system2_calls == 0


@pytest.mark.asyncio
async def test_system2_learns_unknown_sku_and_slang_into_system1_memory(tmp_path: Path) -> None:
    store = FacetedAliasStore(tmp_path / "aliases.sqlite")
    system2_calls = 0

    async def mock_system2(
        raw_text: str,
        normalized_text: str,
        facets: list[ExtractedFacet],
    ) -> System2DisentanglementProposal:
        nonlocal system2_calls
        system2_calls += 1
        return System2DisentanglementProposal(
            canonical_id="LAPTOP_LENOVO_THINKPAD_T14_G3_AMD",
            entity_type="laptop",
            display_name="Lenovo ThinkPad T14 Gen 3 AMD",
            attributes={"brand": "Lenovo", "series": "ThinkPad T14", "gen": 3, "cpu_vendor": "AMD"},
            facets=[
                ExtractedFacet(
                    facet_id="s2_bios_lock",
                    category=FacetCategory.RISK,
                    code="BIOS_LOCKED",
                    severity=ConditionSeverity.DEFECTIVE_FOR_PARTS,
                    matched_phrase="supervisor passwort gesetzt",
                    value_multiplier=0.45,
                    is_disqualifying=True,
                    confidence=0.95,
                )
            ],
            learned_alias_phrase="thinkpad t14 g3 amd",
            confidence=0.94,
            reasoning="Identified ThinkPad T14 Gen 3 AMD with BIOS supervisor password lock.",
        )

    try:
        extractor = SymbolicFacetExtractor(rules=_build_sample_rules(), alias_store=store)
        resolver = FacetedEntityResolver(
            catalog_patterns=_build_sample_catalog(),
            facet_extractor=extractor,
            alias_store=store,
            system2_resolver=mock_system2,
        )

        # First encounter: escalated to System 2 (1 LLM call)
        first = await resolver.resolve(
            "Lenovo ThinkPad T14 G3 AMD Ryzen 7 Pro",
            "Hinweis: Supervisor Passwort gesetzt, sonst top.",
        )
        assert system2_calls == 1
        assert first.track == ResolutionTrack.SYSTEM_2_NEURAL
        assert first.canonical_id == "LAPTOP_LENOVO_THINKPAD_T14_G3_AMD"
        assert first.is_viable_item is False

        # Second encounter with another listing: resolved purely in System 1 (0 LLM calls)
        second = await resolver.resolve(
            "ThinkPad T14 G3 AMD 32GB 1TB SSD",
            "Voll funktionsfähig inklusive Netzteil.",
        )
        assert system2_calls == 1
        assert second.track == ResolutionTrack.SYSTEM_1_ALIAS_MEMORY
        assert second.canonical_id == "LAPTOP_LENOVO_THINKPAD_T14_G3_AMD"
        assert second.is_viable_item is True
        assert second.effective_value_multiplier == 1.0
    finally:
        store.close()
