"""Tests for GRAPH_LOADING — src/loading/ package."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, call, patch

import pytest

# Allow imports from project root
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from schemas.entities.catalyst import Catalyst, MetalEdge
from schemas.entities.characterization import Characterization
from schemas.entities.experiment import Experiment
from schemas.entities.feed import FeedComponent, FeedComposition
from schemas.entities.prep_method import PreparationMethod
from schemas.entities.reactor import Reactor
from schemas.entities.support import Support
from schemas.entities.test_condition import TestCondition
from schemas.graphs import EntitySet, ResolvedGraph
from schemas.manifests import LoadReceipt
from schemas.parsed import ParsedBlock
from schemas.provenance import ProvenancePointer
from schemas.versions import CANONICALIZATION_VERSION, EXTRACTION_VERSION, SCHEMA_VERSION

from src.loading.cypher import (
    ROLE_EDGE_LABEL,
    load_element_vocab,
)
from src.loading.loader import GraphLoader, _get_element_vocab


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_prov(block_id: str = "paper:doc1:block:1", field: str | None = None, **kw) -> ProvenancePointer:
    return ProvenancePointer(
        block_id=block_id,
        char_start=kw.get("char_start", 0),
        char_end=kw.get("char_end", 10),
        confidence=kw.get("confidence", 0.9),
        status=kw.get("status", "extracted"),
        field_name=field,
        raw_value=kw.get("raw_value"),
        raw_unit=kw.get("raw_unit"),
        conversion_note=kw.get("conversion_note"),
        range_check=kw.get("range_check"),
    )


def _make_support(name: str = "TiO2", **kw) -> Support:
    return Support(
        id=kw.get("id", f"support:{name.lower().replace(' ', '-')}"),
        canonical_name=name,
        family=kw.get("family", "oxide"),
        provenance_pointers=kw.get("provenance_pointers", [_make_prov()]),
    )


def _make_feed(species: list[tuple[str, float]] | None = None, **kw) -> FeedComposition:
    species = species or [("NO", 5.0), ("NH3", 5.0), ("O2", 10.0), ("N2", 80.0)]
    components = [FeedComponent(species=s, mol_pct=m) for s, m in species]
    return FeedComposition(
        id=kw.get("id", "feed:test1234abcd"),
        components=components,
        provenance_pointers=kw.get("provenance_pointers", [_make_prov()]),
    )


def _make_prep(family: str = "incipient-wetness", **kw) -> PreparationMethod:
    return PreparationMethod(
        id=kw.get("id", "prep:incipient-wetness:a1b2c3d4"),
        method_family=family,
        calcination_temp_C=kw.get("calcination_temp_C", 500),
        calcination_atmosphere=kw.get("calcination_atmosphere", "air"),
        precursor=kw.get("precursor", "H2PtCl6"),
        provenance_pointers=kw.get("provenance_pointers", [_make_prov()]),
    )


def _make_catalyst(**kw) -> Catalyst:
    return Catalyst(
        id=kw.get("id", "catalyst:abc123def456"),
        composition_hash=kw.get("composition_hash", "abc123def456"),
        canonical_name=kw.get("canonical_name", "5%Pt/TiO2"),
        support_id=kw.get("support_id", "support:tio2"),
        metals=kw.get("metals", [
            MetalEdge(element="pt", role="active", loading_wt_pct=5.0),
        ]),
        prep_method_ids=kw.get("prep_method_ids", ["prep:incipient-wetness:a1b2c3d4"]),
        particle_size_nm=kw.get("particle_size_nm"),
        bet_area_m2_per_g=kw.get("bet_area_m2_per_g"),
        dispersion=kw.get("dispersion"),
        provenance_pointers=kw.get("provenance_pointers", [_make_prov()]),
    )


def _make_reactor(**kw) -> Reactor:
    return Reactor(
        id=kw.get("id", "reactor:doc1:1"),
        paper_id=kw.get("paper_id", "paper:doc1"),
        seq=kw.get("seq", 1),
        type=kw.get("type", "fixed-bed"),
        provenance_pointers=kw.get("provenance_pointers", [_make_prov()]),
    )


def _make_testcond(**kw) -> TestCondition:
    return TestCondition(
        id=kw.get("id", "testcond:doc1:1"),
        paper_id=kw.get("paper_id", "paper:doc1"),
        seq=kw.get("seq", 1),
        temperature_C=kw.get("temperature_C", 300),
        pressure_bar=kw.get("pressure_bar", 1.0),
        space_velocity=kw.get("space_velocity", 50000.0),
        space_velocity_type=kw.get("space_velocity_type", "GHSV"),
        feed_id=kw.get("feed_id", "feed:test1234abcd"),
        reactor_id=kw.get("reactor_id", "reactor:doc1:1"),
        provenance_pointers=kw.get("provenance_pointers", [_make_prov()]),
    )


def _make_experiment(**kw) -> Experiment:
    return Experiment(
        id=kw.get("id", "exp:doc1:1:1"),
        paper_id=kw.get("paper_id", "paper:doc1"),
        testcond_seq=kw.get("testcond_seq", 1),
        seq=kw.get("seq", 1),
        temperature_C=kw.get("temperature_C", 300),
        conversion_pct=kw.get("conversion_pct", 85.0),
        selectivity_pct=kw.get("selectivity_pct", 90.0),
        yield_pct=kw.get("yield_pct", 76.5),
        time_on_stream_h=kw.get("time_on_stream_h", 10.0),
        catalyst_id=kw.get("catalyst_id", "catalyst:abc123def456"),
        test_condition_id=kw.get("test_condition_id", "testcond:doc1:1"),
        provenance_pointers=kw.get("provenance_pointers", [_make_prov()]),
    )


def _make_char(**kw) -> Characterization:
    return Characterization(
        id=kw.get("id", "char:doc1:xrd:1"),
        paper_id=kw.get("paper_id", "paper:doc1"),
        technique=kw.get("technique", "xrd"),
        seq=kw.get("seq", 1),
        key_finding=kw.get("key_finding", "anatase phase confirmed"),
        crystallite_size_nm=kw.get("crystallite_size_nm", 12.5),
        provenance_pointers=kw.get("provenance_pointers", [_make_prov()]),
    )


def _make_resolved_graph(**kw) -> ResolvedGraph:
    """Build a ResolvedGraph with typical entities for testing."""
    return ResolvedGraph(
        paper_id=kw.get("paper_id", "paper:doc1"),
        extraction_version=EXTRACTION_VERSION,
        canonicalization_version=CANONICALIZATION_VERSION,
        schema_version=SCHEMA_VERSION,
        entities=kw.get("entities", EntitySet(
            supports=[_make_support()],
            feeds=[_make_feed()],
            prep_methods=[_make_prep()],
            catalysts=[_make_catalyst()],
            reactors=[_make_reactor()],
            test_conditions=[_make_testcond()],
            experiments=[_make_experiment()],
            characterizations=[_make_char()],
        )),
        resolution_decisions=kw.get("resolution_decisions", []),
    )


def _make_parsed_block(**kw) -> ParsedBlock:
    return ParsedBlock(
        block_id=kw.get("block_id", "paper:doc1:block:1"),
        paper_id=kw.get("paper_id", "paper:doc1"),
        section=kw.get("section", "experimental"),
        byte_start=kw.get("byte_start", 0),
        byte_end=kw.get("byte_end", 100),
        text=kw.get("text", "5 wt% Pt was loaded on TiO2 via incipient wetness."),
        seq=kw.get("seq", 1),
    )


# ---------------------------------------------------------------------------
# Mock Neo4j helpers
# ---------------------------------------------------------------------------

class _MockCounters:
    def __init__(
        self,
        nodes_created: int = 0,
        nodes_properties_set: int = 0,
        relationships_created: int = 0,
        relationships_properties_set: int = 0,
    ):
        self.nodes_created = nodes_created
        self.nodes_properties_set = nodes_properties_set
        self.relationships_created = relationships_created
        self.relationships_properties_set = relationships_properties_set


class _MockResult:
    def __init__(self, counters: _MockCounters | None = None):
        self._counters = counters or _MockCounters()

    def consume(self):
        return MagicMock(counters=self._counters)


class _MockSession:
    """Records all ``run()`` calls for assertion."""

    def __init__(self, counters: _MockCounters | None = None):
        self._counters = counters or _MockCounters(nodes_created=1, nodes_properties_set=1)
        self.run_calls: list[tuple[str, dict]] = []

    def run(self, query: str, **params):
        self.run_calls.append((query, params))
        return _MockResult(self._counters)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


class _MockDriver:
    def __init__(self, session: _MockSession):
        self._session = session

    def session(self, database: str = "neo4j"):
        return self._session


# ---------------------------------------------------------------------------
# Tests: Cypher module
# ---------------------------------------------------------------------------

class TestElementVocab:
    """Tests for vocab/elements.yaml loading."""

    def test_load_returns_dict(self):
        vocab = load_element_vocab()
        assert isinstance(vocab, dict)
        assert len(vocab) > 0

    def test_keys_are_lowercase(self):
        vocab = load_element_vocab()
        for key in vocab:
            assert key == key.lower()

    def test_platinum_present(self):
        vocab = load_element_vocab()
        assert "pt" in vocab
        assert vocab["pt"]["symbol"] == "Pt"
        assert vocab["pt"]["name"] == "Platinum"
        assert vocab["pt"]["atomic_number"] == 78

    def test_first_element(self):
        vocab = load_element_vocab()
        assert "h" in vocab
        assert vocab["h"]["atomic_number"] == 1


class TestRoleEdgeLabel:
    def test_all_roles_mapped(self):
        assert ROLE_EDGE_LABEL["active"] == "HAS_ACTIVE_METAL"
        assert ROLE_EDGE_LABEL["promoter"] == "HAS_PROMOTER"
        assert ROLE_EDGE_LABEL["dopant"] == "HAS_DOPANT"


# ---------------------------------------------------------------------------
# Tests: GraphLoader
# ---------------------------------------------------------------------------

class TestGraphLoaderReceipt:
    """Tests for LoadReceipt generation."""

    def test_empty_graph_returns_receipt(self):
        graph = ResolvedGraph(
            paper_id="paper:empty",
            entities=EntitySet(),
        )
        session = _MockSession(_MockCounters())
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        receipt = loader.load_paper(graph)

        assert isinstance(receipt, LoadReceipt)
        assert receipt.paper_id == "paper:empty"
        assert receipt.doi_slug == "empty"
        assert receipt.nodes_created == 0
        assert receipt.edges_created == 0
        assert receipt.wall_time_s is not None
        assert receipt.wall_time_s >= 0

    def test_version_stamps_in_receipt(self):
        graph = _make_resolved_graph()
        session = _MockSession(_MockCounters())
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        receipt = loader.load_paper(graph)

        assert receipt.version_stamps["schema_version"] == SCHEMA_VERSION
        assert receipt.version_stamps["canonicalization_version"] == CANONICALIZATION_VERSION
        assert receipt.version_stamps["extraction_version"] == EXTRACTION_VERSION


class TestGraphLoaderMergeCounts:
    """Tests that merge statistics are correctly computed."""

    def test_node_merge_counts(self):
        graph = _make_resolved_graph()
        # Each call creates 1 node, sets 5 properties
        counters = _MockCounters(nodes_created=1, nodes_properties_set=5)
        session = _MockSession(counters)
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        receipt = loader.load_paper(graph)

        # Should have created many nodes (element, paper, support, feed, prep,
        # catalyst, reactor, testcond, experiment, char, provenance)
        assert receipt.nodes_created > 0
        # Updated = properties_set - created (per node)
        assert receipt.nodes_updated >= 0

    def test_edge_merge_counts(self):
        graph = _make_resolved_graph()
        # Each edge call: 0 nodes created, 1 rel created, 1 rel prop set
        counters = _MockCounters(
            nodes_created=0, nodes_properties_set=0,
            relationships_created=1, relationships_properties_set=1,
        )
        session = _MockSession(counters)
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        receipt = loader.load_paper(graph)

        assert receipt.edges_created > 0


class TestGraphLoaderQueries:
    """Tests that correct Cypher queries are executed."""

    def test_element_merge_query(self):
        graph = _make_resolved_graph()
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph)

        # First query should be Element MERGE
        first_query, _ = session.run_calls[0]
        assert "Element" in first_query
        assert "MERGE" in first_query

    def test_paper_merge_query(self):
        graph = _make_resolved_graph()
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph)

        # Find the Paper MERGE query
        paper_queries = [
            (q, p) for q, p in session.run_calls if "Paper" in q and "MERGE" in q and "REPORTED_IN" not in q
        ]
        assert len(paper_queries) >= 1

    def test_catalyst_metal_edge(self):
        graph = _make_resolved_graph()
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph)

        metal_queries = [
            (q, p) for q, p in session.run_calls
            if "HAS_ACTIVE_METAL" in q
        ]
        assert len(metal_queries) >= 1
        # Should have loading_wt_pct parameter
        _, params = metal_queries[0]
        assert "loading_wt_pct" in params
        assert params["loading_wt_pct"] == 5.0

    def test_supported_on_edge(self):
        graph = _make_resolved_graph()
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph)

        so_queries = [
            (q, p) for q, p in session.run_calls if "SUPPORTED_ON" in q
        ]
        assert len(so_queries) == 1
        _, params = so_queries[0]
        assert params["src_id"] == "catalyst:abc123def456"
        assert params["dst_id"] == "support:tio2"

    def test_prepared_by_edge(self):
        graph = _make_resolved_graph()
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph)

        pb_queries = [
            (q, p) for q, p in session.run_calls if "PREPARED_BY" in q
        ]
        assert len(pb_queries) == 1

    def test_uses_catalyst_edge(self):
        graph = _make_resolved_graph()
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph)

        uc_queries = [
            (q, p) for q, p in session.run_calls if "USES_CATALYST" in q
        ]
        assert len(uc_queries) == 1
        _, params = uc_queries[0]
        assert params["src_id"] == "exp:doc1:1:1"
        assert params["dst_id"] == "catalyst:abc123def456"

    def test_measured_under_edge(self):
        graph = _make_resolved_graph()
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph)

        mu_queries = [
            (q, p) for q, p in session.run_calls if "MEASURED_UNDER" in q
        ]
        assert len(mu_queries) == 1

    def test_has_feed_edge(self):
        graph = _make_resolved_graph()
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph)

        hf_queries = [
            (q, p) for q, p in session.run_calls if "HAS_FEED" in q
        ]
        assert len(hf_queries) == 1

    def test_tested_in_edge(self):
        graph = _make_resolved_graph()
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph)

        ti_queries = [
            (q, p) for q, p in session.run_calls if "TESTED_IN" in q
        ]
        assert len(ti_queries) == 1

    def test_reported_in_edges(self):
        graph = _make_resolved_graph()
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph)

        ri_queries = [
            (q, p) for q, p in session.run_calls if "REPORTED_IN" in q
        ]
        # Should have REPORTED_IN for: reactor, testcond, experiment, char
        assert len(ri_queries) >= 4

    def test_has_provenance_edge(self):
        graph = _make_resolved_graph()
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph)

        hp_queries = [
            (q, p) for q, p in session.run_calls if "HAS_PROVENANCE" in q
        ]
        # Should have HAS_PROVENANCE for each entity with pointers
        assert len(hp_queries) >= 8  # support, feed, prep, cat, reactor, tc, exp, char


class TestGraphLoaderParsedBlocks:
    """Tests for ParsedBlock loading."""

    def test_parsed_blocks_loaded(self):
        graph = _make_resolved_graph()
        blocks = [_make_parsed_block()]
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        receipt = loader.load_paper(graph, parsed_blocks=blocks)

        # Should have ParsedBlock MERGE and HAS_BLOCK edge
        pb_queries = [
            (q, p) for q, p in session.run_calls if "ParsedBlock" in q
        ]
        assert len(pb_queries) >= 2  # node merge + edge

        hb_queries = [
            (q, p) for q, p in session.run_calls if "HAS_BLOCK" in q
        ]
        assert len(hb_queries) == 1
        _, params = hb_queries[0]
        assert params["seq"] == 1

    def test_no_parsed_blocks(self):
        graph = _make_resolved_graph()
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        receipt = loader.load_paper(graph)

        pb_queries = [
            (q, p) for q, p in session.run_calls if "ParsedBlock" in q
        ]
        assert len(pb_queries) == 0


class TestGraphLoaderMultiMetal:
    """Tests for catalysts with multiple metals."""

    def test_promoter_and_dopant_edges(self):
        graph = _make_resolved_graph(entities=EntitySet(
            supports=[_make_support()],
            feeds=[_make_feed()],
            prep_methods=[_make_prep()],
            catalysts=[_make_catalyst(metals=[
                MetalEdge(element="pt", role="active", loading_wt_pct=5.0),
                MetalEdge(element="ce", role="promoter", loading_wt_pct=2.0),
                MetalEdge(element="la", role="dopant", loading_wt_pct=1.0),
            ])],
            reactors=[_make_reactor()],
            test_conditions=[_make_testcond()],
            experiments=[_make_experiment()],
        ))
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph)

        active_queries = [(q, p) for q, p in session.run_calls if "HAS_ACTIVE_METAL" in q]
        promoter_queries = [(q, p) for q, p in session.run_calls if "HAS_PROMOTER" in q]
        dopant_queries = [(q, p) for q, p in session.run_calls if "HAS_DOPANT" in q]

        assert len(active_queries) == 1
        assert len(promoter_queries) == 1
        assert len(dopant_queries) == 1

        # Check loading values
        _, p = promoter_queries[0]
        assert p["loading_wt_pct"] == 2.0
        _, p = dopant_queries[0]
        assert p["loading_wt_pct"] == 1.0


class TestGraphLoaderBatch:
    """Tests for batch loading."""

    def test_batch_loads_multiple_papers(self):
        graphs = [
            _make_resolved_graph(paper_id="paper:doc1"),
            _make_resolved_graph(paper_id="paper:doc2"),
        ]
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        receipts = loader.load_batch(graphs)

        assert len(receipts) == 2
        assert receipts[0].paper_id == "paper:doc1"
        assert receipts[1].paper_id == "paper:doc2"

    def test_batch_with_parsed_blocks(self):
        graphs = [
            _make_resolved_graph(paper_id="paper:doc1"),
            _make_resolved_graph(paper_id="paper:doc2"),
        ]
        blocks = {
            "paper:doc1": [_make_parsed_block(paper_id="paper:doc1")],
        }
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        receipts = loader.load_batch(graphs, parsed_blocks=blocks)

        assert len(receipts) == 2


class TestGraphLoaderIdempotency:
    """Tests that loading the same graph twice produces the same receipt."""

    def test_same_receipt_twice(self):
        graph = _make_resolved_graph()
        counters = _MockCounters(nodes_created=1, nodes_properties_set=5)
        session1 = _MockSession(counters)
        session2 = _MockSession(counters)
        driver1 = _MockDriver(session1)
        driver2 = _MockDriver(session2)

        loader1 = GraphLoader(driver1)
        loader2 = GraphLoader(driver2)

        r1 = loader1.load_paper(graph)
        r2 = loader2.load_paper(graph)

        assert r1.nodes_created == r2.nodes_created
        assert r1.edges_created == r2.edges_created
        assert r1.version_stamps == r2.version_stamps


class TestGraphLoaderVersionStamps:
    """Tests that version stamps are written to nodes."""

    def test_version_stamps_in_node_props(self):
        graph = _make_resolved_graph()
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph)

        # Find the Support node MERGE query (not SUPPORTED_ON edge)
        support_queries = [
            (q, p) for q, p in session.run_calls
            if "MERGE (n:Support" in q
        ]
        assert len(support_queries) == 1
        _, params = support_queries[0]
        props = params["props"]
        assert props["schema_version"] == SCHEMA_VERSION
        assert props["canonicalization_version"] == CANONICALIZATION_VERSION
        assert props["extraction_version"] == EXTRACTION_VERSION


class TestGraphLoaderEdgeProperties:
    """Tests that edge properties are correctly set."""

    def test_metal_edge_loading_wt_pct(self):
        graph = _make_resolved_graph()
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph)

        metal_queries = [
            (q, p) for q, p in session.run_calls if "HAS_ACTIVE_METAL" in q
        ]
        assert len(metal_queries) == 1
        _, params = metal_queries[0]
        assert params["loading_wt_pct"] == 5.0

    def test_has_block_seq(self):
        graph = _make_resolved_graph()
        blocks = [_make_parsed_block(seq=3)]
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph, parsed_blocks=blocks)

        hb_queries = [
            (q, p) for q, p in session.run_calls if "HAS_BLOCK" in q
        ]
        assert len(hb_queries) == 1
        _, params = hb_queries[0]
        assert params["seq"] == 3


class TestGraphLoaderFeedComponents:
    """Tests that feed components are stored as JSON."""

    def test_feed_components_json(self):
        graph = _make_resolved_graph()
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph)

        feed_queries = [
            (q, p) for q, p in session.run_calls
            if "MERGE (n:FeedComposition" in q
        ]
        assert len(feed_queries) == 1
        _, params = feed_queries[0]
        props = params["props"]
        assert "components_json" in props
        components = json.loads(props["components_json"])
        assert len(components) == 4  # NO, NH3, O2, N2
        assert components[0]["species"] == "NO"
        assert components[0]["mol_pct"] == 5.0


class TestGraphLoaderProvenance:
    """Tests for Provenance sidecar materialization."""

    def test_provenance_aggregated(self):
        """Multiple pointers on one entity produce one Provenance node."""
        cat = _make_catalyst(provenance_pointers=[
            _make_prov(block_id="paper:doc1:block:1", confidence=0.8, field_name="canonical_name"),
            _make_prov(block_id="paper:doc1:block:2", confidence=0.95, field_name="support_id"),
        ])
        graph = _make_resolved_graph(entities=EntitySet(
            catalysts=[cat],
        ))
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph)

        prov_queries = [
            (q, p) for q, p in session.run_calls
            if "MERGE (n:Provenance" in q
        ]
        assert len(prov_queries) == 1
        _, params = prov_queries[0]
        props = params["props"]
        # Confidence should be max (0.95)
        assert props["confidence"] == 0.95
        # Source location should be JSON (multiple pointers)
        source_loc = json.loads(props["source_location"])
        assert len(source_loc) == 2

    def test_single_pointer_provenance(self):
        """Single pointer produces a Provenance node with simple source_location."""
        graph = _make_resolved_graph()
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph)

        prov_queries = [
            (q, p) for q, p in session.run_calls if "Provenance" in q and "MERGE" in q
        ]
        assert len(prov_queries) >= 8  # one per entity type
        # Check source_location is simple format
        _, params = prov_queries[0]
        assert ".." in params["props"]["source_location"]  # "block_id:[start..end)"


class TestGraphLoaderEmptyEntities:
    """Tests for graph with only some entity types."""

    def test_only_catalyst(self):
        graph = _make_resolved_graph(entities=EntitySet(
            catalysts=[_make_catalyst()],
        ))
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        receipt = loader.load_paper(graph)

        assert receipt.nodes_created > 0
        # No SUPPORTED_ON since support_id is set but support node isn't loaded separately
        # Actually support IS loaded as a satellite if support_id is set on catalyst
        # But in this case, the support entity isn't in the entity set, so no Support node
        # Just check that it didn't crash
        assert receipt.wall_time_s is not None

    def test_no_experiments_no_paper(self):
        """Graph with only global entities (no paper-scoped)."""
        graph = _make_resolved_graph(entities=EntitySet(
            supports=[_make_support()],
        ))
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        receipt = loader.load_paper(graph)
        assert receipt.nodes_created >= 1  # at least the support node


class TestGraphLoaderMultipleExperiments:
    """Tests for graph with multiple experiments."""

    def test_multiple_experiments(self):
        exp1 = _make_experiment(id="exp:doc1:1:1", seq=1)
        exp2 = _make_experiment(id="exp:doc1:1:2", seq=2)
        graph = _make_resolved_graph(entities=EntitySet(
            supports=[_make_support()],
            feeds=[_make_feed()],
            prep_methods=[_make_prep()],
            catalysts=[_make_catalyst()],
            reactors=[_make_reactor()],
            test_conditions=[_make_testcond()],
            experiments=[exp1, exp2],
        ))
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        receipt = loader.load_paper(graph)

        uc_queries = [
            (q, p) for q, p in session.run_calls if "USES_CATALYST" in q
        ]
        assert len(uc_queries) == 2


class TestGraphLoaderElementCreation:
    """Tests for Element node creation from catalyst metals."""

    def test_element_created_for_metal(self):
        graph = _make_resolved_graph()
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph)

        # Filter for node MERGE only (not edge MATCH/MERGE which also mention Element)
        elem_queries = [
            (q, p) for q, p in session.run_calls
            if "MERGE (n:Element" in q
        ]
        assert len(elem_queries) == 1  # Pt only
        _, params = elem_queries[0]
        assert params["id"] == "element:pt"
        assert params["props"]["symbol"] == "Pt"
        assert params["props"]["name"] == "Platinum"
        assert params["props"]["atomic_number"] == 78

    def test_duplicate_metals_not_repeated(self):
        """Two catalysts with the same metal should only create one Element."""
        cat1 = _make_catalyst(
            id="catalyst:aaa111",
            metals=[MetalEdge(element="pt", role="active", loading_wt_pct=5.0)],
        )
        cat2 = _make_catalyst(
            id="catalyst:bbb222",
            metals=[MetalEdge(element="pt", role="active", loading_wt_pct=3.0)],
        )
        graph = _make_resolved_graph(entities=EntitySet(
            catalysts=[cat1, cat2],
        ))
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        loader.load_paper(graph)

        # Only count node MERGE queries, not edge MATCH/MERGE queries
        elem_queries = [
            (q, p) for q, p in session.run_calls
            if "MERGE (n:Element" in q
        ]
        assert len(elem_queries) == 1  # Pt only, deduplicated

    def test_unknown_element_skipped(self):
        cat = _make_catalyst(metals=[
            MetalEdge(element="xx", role="active", loading_wt_pct=1.0),
        ])
        graph = _make_resolved_graph(entities=EntitySet(catalysts=[cat]))
        session = _MockSession()
        driver = _MockDriver(session)
        loader = GraphLoader(driver)

        receipt = loader.load_paper(graph)

        # No Element node MERGE should happen (unknown element)
        elem_queries = [
            (q, p) for q, p in session.run_calls
            if "MERGE (n:Element" in q
        ]
        assert len(elem_queries) == 0
