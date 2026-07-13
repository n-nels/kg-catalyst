"""Deterministic ID generation for all node types.

Implements the specification in docs/id_spec.md v0.1.0.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any


# ---------------------------------------------------------------------------
# Slug helpers
# ---------------------------------------------------------------------------

def _doi_slug(doi: str) -> str:
    """DOI → underscore slug.  '10.1039/C2EE22190J' → '10.1039_c2ee22190j'

    Only '/' is replaced with '_'. Dots are preserved as-is.
    """
    return doi.lower().replace("/", "_")


def _text_slug(text: str, max_len: int = 64) -> str:
    """Free-text → ASCII slug.  lowercase, strip accents, non-alnum → hyphen,
    collapse repeats, strip leading/trailing hyphens, truncate to max_len."""
    text = unicodedata.normalize("NFKD", text)
    text = text.encode("ascii", "ignore").decode("ascii")
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = re.sub(r"-{2,}", "-", text)
    text = text.strip("-")
    return text[:max_len]


# ---------------------------------------------------------------------------
# Hash helpers
# ---------------------------------------------------------------------------

def _sha256_hex(data: str) -> str:
    """SHA-256 of a UTF-8 string, returned as hex."""
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _hash12(data: str) -> str:
    """First 12 hex chars of SHA-256."""
    return _sha256_hex(data)[:12]


def _hash8(data: str) -> str:
    """First 8 hex chars of SHA-256."""
    return _sha256_hex(data)[:8]


# ---------------------------------------------------------------------------
# Numeric rounding (for hash inputs)
# ---------------------------------------------------------------------------

def _round_loading(wt_pct: float) -> float:
    """Round loading to 2 decimal places."""
    return round(wt_pct, 2)


def _round_temp(temp_c: float) -> int:
    """Round temperature to nearest integer degree C."""
    return round(temp_c)


def _round_pressure(pressure_bar: float) -> float:
    """Round pressure to 2 significant figures in bar."""
    if pressure_bar == 0:
        return 0.0
    import math
    d = int(math.floor(math.log10(abs(pressure_bar)))) + 1
    factor = 10 ** (2 - d)
    return round(pressure_bar * factor) / factor


# ---------------------------------------------------------------------------
# Node ID functions
# ---------------------------------------------------------------------------

def paper_id(doi: str) -> str:
    """paper:{doi_slug}"""
    return f"paper:{_doi_slug(doi)}"


def author_id(s2_author_id: str | int) -> str:
    """author:{semantic_scholar_authorId}"""
    return f"author:{str(s2_author_id)}"


def element_id(symbol: str) -> str:
    """element:{symbol_lower}"""
    return f"element:{symbol.lower()}"


def support_id(canonical_name: str) -> str:
    """support:{canonical_slug}"""
    return f"support:{_text_slug(canonical_name)}"


def feed_id(components: list[dict[str, Any]]) -> str:
    """feed:{hash12} — composite hash over sorted component list.

    components: [{"component": "co", "mol_pct": 50.0}, ...]
    Hash input: JSON-serialized sorted list of {component, mol_pct: rounded 2dp}.
    """
    import json

    normalized = sorted(
        [{"component": c["component"], "mol_pct": round(c["mol_pct"], 2)} for c in components],
        key=lambda c: c["component"],
    )
    return f"feed:{_hash12(json.dumps(normalized, separators=(',', ':')))}"


def prep_id(method_family: str, calcination_temp_C: int, calcination_atmosphere: str, precursor_slug: str) -> str:
    """prep:{method_slug}:{param_hash8} — identity from method + calcination params."""
    import json

    slug = _text_slug(method_family)
    params = {
        "calcination_temp_C": int(calcination_temp_C),
        "calcination_atmosphere": _text_slug(calcination_atmosphere),
        "precursor_slug": _text_slug(precursor_slug),
    }
    param_hash = _hash8(json.dumps(params, sort_keys=True, separators=(",", ":")))
    return f"prep:{slug}:{param_hash}"


def catalyst_id(metals: list[dict[str, Any]], support_id_val: str) -> str:
    """catalyst:{hash12} — composition hash from metals + support.

    metals: [{"element": "pt", "role": "active", "loading_wt_pct": 5.0}, ...]
    Sorted by (role, element) ascending. loading_wt_pct rounded to 2dp.
    """
    import json

    normalized_metals = sorted(
        [
            {
                "element": m["element"].lower(),
                "role": m["role"].lower(),
                "loading_wt_pct": round(m["loading_wt_pct"], 2),
            }
            for m in metals
        ],
        key=lambda m: (m["role"], m["element"]),
    )
    payload = {
        "metals": normalized_metals,
        "support_id": support_id_val,
    }
    return f"catalyst:{_hash12(json.dumps(payload, separators=(',', ':')))}"


def reactor_id(doi: str, seq: int) -> str:
    """reactor:{doi_slug}:{seq}"""
    return f"reactor:{_doi_slug(doi)}:{seq}"


def testcond_id(doi: str, seq: int) -> str:
    """testcond:{doi_slug}:{seq}"""
    return f"testcond:{_doi_slug(doi)}:{seq}"


def experiment_id(doi: str, testcond_seq: int, seq: int) -> str:
    """exp:{doi_slug}:{testcond_seq}:{seq}"""
    return f"exp:{_doi_slug(doi)}:{testcond_seq}:{seq}"


def char_id(doi: str, technique_slug: str, seq: int) -> str:
    """char:{doi_slug}:{technique_slug}:{seq}"""
    return f"char:{_doi_slug(doi)}:{_text_slug(technique_slug)}:{seq}"


def prov_id(parent_id: str) -> str:
    """prov:{parent_id} — 1:1 with parent node."""
    return f"prov:{parent_id}"
