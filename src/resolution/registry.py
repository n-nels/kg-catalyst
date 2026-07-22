"""Global entity registry — cross-paper view of global-scope nodes.

Built by iterating all NormalizedGraphs. Provides lookup by canonical ID
and by entity type for dedup operations.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import Literal

from pydantic import BaseModel, Field

from schemas.entities.catalyst import Catalyst
from schemas.entities.feed import FeedComposition
from schemas.entities.prep_method import PreparationMethod
from schemas.entities.support import Support
from schemas.graphs import NormalizedGraph

logger = logging.getLogger(__name__)

GlobalEntityType = Literal["support", "prep_method", "feed", "catalyst"]

GLOBAL_SCOPE_TYPES: tuple[GlobalEntityType, ...] = ("support", "prep_method", "feed", "catalyst")


class RegistryEntry(BaseModel):
    """A single entity's entry in the registry."""

    paper_id: str
    entity_type: GlobalEntityType
    canonical_id: str
    # Display name for fuzzy matching (canonical_name or method_family)
    display_name: str = Field(default="")


class EntityRegistry:
    """Accumulates global-scope entities across papers for dedup.

    Usage:
        registry = EntityRegistry()
        registry.ingest(normalized_graph_1)
        registry.ingest(normalized_graph_2)
        # Now registry supports / prep_methods / feeds / catalysts
        # are populated with entries from both papers.
    """

    def __init__(self) -> None:
        # entity_type → canonical_id → list of RegistryEntry
        self._entries: dict[GlobalEntityType, dict[str, list[RegistryEntry]]] = {
            t: defaultdict(list) for t in GLOBAL_SCOPE_TYPES
        }
        # paper_ids that have been ingested
        self._paper_ids: set[str] = set()

    # ------------------------------------------------------------------
    # Ingestion
    # ------------------------------------------------------------------

    def ingest(self, graph: NormalizedGraph) -> None:
        """Register all global-scope entities from a NormalizedGraph."""
        paper_id = graph.paper_id
        self._paper_ids.add(paper_id)

        for sup in graph.entities.supports:
            if sup.id:
                self._entries["support"][sup.id].append(
                    RegistryEntry(
                        paper_id=paper_id,
                        entity_type="support",
                        canonical_id=sup.id,
                        display_name=sup.canonical_name,
                    )
                )

        for pm in graph.entities.prep_methods:
            if pm.id:
                self._entries["prep_method"][pm.id].append(
                    RegistryEntry(
                        paper_id=paper_id,
                        entity_type="prep_method",
                        canonical_id=pm.id,
                        display_name=pm.method_family,
                    )
                )

        for feed in graph.entities.feeds:
            if feed.id:
                self._entries["feed"][feed.id].append(
                    RegistryEntry(
                        paper_id=paper_id,
                        entity_type="feed",
                        canonical_id=feed.id,
                        display_name=self._feed_display_name(feed),
                    )
                )

        for cat in graph.entities.catalysts:
            if cat.id:
                self._entries["catalyst"][cat.id].append(
                    RegistryEntry(
                        paper_id=paper_id,
                        entity_type="catalyst",
                        canonical_id=cat.id,
                        display_name=cat.canonical_name or cat.id,
                    )
                )

    # ------------------------------------------------------------------
    # Lookup
    # ------------------------------------------------------------------

    def get_entries(self, entity_type: GlobalEntityType, canonical_id: str) -> list[RegistryEntry]:
        """Get all entries for a given entity type and canonical ID."""
        return list(self._entries[entity_type].get(canonical_id, []))

    def get_canonical_ids(self, entity_type: GlobalEntityType) -> list[str]:
        """Get all known canonical IDs for an entity type."""
        return list(self._entries[entity_type].keys())

    def get_all_entries(self, entity_type: GlobalEntityType) -> list[RegistryEntry]:
        """Get all entries for an entity type across all papers."""
        result: list[RegistryEntry] = []
        for entries in self._entries[entity_type].values():
            result.extend(entries)
        return result

    def get_name_to_ids(self, entity_type: GlobalEntityType) -> dict[str, list[str]]:
        """Map display_name → list of canonical_ids for fuzzy matching."""
        name_map: dict[str, list[str]] = defaultdict(list)
        for entries in self._entries[entity_type].values():
            for entry in entries:
                if entry.display_name:
                    name_map[entry.display_name].append(entry.canonical_id)
        return dict(name_map)

    def registered_papers(self) -> set[str]:
        """Set of paper_ids that have been ingested."""
        return set(self._paper_ids)

    # ------------------------------------------------------------------
    # Mutations (called during resolution)
    # ------------------------------------------------------------------

    def merge_entries(
        self,
        entity_type: GlobalEntityType,
        old_id: str,
        new_id: str,
    ) -> list[RegistryEntry]:
        """Move all entries from old_id to new_id. Returns moved entries."""
        moved = self._entries[entity_type].pop(old_id, [])
        for entry in moved:
            entry.canonical_id = new_id
            self._entries[entity_type][new_id].append(entry)
        return moved

    def remove_entries(self, entity_type: GlobalEntityType, canonical_id: str) -> list[RegistryEntry]:
        """Remove all entries for a canonical ID. Returns removed entries."""
        return self._entries[entity_type].pop(canonical_id, [])

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _feed_display_name(feed: FeedComposition) -> str:
        """Generate a human-readable display name for a feed composition."""
        parts = sorted(
            f"{c.species}={c.mol_pct:.1f}%" for c in feed.components
        )
        return "; ".join(parts)

    def __repr__(self) -> str:
        counts = {t: sum(len(v) for v in self._entries[t].values()) for t in GLOBAL_SCOPE_TYPES}
        return f"EntityRegistry(papers={len(self._paper_ids)}, {counts})"
