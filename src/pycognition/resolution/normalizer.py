# File: src/pycognition/resolution/normalizer.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Deterministic text normalization and hardware-aware tokenization utilities.
# DE: Deterministische Textnormalisierung und hardwarebewusste Tokenisierungsfunktionen.

from __future__ import annotations

import re
import unicodedata

_NON_ALNUM_RE = re.compile(r"[^0-9a-zA-ZäöüßÄÖÜ]+")
_DIGIT_ALPHA_BOUNDARY_RE = re.compile(r"(\d)([a-zA-Zäöüß]+)")
_ALPHA_DIGIT_BOUNDARY_RE = re.compile(r"([a-zA-Zäöüß]+)(\d)")
_WHITESPACE_RE = re.compile(r"\s+")

_STOP_TOKENS: frozenset[str] = frozenset(
    {
        "der",
        "die",
        "das",
        "und",
        "mit",
        "für",
        "fuer",
        "von",
        "im",
        "in",
        "an",
        "zu",
        "zum",
        "zur",
        "ein",
        "eine",
        "einen",
        "verkaufe",
        "biete",
        "hier",
        "top",
        "zustand",
        "preis",
        "vb",
        "festpreis",
    }
)


def normalize_listing_text(text: str) -> str:
    """Normalize noisy listing text while separating glued model suffixes (e.g. '4070Ti' -> '4070 ti')."""
    if not text:
        return ""
    folded = unicodedata.normalize("NFKC", text).lower()
    separated = _NON_ALNUM_RE.sub(" ", folded)
    separated = _DIGIT_ALPHA_BOUNDARY_RE.sub(r"\1 \2", separated)
    separated = _ALPHA_DIGIT_BOUNDARY_RE.sub(r"\1 \2", separated)
    return _WHITESPACE_RE.sub(" ", separated).strip()


def tokenize_normalized(normalized_text: str) -> list[str]:
    """Split already-normalized text into ordered tokens."""
    if not normalized_text:
        return []
    return [tok for tok in normalized_text.split(" ") if tok]


def compute_residual_tokens(
    normalized_text: str,
    consumed_phrases: list[str],
) -> list[str]:
    """Return informative tokens remaining after removing matched SKU and facet phrases."""
    consumed_tokens: set[str] = set()
    for phrase in consumed_phrases:
        for tok in tokenize_normalized(normalize_listing_text(phrase)):
            consumed_tokens.add(tok)

    residuals: list[str] = []
    for tok in tokenize_normalized(normalized_text):
        if tok in consumed_tokens or tok in _STOP_TOKENS:
            continue
        if len(tok) == 1 and not tok.isdigit():
            continue
        residuals.append(tok)
    return residuals
