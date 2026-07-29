"""Retrieval engine — dual-strategy search orchestrator.

Public API::

    engine = RetrievalEngine(driver, database="neo4j", embed_fn=my_embed, config=config)
    response = engine.search("Pt/TiO2 catalysts with >80% conversion")

Two retrieval paths:
  - **Structured** (GraphRAG): embed query → vector search on Paper /
    TestCondition indexes → Cypher traversal to Experiments
  - **Narrative** (RAG): embed query → vector search on ParsedBlock index →
    ranked text chunks
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Callable, Optional

from .cypher import (
    LOOKUP_CATALYST_BY_ELEMENT,
    SEARCH_PAPER_EMBEDDING,
    SEARCH_PARSEDBLOCK_EMBEDDING,
    SEARCH_TESTCONDITION_EMBEDDING,
)
from .models import (
    NarrativeResult,
    SearchProvenance,
    SearchResponse,
    StructuredResult,
)
from .router import Strategy, route as heuristic_route

logger = logging.getLogger(__name__)

# Type alias for injectable embedding function
EmbedFn = Callable[[list[str]], list[list[float]]]


# ---------------------------------------------------------------------------
# Helpers to build result objects from Neo4j records (dicts)
# ---------------------------------------------------------------------------


def _build_metals_description(metals_list: list[dict[str, Any]]) -> Optional[str]:
    """Build a human-readable metal description from a list of metal dicts.

    Each dict has keys: element, role, loading_wt_pct (optional).
    """
    if not metals_list:
        return None
    parts: list[str] = []
    for m in metals_list:
        elem = m.get("element", "?")
        role = m.get("role", "HAS_ACTIVE_METAL")
        loading = m.get("loading_wt_pct")
        if loading is not None:
            parts.append(f"{loading} wt% {elem} ({role})")
        else:
            parts.append(f"{elem} ({role})")
    return ", ".join(parts)


def _build_feed_description(components_json: Any) -> Optional[str]:
    """Parse components_json and build a human-readable feed description."""
    if not components_json:
        return None
    try:
        if isinstance(components_json, str):
            components = json.loads(components_json)
        else:
            components = components_json
        feed_parts: list[str] = []
        for c in components:
            species = c.get("species", "?")
            mol_pct = c.get("mol_pct")
            if mol_pct is not None:
                feed_parts.append(f"{species} {mol_pct}%")
            else:
                feed_parts.append(species)
        return ", ".join(feed_parts) if feed_parts else None
    except (json.JSONDecodeError, TypeError, ValueError):
        return None


def _provenance_from_record(record: dict[str, Any]) -> Optional[SearchProvenance]:
    """Extract SearchProvenance from a Neo4j record if any provenance fields exist."""
    source_loc = record.get("provenance_source_location")
    if not source_loc:
        return None
    return SearchProvenance(
        source_location=str(source_loc) if source_loc else None,
        confidence=record.get("provenance_confidence"),
        raw_value=record.get("provenance_raw_value"),
        raw_unit=record.get("provenance_raw_unit"),
        field_name=record.get("provenance_field_name"),
    )


def _record_to_structured(
    record: dict[str, Any],
    match_source: str,
) -> Optional[StructuredResult]:
    """Convert a Neo4j record dict to a StructuredResult, or None if no experiment."""
    experiment_id = record.get("experiment_id")
    if not experiment_id:
        return None

    metals_list = record.get("metals_list") or []

    return StructuredResult(
        experiment_id=str(experiment_id),
        paper_id=str(record.get("paper_id", "")),
        paper_title=record.get("paper_title"),
        catalyst_id=record.get("catalyst_id"),
        catalyst_name=record.get("catalyst_name"),
        support_name=record.get("support_name"),
        metals=_build_metals_description(metals_list),
        test_condition_id=record.get("test_condition_id"),
        temperature_C=record.get("temperature_C"),
        pressure_bar=record.get("pressure_bar"),
        space_velocity=record.get("space_velocity"),
        space_velocity_type=record.get("space_velocity_type"),
        feed_description=_build_feed_description(record.get("feed_components_json")),
        conversion_pct=record.get("conversion_pct"),
        selectivity_pct=record.get("selectivity_pct"),
        yield_pct=record.get("yield_pct"),
        time_on_stream_h=record.get("time_on_stream_h"),
        score=float(record.get("score", 0)),
        match_source=match_source,  # type: ignore[arg-type]
        provenance=_provenance_from_record(record),
    )


# ---------------------------------------------------------------------------
# RetrievalEngine
# ---------------------------------------------------------------------------


class RetrievalEngine:
    """Dual-strategy retrieval engine.

    Args:
        driver: ``neo4j.Driver`` instance.
        database: Neo4j database name (default ``"neo4j"``).
        embed_fn: Callable ``(texts: list[str]) → list[list[float]]`` that
            embeds text into vectors.  Must be provided by the caller.
        route_fn: Optional callable ``(query: str) → Strategy`` for query
            classification.  Defaults to :func:`.router.route` (heuristic).
        config: Optional config dict (currently unused, reserved).
    """

    def __init__(
        self,
        driver: Any,
        database: str = "neo4j",
        embed_fn: EmbedFn | None = None,
        route_fn: Callable[[str], Strategy] | None = None,
        config: dict[str, Any] | None = None,
    ) -> None:
        self._driver = driver
        self._database = database
        self._embed_fn = embed_fn
        self._route_fn = route_fn or heuristic_route

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def search(
        self,
        query: str,
        top_k: int = 10,
    ) -> SearchResponse:
        """Search using the appropriate strategy determined by the query router.

        Args:
            query: Natural-language query.
            top_k: Maximum results per retrieval path.

        Returns:
            A :class:`SearchResponse` with results from one or both paths.
        """
        t0 = time.monotonic()
        strategy = self._route_fn(query)

        structured_results: list[StructuredResult] = []
        narrative_results: list[NarrativeResult] = []

        if strategy in ("structured", "hybrid"):
            structured_results = self.search_structured(query, top_k=top_k)

        if strategy in ("narrative", "hybrid"):
            narrative_results = self.search_narrative(query, top_k=top_k)

        wall_time = time.monotonic() - t0

        return SearchResponse(
            query=query,
            strategy=strategy,
            structured_results=structured_results,
            narrative_results=narrative_results,
            wall_time_s=round(wall_time, 3),
        )

    def search_structured(
        self,
        query: str,
        top_k: int = 10,
    ) -> list[StructuredResult]:
        """Structured (GraphRAG) path: semantic search → Experiment traversal.

        Performs vector search on both Paper and TestCondition indexes,
        then traverses to linked Experiments with full quantitative data.

        Args:
            query: Natural-language query.  Will be embedded if ``embed_fn``
                is configured.
            top_k: Maximum results per index.
        """
        query_embedding = self._embed(query)
        if query_embedding is None:
            return []

        seen: set[str] = set()
        results: list[StructuredResult] = []

        with self._driver.session(database=self._database) as session:
            # Paper embedding search
            paper_records = self._fetch(
                session, SEARCH_PAPER_EMBEDDING,
                query_embedding=query_embedding,
                top_k=top_k,
            )
            for rec in paper_records:
                item = _record_to_structured(rec, match_source="paper")
                if item and item.experiment_id not in seen:
                    seen.add(item.experiment_id)
                    results.append(item)

            # TestCondition embedding search
            tc_records = self._fetch(
                session, SEARCH_TESTCONDITION_EMBEDDING,
                query_embedding=query_embedding,
                top_k=top_k,
            )
            for rec in tc_records:
                item = _record_to_structured(rec, match_source="testcondition")
                if item and item.experiment_id not in seen:
                    seen.add(item.experiment_id)
                    results.append(item)

        results.sort(key=lambda r: r.score, reverse=True)
        return results[:top_k]

    def search_narrative(
        self,
        query: str,
        top_k: int = 10,
    ) -> list[NarrativeResult]:
        """Narrative (RAG) path: semantic search on ParsedBlock embeddings.

        Returns ranked text chunks with paper and section metadata.

        Args:
            query: Natural-language query.  Will be embedded if ``embed_fn``
                is configured.
            top_k: Maximum results.
        """
        query_embedding = self._embed(query)
        if query_embedding is None:
            return []

        with self._driver.session(database=self._database) as session:
            records = self._fetch(
                session, SEARCH_PARSEDBLOCK_EMBEDDING,
                query_embedding=query_embedding,
                top_k=top_k,
            )

        results: list[NarrativeResult] = []
        for rec in records:
            block_id = rec.get("block_id")
            text = rec.get("text")
            if not block_id or not text:
                continue
            results.append(
                NarrativeResult(
                    block_id=str(block_id),
                    paper_id=str(rec.get("paper_id", "")),
                    paper_title=rec.get("paper_title"),
                    section=str(rec.get("section", "other")),
                    text=str(text),
                    score=float(rec.get("score", 0)),
                )
            )

        return results[:top_k]

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _embed(self, text: str) -> list[float] | None:
        """Embed a single text string.

        Returns ``None`` if no ``embed_fn`` is configured.
        """
        if self._embed_fn is None:
            logger.warning("No embed_fn configured — returning empty results")
            return None
        results = self._embed_fn([text])
        if results:
            return results[0]
        return None

    def _fetch(
        self, session: Any, query: str, **params: Any,
    ) -> list[dict[str, Any]]:
        """Execute a Cypher query and return records as list of dicts."""
        result = session.run(query, **params)
        return [dict(record) for record in result]
