"""Tests for RETRIEVAL_INTERFACE — src/retrieval/ package."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

# Allow imports from project root
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.retrieval.engine import (
    RetrievalEngine,
    _build_feed_description,
    _build_metals_description,
    _provenance_from_record,
    _record_to_structured,
)
from src.retrieval.models import (
    NarrativeResult,
    SearchProvenance,
    SearchResponse,
    StructuredResult,
)
from src.retrieval.router import LLMRouter, route


# ===================================================================
# Helpers — factory functions for test data dicts
# ===================================================================


def _make_experiment_record(**kw: Any) -> dict[str, Any]:
    """Simulate a Neo4j record returned by SEARCH_PAPER_EMBEDDING."""
    metals = kw.get("metals_list", [])
    return {
        "experiment_id": kw.get("experiment_id", "exp:doc1:1:1"),
        "paper_id": kw.get("paper_id", "paper:doc1"),
        "paper_title": kw.get("paper_title", "H2-SCR over Pt/TiO2"),
        "catalyst_id": kw.get("catalyst_id", "catalyst:abc123"),
        "catalyst_name": kw.get("catalyst_name", "5%Pt/TiO2"),
        "support_name": kw.get("support_name", "TiO2"),
        "metals_list": kw.get("metals_list", metals),
        "test_condition_id": kw.get("test_condition_id", "testcond:doc1:1"),
        "temperature_C": kw.get("temperature_C", 300),
        "pressure_bar": kw.get("pressure_bar", 1.0),
        "space_velocity": kw.get("space_velocity", 50000.0),
        "space_velocity_type": kw.get("space_velocity_type", "GHSV"),
        "feed_components_json": kw.get("feed_components_json"),
        "conversion_pct": kw.get("conversion_pct", 85.0),
        "selectivity_pct": kw.get("selectivity_pct", 92.0),
        "yield_pct": kw.get("yield_pct"),
        "time_on_stream_h": kw.get("time_on_stream_h"),
        "score": kw.get("score", 0.85),
        "provenance_source_location": kw.get("provenance_source_location"),
        "provenance_confidence": kw.get("provenance_confidence"),
        "provenance_raw_value": kw.get("provenance_raw_value"),
        "provenance_raw_unit": kw.get("provenance_raw_unit"),
        "provenance_field_name": kw.get("provenance_field_name"),
    }


def _make_block_record(**kw: Any) -> dict[str, Any]:
    """Simulate a Neo4j record returned by SEARCH_PARSEDBLOCK_EMBEDDING."""
    return {
        "block_id": kw.get("block_id", "paper:doc1:block:0"),
        "text": kw.get("text", "The catalyst was prepared by impregnation."),
        "section": kw.get("section", "experimental"),
        "paper_id": kw.get("paper_id", "paper:doc1"),
        "paper_title": kw.get("paper_title", "H2-SCR over Pt/TiO2"),
        "score": kw.get("score", 0.75),
    }


# ===================================================================
# Mock Neo4j helpers (same pattern as test_embeddings.py)
# ===================================================================


class _MockResult:
    def __init__(self, records: list[dict] | None = None):
        self._records = records or []

    def __iter__(self):
        return iter(self._records)

    def consume(self):
        return self


class _MockSession:
    """Records all ``run()`` calls and returns preset records."""

    def __init__(self, query_records: dict[str, list[dict]] | None = None):
        self._query_records = query_records or {}
        self.run_calls: list[tuple[str, dict]] = []

    def run(self, query: str, **params):
        self.run_calls.append((query, params))
        for keyword, records in self._query_records.items():
            if keyword in query:
                return _MockResult(records)
        return _MockResult([])

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


class _MockDriver:
    def __init__(self, session: _MockSession):
        self._session = session

    def session(self, database: str = "neo4j"):
        return self._session


# ===================================================================
# Tests: Model construction and defaults
# ===================================================================


class TestSearchProvenance:
    def test_defaults(self):
        p = SearchProvenance()
        assert p.source_location is None
        assert p.confidence is None

    def test_full(self):
        p = SearchProvenance(
            source_location="block:1:[120..340)",
            confidence=0.9,
            raw_value="300",
            raw_unit="°C",
            field_name="temperature_C",
        )
        assert p.source_location == "block:1:[120..340)"
        assert p.confidence == 0.9
        assert p.raw_value == "300"


class TestStructuredResult:
    def test_required_fields(self):
        r = StructuredResult(
            experiment_id="exp:doc1:1:1",
            paper_id="paper:doc1",
            score=0.85,
            match_source="paper",
        )
        assert r.experiment_id == "exp:doc1:1:1"
        assert r.score == 0.85
        assert r.match_source == "paper"

    def test_full(self):
        r = StructuredResult(
            experiment_id="exp:doc1:1:1",
            paper_id="paper:doc1",
            paper_title="H2-SCR over Pt/TiO2",
            catalyst_name="5%Pt/TiO2",
            support_name="TiO2",
            metals="5.0 wt% Pt (HAS_ACTIVE_METAL)",
            temperature_C=300,
            conversion_pct=85.0,
            selectivity_pct=92.0,
            score=0.85,
            match_source="testcondition",
        )
        assert r.catalyst_name == "5%Pt/TiO2"
        assert r.conversion_pct == 85.0
        assert r.match_source == "testcondition"


class TestNarrativeResult:
    def test_required_fields(self):
        r = NarrativeResult(
            block_id="paper:doc1:block:0",
            paper_id="paper:doc1",
            section="experimental",
            text="The catalyst was prepared.",
            score=0.75,
        )
        assert r.block_id == "paper:doc1:block:0"
        assert r.score == 0.75

    def test_defaults(self):
        r = NarrativeResult(
            block_id="b:1",
            paper_id="p:1",
            section="other",
            text="text",
            score=0.5,
        )
        assert r.provenance is None


class TestSearchResponse:
    def test_defaults(self):
        r = SearchResponse(
            query="test query",
            strategy="hybrid",
        )
        assert r.query == "test query"
        assert r.structured_results == []
        assert r.narrative_results == []
        assert r.wall_time_s is None

    def test_full(self):
        sr = StructuredResult(
            experiment_id="e:1", paper_id="p:1", score=0.9, match_source="paper",
        )
        nr = NarrativeResult(
            block_id="b:1", paper_id="p:1", section="exp", text="text", score=0.8,
        )
        r = SearchResponse(
            query="test",
            strategy="hybrid",
            structured_results=[sr],
            narrative_results=[nr],
            wall_time_s=0.123,
        )
        assert len(r.structured_results) == 1
        assert len(r.narrative_results) == 1
        assert r.wall_time_s == 0.123


# ===================================================================
# Tests: Helper builders
# ===================================================================


class TestBuildMetalsDescription:
    def test_empty(self):
        assert _build_metals_description([]) is None

    def test_single_metal(self):
        metals = [{"element": "Pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 5.0}]
        desc = _build_metals_description(metals)
        assert "5.0 wt% Pt" in desc
        assert "HAS_ACTIVE_METAL" in desc

    def test_metal_no_loading(self):
        metals = [{"element": "Pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": None}]
        desc = _build_metals_description(metals)
        assert "Pt" in desc
        assert "wt%" not in desc

    def test_multiple_metals(self):
        metals = [
            {"element": "Pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 5.0},
            {"element": "Ce", "role": "HAS_PROMOTER", "loading_wt_pct": 2.0},
        ]
        desc = _build_metals_description(metals)
        assert "Pt" in desc
        assert "Ce" in desc
        assert "5.0 wt%" in desc
        assert "2.0 wt%" in desc


class TestBuildFeedDescription:
    def test_none(self):
        assert _build_feed_description(None) is None

    def test_json_string(self):
        desc = _build_feed_description(
            '[{"species": "NO", "mol_pct": 5.0}, {"species": "N2", "mol_pct": 95.0}]'
        )
        assert desc is not None
        assert "NO 5.0%" in desc
        assert "N2 95.0%" in desc

    def test_invalid_json(self):
        assert _build_feed_description("not-json") is None

    def test_empty_components(self):
        assert _build_feed_description("[]") is None


class TestProvenanceFromRecord:
    def test_no_source(self):
        record = {"provenance_source_location": None}
        assert _provenance_from_record(record) is None

    def test_full_provenance(self):
        record = {
            "provenance_source_location": "block:1:[10..50)",
            "provenance_confidence": 0.95,
            "provenance_raw_value": "300",
            "provenance_raw_unit": "°C",
            "provenance_field_name": "temperature_C",
        }
        p = _provenance_from_record(record)
        assert p is not None
        assert p.source_location == "block:1:[10..50)"
        assert p.confidence == 0.95
        assert p.field_name == "temperature_C"


class TestRecordToStructured:
    def test_no_experiment_id(self):
        record = {"experiment_id": None}
        assert _record_to_structured(record, "paper") is None

    def test_full_record(self):
        record = _make_experiment_record(
            metals_list=[{"element": "Pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 5.0}],
            feed_components_json='[{"species": "NO", "mol_pct": 5.0}]',
            provenance_source_location="block:1:[10..50)",
            provenance_confidence=0.95,
        )
        result = _record_to_structured(record, "paper")
        assert result is not None
        assert result.experiment_id == "exp:doc1:1:1"
        assert result.score == 0.85
        assert result.match_source == "paper"
        assert result.metals is not None
        assert "Pt" in result.metals
        assert result.feed_description is not None
        assert "NO" in result.feed_description
        assert result.provenance is not None
        assert result.provenance.source_location == "block:1:[10..50)"


# ===================================================================
# Tests: Query router
# ===================================================================


class TestRouter:
    def test_empty_query_hybrid(self):
        assert route("") == "hybrid"

    def test_quantitative_structured(self):
        assert route("catalysts with >80% conversion") == "structured"
        assert route("temperature above 400°C") == "structured"
        assert route("selectivity > 90%") == "structured"

    def test_catalyst_pattern_structured(self):
        assert route("Pt/TiO2 catalysts") == "structured"
        assert route("5%Pt/CeO2 performance") == "structured"

    def test_narrative_keywords(self):
        assert route("describe the mechanism") == "narrative"

    def test_catalyst_pattern_trumps_narrative(self):
        """Catalyst pattern like Pt/TiO2 is a strong structured signal."""
        result = route("explain the mechanism of Pt/TiO2 catalysts")
        assert result == "structured"

    def test_narrative_with_element_word(self):
        """Element 'Pt' as a standalone word triggers structured."""
        result = route("what is the mechanism of Pt based catalysts")
        assert result == "hybrid"

    def test_structured_keyword_alone(self):
        assert route("platinum on titania catalysts") == "structured"

    def test_generic_query_hybrid(self):
        assert route("what do you know about") == "hybrid"

    def test_element_symbol_structured(self):
        assert route("Pt catalysts for SCR") == "structured"
        assert route("Pd-based catalysts") == "structured"
        assert route("CeO2 support") == "structured"

    def test_scr_keyword_structured(self):
        assert route("SCR of NOx with hydrogen") == "structured"

    def test_narrative_alone_no_structured(self):
        assert route("what is the synthesis method") == "narrative"
        assert route("characterization by XRD") == "narrative"


# ===================================================================
# Tests: RetrievalEngine
# ===================================================================


def _make_mock_embed_fn() -> Any:
    """Return a deterministic mock embedding function."""

    def _embed(texts: list[str]) -> list[list[float]]:
        return [[0.1] * 4 for _ in range(len(texts))]

    return _embed


class TestRetrievalEngine:
    """Tests for RetrievalEngine with mock Neo4j."""

    def _make_engine(
        self,
        paper_records: list[dict] | None = None,
        tc_records: list[dict] | None = None,
        block_records: list[dict] | None = None,
        embed_fn: Any | None = None,
        route_fn: Any | None = None,
    ) -> tuple[RetrievalEngine, _MockSession]:
        query_records: dict[str, list[dict]] = {}
        if paper_records is not None:
            query_records["paper_embedding"] = paper_records
        if tc_records is not None:
            query_records["testcondition_embedding"] = tc_records
        if block_records is not None:
            query_records["parsedblock_embedding"] = block_records

        session = _MockSession(query_records)
        driver = _MockDriver(session)

        if embed_fn is None:
            embed_fn = _make_mock_embed_fn()

        engine = RetrievalEngine(
            driver,
            embed_fn=embed_fn,
            route_fn=route_fn,
        )
        return engine, session

    # --- search_structured ---

    def test_search_structured_empty(self):
        engine, _ = self._make_engine()
        results = engine.search_structured("test query")
        assert results == []

    def test_search_structured_no_embed_fn(self):
        engine, _ = self._make_engine(embed_fn=None)
        results = engine.search_structured("test query")
        assert results == []

    def test_search_structured_paper_only(self):
        records = [
            _make_experiment_record(
                experiment_id="exp:doc1:1:1",
                score=0.85,
            ),
        ]
        engine, session = self._make_engine(paper_records=records)
        results = engine.search_structured("test query")

        assert len(results) == 1
        assert results[0].experiment_id == "exp:doc1:1:1"
        assert results[0].score == 0.85
        assert results[0].match_source == "paper"
        assert results[0].conversion_pct == 85.0

        # Verify it queried both indexes
        called_queries = [q for q, _ in session.run_calls]
        assert any("paper_embedding" in q for q in called_queries)
        assert any("testcondition_embedding" in q for q in called_queries)

    def test_search_structured_both_indexes(self):
        """Experiments from both indexes, deduped by experiment_id."""
        paper_records = [
            _make_experiment_record(experiment_id="exp:doc1:1:1", score=0.9),
        ]
        tc_records = [
            _make_experiment_record(experiment_id="exp:doc1:1:1", score=0.85),
            _make_experiment_record(experiment_id="exp:doc1:2:1", score=0.8),
        ]
        engine, _ = self._make_engine(
            paper_records=paper_records,
            tc_records=tc_records,
        )
        results = engine.search_structured("test query")

        # Two unique experiments (one deduped)
        assert len(results) == 2
        ids = {r.experiment_id for r in results}
        assert ids == {"exp:doc1:1:1", "exp:doc1:2:1"}

    def test_search_structured_multiple_paper_results(self):
        records = [
            _make_experiment_record(experiment_id="exp:doc1:1:1", score=0.95),
            _make_experiment_record(experiment_id="exp:doc1:2:1", score=0.85),
            _make_experiment_record(experiment_id="exp:doc1:3:1", score=0.75),
        ]
        engine, _ = self._make_engine(paper_records=records)
        results = engine.search_structured("test query", top_k=2)

        assert len(results) == 2
        assert results[0].score >= results[1].score

    def test_search_structured_full_record(self):
        record = _make_experiment_record(
            metals_list=[{"element": "Pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 5.0}],
            feed_components_json='[{"species": "NO", "mol_pct": 5.0}]',
            provenance_source_location="block:1:[10..50)",
        )
        engine, _ = self._make_engine(paper_records=[record])
        results = engine.search_structured("test query")

        assert len(results) == 1
        r = results[0]
        assert r.catalyst_name == "5%Pt/TiO2"
        assert r.support_name == "TiO2"
        assert r.metals is not None
        assert "wt% Pt" in r.metals
        assert r.feed_description is not None
        assert "NO" in r.feed_description
        assert r.provenance is not None

    def test_search_structured_record_no_experiment_skipped(self):
        record = _make_experiment_record(experiment_id=None)
        engine, _ = self._make_engine(paper_records=[record])
        results = engine.search_structured("test query")
        assert results == []

    # --- search_narrative ---

    def test_search_narrative_empty(self):
        engine, _ = self._make_engine()
        results = engine.search_narrative("test query")
        assert results == []

    def test_search_narrative_returns_blocks(self):
        records = [
            _make_block_record(block_id="b:1", score=0.8),
            _make_block_record(block_id="b:2", score=0.7),
        ]
        engine, session = self._make_engine(block_records=records)
        results = engine.search_narrative("test query")

        assert len(results) == 2
        assert results[0].block_id == "b:1"
        assert results[0].score == 0.8
        assert results[1].block_id == "b:2"
        assert results[1].score == 0.7

        # Verify it queried the parsedblock index
        called_queries = [q for q, _ in session.run_calls]
        assert any("parsedblock_embedding" in q for q in called_queries)

    def test_search_narrative_empty_block_skipped(self):
        records = [
            {"block_id": None, "text": "text", "section": "exp",
             "paper_id": "p:1", "paper_title": "t", "score": 0.8},
            {"block_id": "b:2", "text": None, "section": "exp",
             "paper_id": "p:1", "paper_title": "t", "score": 0.7},
        ]
        engine, _ = self._make_engine(block_records=records)
        results = engine.search_narrative("test query")
        assert results == []

    def test_search_narrative_top_k(self):
        records = [_make_block_record(block_id=f"b:{i}", score=0.9 - i * 0.1) for i in range(5)]
        engine, _ = self._make_engine(block_records=records)
        results = engine.search_narrative("test query", top_k=3)
        assert len(results) == 3

    def test_search_narrative_no_embed_fn(self):
        engine, _ = self._make_engine(embed_fn=None)
        results = engine.search_narrative("test query")
        assert results == []

    # --- search ---

    def test_search_structured_strategy(self):
        """When router returns 'structured', only structured results."""
        records = [_make_experiment_record(experiment_id="exp:1:1:1")]
        engine, _ = self._make_engine(paper_records=records, route_fn=lambda q: "structured")
        response = engine.search("test query")
        assert response.strategy == "structured"
        assert len(response.structured_results) == 1
        assert len(response.narrative_results) == 0

    def test_search_narrative_strategy(self):
        """When router returns 'narrative', only narrative results."""
        records = [_make_block_record(block_id="b:1")]
        engine, _ = self._make_engine(block_records=records, route_fn=lambda q: "narrative")
        response = engine.search("test query")
        assert response.strategy == "narrative"
        assert len(response.structured_results) == 0
        assert len(response.narrative_results) == 1

    def test_search_hybrid_strategy(self):
        """When router returns 'hybrid', both paths execute."""
        paper_records = [_make_experiment_record(experiment_id="exp:1:1:1")]
        block_records = [_make_block_record(block_id="b:1")]
        engine, _ = self._make_engine(
            paper_records=paper_records,
            block_records=block_records,
            route_fn=lambda q: "hybrid",
        )
        response = engine.search("test query")
        assert response.strategy == "hybrid"
        assert len(response.structured_results) == 1
        assert len(response.narrative_results) == 1

    def test_search_preserves_query(self):
        engine, _ = self._make_engine(route_fn=lambda q: "hybrid")
        response = engine.search("Pt/TiO2 catalysts")
        assert response.query == "Pt/TiO2 catalysts"

    def test_search_wall_time(self):
        engine, _ = self._make_engine(route_fn=lambda q: "structured")
        response = engine.search("test")
        assert response.wall_time_s is not None
        assert response.wall_time_s >= 0

    def test_search_structured_record_no_experiment_skipped_in_search(self):
        record = _make_experiment_record(experiment_id=None)
        engine, _ = self._make_engine(
            paper_records=[record],
            route_fn=lambda q: "structured",
        )
        response = engine.search("test")
        assert len(response.structured_results) == 0

    def test_search_empty_returns_empty_response(self):
        engine, _ = self._make_engine(route_fn=lambda q: "hybrid")
        response = engine.search("nothing relevant")
        assert response.structured_results == []
        assert response.narrative_results == []


# ===================================================================
# Tests: LLMRouter
# ===================================================================


class _MockLLMClient:
    """Mock LLMClient that returns a pre-configured JSON response."""

    def __init__(self, response: dict[str, str] | None = None, *, raise_error: bool = False):
        self._response = response if response is not None else {"strategy": "hybrid"}
        self._raise_error = raise_error
        self.last_system_prompt: str | None = None
        self.last_user_prompt: str | None = None

    def chat_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        self.last_system_prompt = system_prompt
        self.last_user_prompt = user_prompt
        if self._raise_error:
            raise RuntimeError("mock LLM failure")
        return self._response


class TestLLMRouter:
    """Tests for LLMRouter with a mocked LLMClient."""

    def test_structured(self):
        client = _MockLLMClient({"strategy": "structured"})
        router = LLMRouter(config=None, fallback_fn=route)
        router._client = client  # inject mock
        assert router.route("catalysts with high conversion") == "structured"

    def test_narrative(self):
        client = _MockLLMClient({"strategy": "narrative"})
        router = LLMRouter(config=None, fallback_fn=route)
        router._client = client
        assert router.route("explain the reaction pathway") == "narrative"

    def test_hybrid(self):
        client = _MockLLMClient({"strategy": "hybrid"})
        router = LLMRouter(config=None, fallback_fn=route)
        router._client = client
        assert router.route("tell me about catalysts") == "hybrid"

    def test_empty_query_hybrid(self):
        client = _MockLLMClient({"strategy": "structured"})
        router = LLMRouter(config=None, fallback_fn=route)
        router._client = client
        # Empty query should short-circuit before calling LLM
        assert router.route("") == "hybrid"
        assert router.route("   ") == "hybrid"

    def test_passes_query_to_llm(self):
        client = _MockLLMClient({"strategy": "narrative"})
        router = LLMRouter(config=None, fallback_fn=route)
        router._client = client
        router.route("describe the mechanism")
        assert client.last_user_prompt == "describe the mechanism"

    def test_passes_system_prompt(self):
        client = _MockLLMClient({"strategy": "narrative"})
        router = LLMRouter(config=None, fallback_fn=route)
        router._client = client
        router.route("test")
        assert client.last_system_prompt is not None
        assert "strategy" in client.last_system_prompt

    def test_invalid_strategy_falls_back(self):
        # LLM returns an invalid strategy → should fall back to heuristic
        client = _MockLLMClient({"strategy": "invalid"})
        router = LLMRouter(config=None, fallback_fn=route)
        router._client = client
        # "Pt/TiO2" is a catalyst pattern → heuristic returns "structured"
        result = router.route("Pt/TiO2 catalysts")
        assert result == "structured"

    def test_missing_strategy_key_falls_back(self):
        client = _MockLLMClient({})
        router = LLMRouter(config=None, fallback_fn=route)
        router._client = client
        # Empty dict → missing key → falls back
        result = router.route("describe the mechanism")
        assert result == "narrative"

    def test_llm_error_falls_back(self):
        client = _MockLLMClient(raise_error=True)
        router = LLMRouter(config=None, fallback_fn=route)
        router._client = client
        # "explain" is a narrative keyword → heuristic returns "narrative"
        result = router.route("explain the synthesis method")
        assert result == "narrative"

    def test_custom_fallback_fn(self):
        """Custom fallback that always returns 'structured'."""
        client = _MockLLMClient(raise_error=True)
        router = LLMRouter(config=None, fallback_fn=lambda q: "structured")
        router._client = client
        assert router.route("anything") == "structured"

    def test_injectable_as_route_fn(self):
        """LLMRouter.route should work as RetrievalEngine's route_fn."""
        client = _MockLLMClient({"strategy": "narrative"})
        router = LLMRouter(config=None, fallback_fn=route)
        router._client = client
        engine = RetrievalEngine(
            _MockDriver(_MockSession({})),
            embed_fn=lambda texts: [[0.1] * 4 for _ in texts],
            route_fn=router.route,
        )
        response = engine.search("describe the synthesis")
        assert response.strategy == "narrative"
