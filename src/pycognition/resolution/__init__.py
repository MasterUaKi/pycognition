# File: src/pycognition/resolution/__init__.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Public exports for neuro-symbolic faceted entity and condition disentanglement.
# DE: Öffentliche Exporte für neuro-symbolische facettierte Entitäts- und Zustandsauflösung.

from pycognition.resolution.facet_extractor import (
    FacetEvaluationSummary,
    SymbolicFacetExtractor,
)
from pycognition.resolution.memory import (
    ExternalAliasMirrorProtocol,
    FacetedAliasStore,
    LearnedEntityAlias,
)
from pycognition.resolution.normalizer import (
    compute_residual_tokens,
    normalize_listing_text,
    tokenize_normalized,
)
from pycognition.resolution.resolver import (
    FacetedEntityResolver,
    System2DisentanglerFn,
)
from pycognition.resolution.schemas import (
    CanonicalEntityPattern,
    ConditionSeverity,
    DisentangledEntityResult,
    ExtractedFacet,
    FacetCategory,
    FacetRule,
    ResolutionTrack,
    System2DisentanglementProposal,
)

__all__ = [
    "CanonicalEntityPattern",
    "ConditionSeverity",
    "DisentangledEntityResult",
    "ExternalAliasMirrorProtocol",
    "ExtractedFacet",
    "FacetCategory",
    "FacetEvaluationSummary",
    "FacetRule",
    "FacetedAliasStore",
    "FacetedEntityResolver",
    "LearnedEntityAlias",
    "ResolutionTrack",
    "SymbolicFacetExtractor",
    "System2DisentanglementProposal",
    "System2DisentanglerFn",
    "compute_residual_tokens",
    "normalize_listing_text",
    "tokenize_normalized",
]
