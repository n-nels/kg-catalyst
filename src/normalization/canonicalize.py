"""Name canonicalization — match raw names to controlled vocabulary.

Covers:
- Support names → vocab/supports.yaml canonical names
- Prep method names → vocab/prep_methods.yaml canonical names
- Element symbols → lowercase
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Vocabulary loading
# ---------------------------------------------------------------------------

_VOCAB_DIR = Path(__file__).resolve().parents[2] / "vocab"


def _load_yaml(filename: str) -> dict[str, Any]:
    with open(_VOCAB_DIR / filename, encoding="utf-8") as f:
        return yaml.safe_load(f)


# ---------------------------------------------------------------------------
# Support canonicalization
# ---------------------------------------------------------------------------

class SupportCanonicalizer:
    """Map raw support names to canonical names via alias lookup."""

    def __init__(self) -> None:
        vocab = _load_yaml("supports.yaml")
        self._alias_to_canonical: dict[str, tuple[str, str]] = {}  # alias_lower → (canonical, family)
        for entry in vocab.get("supports", []):
            canonical = entry["canonical_name"]
            family = entry.get("family", "")
            # Index canonical name itself (case-insensitive)
            self._alias_to_canonical[canonical.lower()] = (canonical, family)
            for alias in entry.get("aliases", []):
                self._alias_to_canonical[alias.lower()] = (canonical, family)

    def canonicalize(self, name: str) -> tuple[str, str] | None:
        """Return (canonical_name, family) or None if no match found."""
        result = self._alias_to_canonical.get(name.lower().strip())
        if result is None:
            logger.debug("No canonical match for support name: %r", name)
        return result

    def canonical_names(self) -> list[str]:
        """Return all known canonical support names."""
        seen: set[str] = set()
        result: list[str] = []
        for canonical, _ in self._alias_to_canonical.values():
            if canonical not in seen:
                seen.add(canonical)
                result.append(canonical)
        return sorted(result)


# ---------------------------------------------------------------------------
# Prep method canonicalization
# ---------------------------------------------------------------------------

class PrepMethodCanonicalizer:
    """Map raw prep method names to canonical method families."""

    def __init__(self) -> None:
        vocab = _load_yaml("prep_methods.yaml")
        self._alias_to_canonical: dict[str, str] = {}  # alias_lower → canonical_name
        self._canonical_names: list[str] = []
        for entry in vocab.get("prep_methods", []):
            canonical = entry["name"]
            self._canonical_names.append(canonical)
            # Index canonical name itself
            self._alias_to_canonical[canonical.lower()] = canonical
            for alias in entry.get("aliases", []):
                self._alias_to_canonical[alias.lower()] = canonical

    def canonicalize(self, name: str) -> str | None:
        """Return canonical method family name or None if no match found."""
        result = self._alias_to_canonical.get(name.lower().strip())
        if result is None:
            logger.debug("No canonical match for prep method: %r", name)
        return result

    def canonical_names(self) -> list[str]:
        """Return all known canonical prep method names."""
        return list(self._canonical_names)


# ---------------------------------------------------------------------------
# Element canonicalization
# ---------------------------------------------------------------------------

def canonicalize_element(symbol: str) -> str:
    """Normalize element symbol to lowercase."""
    return symbol.lower().strip()
