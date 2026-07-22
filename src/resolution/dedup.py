"""Exact and fuzzy deduplication of global-scope entities.

ExactDedup: merges entries sharing the same canonical ID across papers.
FuzzyDedup: finds pairs of different canonical IDs with similar names
            (Levenshtein-based) and proposes merges above a confidence threshold.
"""

from __future__ import annotations

import difflib
import logging
from dataclasses import dataclass, field
from typing import Literal

from schemas.review import ReviewQueueEntry

from .registry import EntityRegistry, GlobalEntityType

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Candidate data structures
# ---------------------------------------------------------------------------

@dataclass
class ResolutionCandidate:
    """A proposed or confirmed merge decision."""

    entity_type: GlobalEntityType
    original_id: str
    canonical_id: str
    method: Literal["exact", "fuzzy", "manual"]
    confidence: float
    paper_id: str = ""


@dataclass
class DedupResult:
    """Output of a dedup pass."""

    candidates: list[ResolutionCandidate] = field(default_factory=list)
    review_queue: list[ReviewQueueEntry] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Fuzzy matching helper
# ---------------------------------------------------------------------------

def _name_similarity(name_a: str, name_b: str) -> float:
    """Return 0.0–1.0 similarity between two display names.

    Uses difflib.SequenceMatcher (no external dependencies).
    Comparison is case-insensitive.
    """
    a = name_a.lower().strip()
    b = name_b.lower().strip()
    if a == b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


# ---------------------------------------------------------------------------
# Exact dedup
# ---------------------------------------------------------------------------

class ExactDedup:
    """Merge entries with identical canonical IDs across papers.

    For each entity type, groups entries by canonical_id. When multiple
    papers share the same canonical_id, the first-seen paper's ID is kept
    as the canonical; all others are remapped to it.

    Content merging is not needed — identical canonical IDs imply identical
    content (support name, feed composition, catalyst metals+support, etc.).
    """

    def find_candidates(self, registry: EntityRegistry) -> DedupResult:
        """Find exact-dedup candidates across all entity types.

        Returns a DedupResult with candidates sorted by (entity_type, original_id).
        """
        result = DedupResult()

        for entity_type in ("support", "prep_method", "feed", "catalyst"):
            canonical_ids = registry.get_canonical_ids(entity_type)

            for canonical_id in canonical_ids:
                entries = registry.get_entries(entity_type, canonical_id)
                if len(entries) <= 1:
                    continue

                # Multiple papers share this canonical ID.
                # First entry is already canonical; subsequent entries
                # would be remapped — but they already have the same ID,
                # so this is a no-op in terms of ID changes.
                # However, we still log the decision for the resolution log.
                for entry in entries[1:]:
                    # Skip self-loops — same paper's entry is already canonical
                    if entry.canonical_id == canonical_id:
                        continue
                    result.candidates.append(
                        ResolutionCandidate(
                            entity_type=entity_type,
                            original_id=entry.canonical_id,
                            canonical_id=canonical_id,
                            method="exact",
                            confidence=1.0,
                            paper_id=entry.paper_id,
                        )
                    )

        return result


# ---------------------------------------------------------------------------
# Fuzzy dedup
# ---------------------------------------------------------------------------

class FuzzyDedup:
    """Find and propose merges for entities with similar but non-identical names.

    Uses Levenshtein-style similarity on display names. Above `auto_merge_threshold`
    the merge is auto-accepted; between `review_threshold` and `auto_merge_threshold`
    it goes to the human review queue; below `review_threshold` it is ignored.

    Args:
        auto_merge_threshold: Confidence at or above which merges are auto-accepted.
        review_threshold: Confidence at or above which merges go to review queue.
    """

    def __init__(
        self,
        auto_merge_threshold: float = 0.92,
        review_threshold: float = 0.70,
    ) -> None:
        if not (0.0 <= review_threshold <= auto_merge_threshold <= 1.0):
            raise ValueError(
                f"Require 0 <= review_threshold ({review_threshold}) "
                f"<= auto_merge_threshold ({auto_merge_threshold}) <= 1"
            )
        self.auto_merge_threshold = auto_merge_threshold
        self.review_threshold = review_threshold

    def find_candidates(self, registry: EntityRegistry) -> DedupResult:
        """Find fuzzy-dedup candidates across all entity types.

        Compares all pairs of different canonical IDs within each entity type.
        """
        result = DedupResult()

        for entity_type in ("support", "prep_method", "feed", "catalyst"):
            self._find_for_type(entity_type, registry, result)

        return result

    def _find_for_type(
        self,
        entity_type: GlobalEntityType,
        registry: EntityRegistry,
        result: DedupResult,
    ) -> None:
        """Find fuzzy matches for a single entity type."""
        name_to_ids = registry.get_name_to_ids(entity_type)
        canonical_ids = registry.get_canonical_ids(entity_type)

        if len(canonical_ids) < 2:
            return

        # Build list of (canonical_id, display_name) for comparison
        id_names: list[tuple[str, str]] = []
        for cid in canonical_ids:
            entries = registry.get_entries(entity_type, cid)
            # Use the first entry's display name
            display_name = entries[0].display_name if entries else cid
            id_names.append((cid, display_name))

        # Compare all pairs
        seen_pairs: set[tuple[str, str]] = set()
        for i, (id_a, name_a) in enumerate(id_names):
            for j, (id_b, name_b) in enumerate(id_names):
                if i >= j:
                    continue
                pair_key = tuple(sorted([id_a, id_b]))
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)

                similarity = _name_similarity(name_a, name_b)
                if similarity < self.review_threshold:
                    continue

                confidence = similarity

                if confidence >= self.auto_merge_threshold:
                    # Pick the shorter name as canonical (more likely to be the standard form)
                    canonical_id = id_a if len(name_a) <= len(name_b) else id_b
                    original_id = id_b if canonical_id == id_a else id_a

                    # Get paper_id from the original entry
                    orig_entries = registry.get_entries(entity_type, original_id)
                    paper_id = orig_entries[0].paper_id if orig_entries else ""

                    result.candidates.append(
                        ResolutionCandidate(
                            entity_type=entity_type,
                            original_id=original_id,
                            canonical_id=canonical_id,
                            method="fuzzy",
                            confidence=confidence,
                            paper_id=paper_id,
                        )
                    )
                    logger.info(
                        "Fuzzy auto-merge: %s %r → %r (conf=%.2f)",
                        entity_type, original_id, canonical_id, confidence,
                    )
                else:
                    # Below auto-merge threshold but above review threshold
                    orig_entries = registry.get_entries(entity_type, id_a)
                    paper_id = orig_entries[0].paper_id if orig_entries else ""

                    result.review_queue.append(
                        ReviewQueueEntry(
                            paper_id=paper_id,
                            node_id=id_a,
                            node_type=entity_type,
                            reason="ambiguous",
                            detail=(
                                f"Fuzzy match between {name_a!r} ({id_a}) "
                                f"and {name_b!r} ({id_b}) — confidence {confidence:.2f}"
                            ),
                            confidence=confidence,
                        )
                    )
                    logger.info(
                        "Fuzzy review queue: %s %r ↔ %r (conf=%.2f)",
                        entity_type, id_a, id_b, confidence,
                    )
