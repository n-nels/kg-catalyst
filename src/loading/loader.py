"""Graph loader — idempotent Neo4j MERGE for a single ResolvedGraph.

Public API::

    loader = GraphLoader(driver, database="neo4j")
    receipt = loader.load_paper(resolved_graph, parsed_blocks=blocks)
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Optional

from schemas.entities.catalyst import Catalyst
from schemas.entities.characterization import Characterization
from schemas.entities.experiment import Experiment
from schemas.entities.feed import FeedComposition
from schemas.entities.paper import Paper
from schemas.entities.prep_method import PreparationMethod
from schemas.entities.reactor import Reactor
from schemas.entities.support import Support
from schemas.entities.test_condition import TestCondition
from schemas.graphs import ResolvedGraph
from schemas.manifests import LoadReceipt
from schemas.parsed import ParsedBlock
from schemas.provenance import Provenance, ProvenancePointer
from schemas.versions import CANONICALIZATION_VERSION, EXTRACTION_VERSION, SCHEMA_VERSION

from .cypher import (
    EDGE_HAS_BLOCK,
    EDGE_HAS_FEED,
    EDGE_HAS_METAL,
    EDGE_HAS_PROVENANCE,
    EDGE_MEASURED_UNDER,
    EDGE_PREPARED_BY,
    EDGE_REPORTED_IN,
    EDGE_SUPPORTED_ON,
    EDGE_TESTED_IN,
    EDGE_USES_CATALYST,
    EDGE_WROTE,
    MERGE_AUTHOR,
    MERGE_CATALYST,
    MERGE_CHARACTERIZATION,
    MERGE_ELEMENT,
    MERGE_EXPERIMENT,
    MERGE_FEED,
    MERGE_PAPER,
    MERGE_PARSED_BLOCK,
    MERGE_PREP,
    MERGE_PROVENANCE,
    MERGE_REACTOR,
    MERGE_SUPPORT,
    MERGE_TESTCOND,
    ROLE_EDGE_LABEL,
    load_element_vocab,
)

logger = logging.getLogger(__name__)

# Lazy-loaded element vocabulary (symbol_lower → {symbol, name, atomic_number})
_ELEMENT_VOCAB: dict[str, dict[str, Any]] | None = None


def _get_element_vocab() -> dict[str, dict[str, Any]]:
    global _ELEMENT_VOCAB
    if _ELEMENT_VOCAB is None:
        _ELEMENT_VOCAB = load_element_vocab()
    return _ELEMENT_VOCAB


# ---------------------------------------------------------------------------
# Status priority for provenance aggregation (higher = worse)
# ---------------------------------------------------------------------------

_STATUS_PRIORITY: dict[str, int] = {
    "extracted": 0,
    "validated": 1,
    "extraction_failed": 2,
    "ambiguous": 3,
    "manual": 4,
}


# ---------------------------------------------------------------------------
# GraphLoader
# ---------------------------------------------------------------------------

class GraphLoader:
    """Idempotent Neo4j graph loader.

    Args:
        driver: ``neo4j.Driver`` instance.
        database: Neo4j database name (default ``"neo4j"``).
    """

    def __init__(self, driver: Any, database: str = "neo4j") -> None:
        self._driver = driver
        self._database = database

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load_paper(
        self,
        graph: ResolvedGraph,
        parsed_blocks: Optional[list[ParsedBlock]] = None,
    ) -> LoadReceipt:
        """Load one ResolvedGraph into Neo4j.

        Returns a ``LoadReceipt`` with merge statistics.
        """
        t0 = time.monotonic()
        doi_slug = graph.paper_id.split(":", 1)[1] if ":" in graph.paper_id else graph.paper_id

        total_nodes_created = 0
        total_nodes_updated = 0
        total_edges_created = 0
        total_edges_updated = 0

        with self._driver.session(database=self._database) as session:
            # 1. Element canonical vocabulary (from catalyst metals)
            n_c, n_u = self._load_elements(session, graph)
            total_nodes_created += n_c
            total_nodes_updated += n_u

            # 2. Paper node
            if graph.entities.experiments:
                paper_id_val = graph.entities.experiments[0].paper_id
            elif graph.entities.test_conditions:
                paper_id_val = graph.entities.test_conditions[0].paper_id
            elif graph.entities.reactors:
                paper_id_val = graph.entities.reactors[0].paper_id
            elif graph.entities.characterizations:
                paper_id_val = graph.entities.characterizations[0].paper_id
            else:
                paper_id_val = graph.paper_id

            n_c, n_u = self._load_paper_node(session, paper_id_val, graph)
            total_nodes_created += n_c
            total_nodes_updated += n_u

            # 3. ParsedBlocks (optional)
            if parsed_blocks:
                for pb in parsed_blocks:
                    n_c, n_u, e_c, e_u = self._load_parsed_block(session, pb, paper_id_val)
                    total_nodes_created += n_c
                    total_nodes_updated += n_u
                    total_edges_created += e_c
                    total_edges_updated += e_u

            # 4. Global satellites: Support, Feed, PrepMethod
            for sup in graph.entities.supports:
                n_c, n_u = self._merge_node(session, MERGE_SUPPORT, sup.id, self._support_props(sup, graph))
                total_nodes_created += n_c
                total_nodes_updated += n_u

            for feed in graph.entities.feeds:
                n_c, n_u = self._merge_node(session, MERGE_FEED, feed.id, self._feed_props(feed, graph))
                total_nodes_created += n_c
                total_nodes_updated += n_u

            for pm in graph.entities.prep_methods:
                n_c, n_u = self._merge_node(session, MERGE_PREP, pm.id, self._prep_props(pm, graph))
                total_nodes_created += n_c
                total_nodes_updated += n_u

            # 5. Catalysts + role-typed metal edges + SUPPORTED_ON + PREPARED_BY
            for cat in graph.entities.catalysts:
                n_c, n_u = self._merge_node(session, MERGE_CATALYST, cat.id, self._catalyst_props(cat, graph))
                total_nodes_created += n_c
                total_nodes_updated += n_u

                # Metal edges to Element nodes
                for metal in cat.metals:
                    elem_id = f"element:{metal.element.lower()}"
                    edge_label = ROLE_EDGE_LABEL.get(metal.role)
                    if edge_label:
                        e_c, e_u = self._run_edge(
                            session,
                            EDGE_HAS_METAL.replace("__EDGE_LABEL__", edge_label),
                            src_id=cat.id,
                            dst_id=elem_id,
                            loading_wt_pct=metal.loading_wt_pct,
                        )
                        total_edges_created += e_c
                        total_edges_updated += e_u

                # SUPPORTED_ON
                if cat.support_id:
                    e_c, e_u = self._run_edge(
                        session, EDGE_SUPPORTED_ON, src_id=cat.id, dst_id=cat.support_id,
                    )
                    total_edges_created += e_c
                    total_edges_updated += e_u

                # PREPARED_BY
                for prep_id in cat.prep_method_ids:
                    e_c, e_u = self._run_edge(
                        session, EDGE_PREPARED_BY, src_id=cat.id, dst_id=prep_id,
                    )
                    total_edges_created += e_c
                    total_edges_updated += e_u

            # 6. Reactors (paper-scoped, before TestConditions which reference them)
            for reactor in graph.entities.reactors:
                n_c, n_u = self._merge_node(session, MERGE_REACTOR, reactor.id, self._reactor_props(reactor, graph))
                total_nodes_created += n_c
                total_nodes_updated += n_u

                e_c, e_u = self._run_edge(
                    session,
                    EDGE_REPORTED_IN.replace("{src_label}", "Reactor"),
                    src_id=reactor.id,
                    dst_id=paper_id_val,
                )
                total_edges_created += e_c
                total_edges_updated += e_u

            # 7. TestConditions + HAS_FEED + TESTED_IN + REPORTED_IN
            for tc in graph.entities.test_conditions:
                n_c, n_u = self._merge_node(session, MERGE_TESTCOND, tc.id, self._testcond_props(tc, graph))
                total_nodes_created += n_c
                total_nodes_updated += n_u

                if tc.feed_id:
                    e_c, e_u = self._run_edge(
                        session, EDGE_HAS_FEED, src_id=tc.id, dst_id=tc.feed_id,
                    )
                    total_edges_created += e_c
                    total_edges_updated += e_u

                if tc.reactor_id:
                    e_c, e_u = self._run_edge(
                        session, EDGE_TESTED_IN, src_id=tc.id, dst_id=tc.reactor_id,
                    )
                    total_edges_created += e_c
                    total_edges_updated += e_u

                e_c, e_u = self._run_edge(
                    session,
                    EDGE_REPORTED_IN.replace("{src_label}", "TestCondition"),
                    src_id=tc.id,
                    dst_id=paper_id_val,
                )
                total_edges_created += e_c
                total_edges_updated += e_u

            # 8. Experiments + USES_CATALYST + MEASURED_UNDER + REPORTED_IN
            for exp in graph.entities.experiments:
                n_c, n_u = self._merge_node(session, MERGE_EXPERIMENT, exp.id, self._experiment_props(exp, graph))
                total_nodes_created += n_c
                total_nodes_updated += n_u

                if exp.catalyst_id:
                    e_c, e_u = self._run_edge(
                        session, EDGE_USES_CATALYST, src_id=exp.id, dst_id=exp.catalyst_id,
                    )
                    total_edges_created += e_c
                    total_edges_updated += e_u

                if exp.test_condition_id:
                    e_c, e_u = self._run_edge(
                        session, EDGE_MEASURED_UNDER, src_id=exp.id, dst_id=exp.test_condition_id,
                    )
                    total_edges_created += e_c
                    total_edges_updated += e_u

                e_c, e_u = self._run_edge(
                    session,
                    EDGE_REPORTED_IN.replace("{src_label}", "Experiment"),
                    src_id=exp.id,
                    dst_id=paper_id_val,
                )
                total_edges_created += e_c
                total_edges_updated += e_u

            # 9. Characterizations + REPORTED_IN
            for char in graph.entities.characterizations:
                n_c, n_u = self._merge_node(
                    session, MERGE_CHARACTERIZATION, char.id, self._char_props(char, graph),
                )
                total_nodes_created += n_c
                total_nodes_updated += n_u

                e_c, e_u = self._run_edge(
                    session,
                    EDGE_REPORTED_IN.replace("{src_label}", "Characterization"),
                    src_id=char.id,
                    dst_id=paper_id_val,
                )
                total_edges_created += e_c
                total_edges_updated += e_u

            # 10. Provenance sidecars — materialize inline pointers
            all_entities: list[Any] = (
                list(graph.entities.supports)
                + list(graph.entities.feeds)
                + list(graph.entities.prep_methods)
                + list(graph.entities.catalysts)
                + list(graph.entities.reactors)
                + list(graph.entities.test_conditions)
                + list(graph.entities.experiments)
                + list(graph.entities.characterizations)
            )
            for entity in all_entities:
                if entity.provenance_pointers:
                    prov_node = self._aggregate_provenance(entity.provenance_pointers, entity.id, paper_id_val)
                    n_c, n_u = self._merge_node(session, MERGE_PROVENANCE, prov_node.id, self._provenance_props(prov_node))
                    total_nodes_created += n_c
                    total_nodes_updated += n_u

                    # Determine source label from entity type
                    src_label = type(entity).__name__
                    e_c, e_u = self._run_edge(
                        session,
                        EDGE_HAS_PROVENANCE.replace("{src_label}", src_label),
                        src_id=entity.id,
                        dst_id=prov_node.id,
                    )
                    total_edges_created += e_c
                    total_edges_updated += e_u

        wall_time = time.monotonic() - t0

        receipt = LoadReceipt(
            paper_id=graph.paper_id,
            doi_slug=doi_slug,
            nodes_created=total_nodes_created,
            nodes_updated=total_nodes_updated,
            edges_created=total_edges_created,
            edges_updated=total_edges_updated,
            version_stamps={
                "schema_version": graph.schema_version,
                "canonicalization_version": graph.canonicalization_version,
                "extraction_version": graph.extraction_version,
            },
            wall_time_s=round(wall_time, 3),
        )

        logger.info(
            "Loaded %s: %d nodes created, %d nodes updated, "
            "%d edges created, %d edges updated (%.3fs)",
            graph.paper_id,
            receipt.nodes_created,
            receipt.nodes_updated,
            receipt.edges_created,
            receipt.edges_updated,
            receipt.wall_time_s or 0,
        )

        return receipt

    def load_batch(
        self,
        graphs: list[ResolvedGraph],
        parsed_blocks: Optional[dict[str, list[ParsedBlock]]] = None,
    ) -> list[LoadReceipt]:
        """Load multiple ResolvedGraphs.  ``parsed_blocks`` maps paper_id → blocks."""
        parsed_blocks = parsed_blocks or {}
        receipts: list[LoadReceipt] = []
        for graph in graphs:
            blocks = parsed_blocks.get(graph.paper_id)
            receipts.append(self.load_paper(graph, parsed_blocks=blocks))
        return receipts

    # ------------------------------------------------------------------
    # Element loading
    # ------------------------------------------------------------------

    def _load_elements(
        self, session: Any, graph: ResolvedGraph,
    ) -> tuple[int, int]:
        """Create Element nodes for metals referenced in catalysts."""
        vocab = _get_element_vocab()
        total_created = 0
        total_updated = 0
        seen: set[str] = set()

        for cat in graph.entities.catalysts:
            for metal in cat.metals:
                symbol_lower = metal.element.lower()
                if symbol_lower in seen:
                    continue
                seen.add(symbol_lower)

                elem_info = vocab.get(symbol_lower)
                if elem_info is None:
                    logger.warning("Element '%s' not in vocabulary, skipping", metal.element)
                    continue

                elem_id = f"element:{symbol_lower}"
                props = {
                    "id": elem_id,
                    "symbol": elem_info["symbol"],
                    "name": elem_info["name"],
                    "atomic_number": elem_info["atomic_number"],
                    "schema_version": SCHEMA_VERSION,
                }
                n_c, n_u = self._merge_node(session, MERGE_ELEMENT, elem_id, props)
                total_created += n_c
                total_updated += n_u

        return total_created, total_updated

    # ------------------------------------------------------------------
    # Paper node
    # ------------------------------------------------------------------

    def _load_paper_node(
        self, session: Any, paper_id_val: str, graph: ResolvedGraph,
    ) -> tuple[int, int]:
        """Create or update the Paper node."""
        # Paper metadata is embedded in the ResolvedGraph's paper_id.
        # The actual Paper entity fields come from the entity model.
        # Since ResolvedGraph doesn't carry a Paper entity directly,
        # we build minimal props from what's available.
        props: dict[str, Any] = {
            "id": paper_id_val,
            "schema_version": graph.schema_version,
            "canonicalization_version": graph.canonicalization_version,
            "extraction_version": graph.extraction_version,
        }
        return self._merge_node(session, MERGE_PAPER, paper_id_val, props)

    # ------------------------------------------------------------------
    # ParsedBlock loading
    # ------------------------------------------------------------------

    def _load_parsed_block(
        self, session: Any, block: ParsedBlock, paper_id_val: str,
    ) -> tuple[int, int, int, int]:
        """Create a ParsedBlock node and HAS_BLOCK edge."""
        props = {
            "id": block.block_id,
            "block_id": block.block_id,
            "paper_id": block.paper_id,
            "section": block.section,
            "byte_start": block.byte_start,
            "byte_end": block.byte_end,
            "text": block.text,
            "seq": block.seq,
            "schema_version": block.schema_version,
        }
        n_c, n_u = self._merge_node(session, MERGE_PARSED_BLOCK, block.block_id, props)

        e_c, e_u = self._run_edge(
            session, EDGE_HAS_BLOCK, src_id=paper_id_val, dst_id=block.block_id, seq=block.seq,
        )
        return n_c, n_u, e_c, e_u

    # ------------------------------------------------------------------
    # Property builders per entity type
    # ------------------------------------------------------------------

    def _support_props(self, sup: Support, graph: ResolvedGraph) -> dict[str, Any]:
        return {
            "id": sup.id,
            "canonical_name": sup.canonical_name,
            "family": sup.family,
            "schema_version": graph.schema_version,
            "canonicalization_version": graph.canonicalization_version,
            "extraction_version": graph.extraction_version,
        }

    def _feed_props(self, feed: FeedComposition, graph: ResolvedGraph) -> dict[str, Any]:
        components = [{"species": c.species, "mol_pct": c.mol_pct} for c in feed.components]
        return {
            "id": feed.id,
            "components_json": json.dumps(components, separators=(",", ":")),
            "schema_version": graph.schema_version,
            "canonicalization_version": graph.canonicalization_version,
            "extraction_version": graph.extraction_version,
        }

    def _prep_props(self, pm: PreparationMethod, graph: ResolvedGraph) -> dict[str, Any]:
        return {
            "id": pm.id,
            "method_family": pm.method_family,
            "calcination_temp_C": pm.calcination_temp_C,
            "calcination_atmosphere": pm.calcination_atmosphere,
            "precursor": pm.precursor,
            "stirring_rate_rpm": pm.stirring_rate_rpm,
            "drying_time_h": pm.drying_time_h,
            "ramp_rate_C_per_min": pm.ramp_rate_C_per_min,
            "ph": pm.ph,
            "schema_version": graph.schema_version,
            "canonicalization_version": graph.canonicalization_version,
            "extraction_version": graph.extraction_version,
        }

    def _catalyst_props(self, cat: Catalyst, graph: ResolvedGraph) -> dict[str, Any]:
        return {
            "id": cat.id,
            "composition_hash": cat.composition_hash,
            "canonical_name": cat.canonical_name,
            "support_id": cat.support_id,
            "particle_size_nm": cat.particle_size_nm,
            "bet_area_m2_per_g": cat.bet_area_m2_per_g,
            "dispersion": cat.dispersion,
            "prep_method_ids_json": json.dumps(cat.prep_method_ids),
            "schema_version": graph.schema_version,
            "canonicalization_version": graph.canonicalization_version,
            "extraction_version": graph.extraction_version,
        }

    def _reactor_props(self, reactor: Reactor, graph: ResolvedGraph) -> dict[str, Any]:
        return {
            "id": reactor.id,
            "paper_id": reactor.paper_id,
            "seq": reactor.seq,
            "type": reactor.type,
            "bed_geometry": reactor.bed_geometry,
            "dimensions": reactor.dimensions,
            "schema_version": graph.schema_version,
            "canonicalization_version": graph.canonicalization_version,
            "extraction_version": graph.extraction_version,
        }

    def _testcond_props(self, tc: TestCondition, graph: ResolvedGraph) -> dict[str, Any]:
        return {
            "id": tc.id,
            "paper_id": tc.paper_id,
            "seq": tc.seq,
            "temperature_C": tc.temperature_C,
            "pressure_bar": tc.pressure_bar,
            "space_velocity": tc.space_velocity,
            "space_velocity_type": tc.space_velocity_type,
            "feed_id": tc.feed_id,
            "reactor_id": tc.reactor_id,
            "schema_version": graph.schema_version,
            "canonicalization_version": graph.canonicalization_version,
            "extraction_version": graph.extraction_version,
        }

    def _experiment_props(self, exp: Experiment, graph: ResolvedGraph) -> dict[str, Any]:
        return {
            "id": exp.id,
            "paper_id": exp.paper_id,
            "testcond_seq": exp.testcond_seq,
            "seq": exp.seq,
            "temperature_C": exp.temperature_C,
            "conversion_pct": exp.conversion_pct,
            "selectivity_pct": exp.selectivity_pct,
            "yield_pct": exp.yield_pct,
            "time_on_stream_h": exp.time_on_stream_h,
            "catalyst_id": exp.catalyst_id,
            "test_condition_id": exp.test_condition_id,
            "schema_version": graph.schema_version,
            "canonicalization_version": graph.canonicalization_version,
            "extraction_version": graph.extraction_version,
        }

    def _char_props(self, char: Characterization, graph: ResolvedGraph) -> dict[str, Any]:
        return {
            "id": char.id,
            "paper_id": char.paper_id,
            "technique": char.technique,
            "seq": char.seq,
            "key_finding": char.key_finding,
            "crystallite_size_nm": char.crystallite_size_nm,
            "bet_surface_area_m2_per_g": char.bet_surface_area_m2_per_g,
            "particle_size_nm": char.particle_size_nm,
            "dispersion_pct": char.dispersion_pct,
            "schema_version": graph.schema_version,
            "canonicalization_version": graph.canonicalization_version,
            "extraction_version": graph.extraction_version,
        }

    # ------------------------------------------------------------------
    # Provenance materialization
    # ------------------------------------------------------------------

    def _aggregate_provenance(
        self,
        pointers: list[ProvenancePointer],
        parent_id: str,
        paper_id: str,
    ) -> Provenance:
        """Aggregate multiple ProvenancePointers into a single Provenance sidecar."""
        # Confidence: max across pointers
        confidence = max(p.confidence for p in pointers)

        # Status: worst across pointers
        worst_status = "extracted"
        for p in pointers:
            if _STATUS_PRIORITY.get(p.status, 0) > _STATUS_PRIORITY.get(worst_status, 0):
                worst_status = p.status

        # Source location: combine all block references
        locations = [
            {"block_id": p.block_id, "char_start": p.char_start, "char_end": p.char_end}
            for p in pointers
        ]
        source_location = json.dumps(locations, separators=(",", ":")) if len(locations) > 1 else (
            f"{pointers[0].block_id}:[{pointers[0].char_start}..{pointers[0].char_end})"
        )

        # Field-specific data: aggregate per field_name
        field_data: dict[str, dict[str, str | None]] = {}
        for p in pointers:
            if p.field_name:
                field_data[p.field_name] = {
                    "raw_value": p.raw_value,
                    "raw_unit": p.raw_unit,
                    "conversion_note": p.conversion_note,
                    "range_check": p.range_check,
                }

        return Provenance(
            id=f"prov:{parent_id}",
            parent_id=parent_id,
            paper_id=paper_id,
            source_location=source_location,
            confidence=confidence,
            status=worst_status,  # type: ignore[arg-type]
            raw_value=json.dumps(field_data, separators=(",", ":")) if field_data else pointers[0].raw_value,
            raw_unit=pointers[0].raw_unit if len(pointers) == 1 else None,
            conversion_note=pointers[0].conversion_note if len(pointers) == 1 else None,
            range_check=pointers[0].range_check if len(pointers) == 1 else None,
            field_name=None if len(pointers) > 1 else pointers[0].field_name,
            schema_version=SCHEMA_VERSION,
        )

    def _provenance_props(self, prov: Provenance) -> dict[str, Any]:
        return {
            "id": prov.id,
            "parent_id": prov.parent_id,
            "paper_id": prov.paper_id,
            "source_location": prov.source_location,
            "confidence": prov.confidence,
            "status": prov.status,
            "raw_value": prov.raw_value,
            "raw_unit": prov.raw_unit,
            "conversion_note": prov.conversion_note,
            "range_check": prov.range_check,
            "field_name": prov.field_name,
            "schema_version": prov.schema_version,
        }

    # ------------------------------------------------------------------
    # Low-level execution helpers
    # ------------------------------------------------------------------

    def _merge_node(
        self,
        session: Any,
        query: str,
        node_id: str,
        props: dict[str, Any],
    ) -> tuple[int, int]:
        """Run a MERGE query and return (nodes_created, nodes_updated)."""
        result = session.run(query, id=node_id, props=props)
        summary = result.consume()
        created = summary.counters.nodes_created
        # properties_set includes both new and updated nodes
        props_set = summary.counters.nodes_properties_set
        updated = max(0, props_set - created)
        return created, updated

    def _run_edge(
        self,
        session: Any,
        query: str,
        src_id: str,
        dst_id: str,
        **extra: Any,
    ) -> tuple[int, int]:
        """Run an edge MERGE query and return (edges_created, edges_updated)."""
        params: dict[str, Any] = {"src_id": src_id, "dst_id": dst_id}
        params.update(extra)
        result = session.run(query, **params)
        summary = result.consume()
        created = summary.counters.relationships_created
        props_set = summary.counters.relationships_properties_set
        updated = max(0, props_set - created)
        return created, updated
