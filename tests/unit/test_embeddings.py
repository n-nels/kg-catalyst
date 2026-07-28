"""Tests for EMBEDDING_LAYER — src/embeddings/ package."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

# Allow imports from project root
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from schemas.manifests import EmbeddingReceipt

from src.embeddings.text import (
    compose_catalyst_text,
    compose_paper_text,
    compose_parsedblock_text,
    compose_testcondition_text,
)
from src.embeddings.embed import EmbeddingRunner


# ---------------------------------------------------------------------------
# Helpers — factory functions for test data dicts
# ---------------------------------------------------------------------------

def _make_paper_dict(**kw) -> dict:
    return {
        "id": kw.get("id", "paper:doc1"),
        "title": kw.get("title", "H2-SCR over Pt/TiO2"),
        "abstract": kw.get("abstract", "A study of hydrogen-selective catalytic reduction."),
    }


def _make_parsed_block_dict(**kw) -> dict:
    return {
        "block_id": kw.get("block_id", "paper:doc1:block:0"),
        "paper_id": kw.get("paper_id", "paper:doc1"),
        "section": kw.get("section", "experimental"),
        "text": kw.get("text", "The catalyst was prepared by impregnation."),
        "seq": kw.get("seq", 0),
    }


def _make_testcond_dict(**kw) -> dict:
    return {
        "id": kw.get("id", "testcond:doc1:1"),
        "paper_id": kw.get("paper_id", "paper:doc1"),
        "temperature_C": kw.get("temperature_C", 300),
        "pressure_bar": kw.get("pressure_bar", 1.0),
        "space_velocity": kw.get("space_velocity", 50000.0),
        "space_velocity_type": kw.get("space_velocity_type", "GHSV"),
        "feed_id": kw.get("feed_id", "feed:test1234abcd"),
    }


def _make_catalyst_with_metals_dict(**kw) -> dict:
    return {
        "id": kw.get("id", "catalyst:abc123def456"),
        "canonical_name": kw.get("canonical_name", "5%Pt/TiO2"),
        "support_id": kw.get("support_id", "support:tio2"),
        "support_name": kw.get("support_name", "TiO2"),
        "metals": kw.get("metals", [
            {"element": "Pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 5.0},
        ]),
    }


def _make_tc_catalyst_dict(**kw) -> dict:
    return {
        "catalyst_id": kw.get("catalyst_id", "catalyst:abc123def456"),
        "catalyst_name": kw.get("catalyst_name", "5%Pt/TiO2"),
        "support_name": kw.get("support_name", "TiO2"),
        "metals": kw.get("metals", [
            {"element": "Pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 5.0},
        ]),
    }


def _make_feed_dict(**kw) -> dict:
    components = kw.get("components", [
        {"species": "NO", "mol_pct": 5.0},
        {"species": "NH3", "mol_pct": 5.0},
        {"species": "O2", "mol_pct": 10.0},
        {"species": "N2", "mol_pct": 80.0},
    ])
    return {
        "feed_id": kw.get("feed_id", "feed:test1234abcd"),
        "components_json": json.dumps(components),
    }


# ---------------------------------------------------------------------------
# Mock Neo4j helpers
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Tests: compose_paper_text
# ---------------------------------------------------------------------------

class TestComposePaperText:
    def test_title_and_abstract(self):
        paper = _make_paper_dict(
            title="H2-SCR over Pt/TiO2",
            abstract="A study of hydrogen-selective catalytic reduction.",
        )
        result = compose_paper_text(paper)
        assert "H2-SCR over Pt/TiO2" in result
        assert "A study of hydrogen-selective" in result

    def test_abstract_empty_falls_back_to_block(self):
        paper = _make_paper_dict(abstract="")
        block_text = "First section text about the experiment."
        result = compose_paper_text(paper, first_block_text=block_text)
        assert "H2-SCR over Pt/TiO2" in result
        assert "First section text" in result

    def test_abstract_none_falls_back_to_block(self):
        paper = _make_paper_dict(abstract=None)
        block_text = "First section text."
        result = compose_paper_text(paper, first_block_text=block_text)
        assert "First section text" in result

    def test_both_empty_returns_title_only(self):
        paper = _make_paper_dict(abstract="")
        result = compose_paper_text(paper, first_block_text="")
        assert result == "H2-SCR over Pt/TiO2"

    def test_all_none_returns_empty(self):
        paper = _make_paper_dict(title="", abstract=None)
        result = compose_paper_text(paper, first_block_text=None)
        assert result == ""

    def test_no_block_text_fallback(self):
        paper = _make_paper_dict(abstract="")
        result = compose_paper_text(paper)
        assert result == "H2-SCR over Pt/TiO2"


# ---------------------------------------------------------------------------
# Tests: compose_testcondition_text
# ---------------------------------------------------------------------------

class TestComposeTestconditionText:
    def test_basic_conditions(self):
        tc = _make_testcond_dict()
        result = compose_testcondition_text(tc)
        assert "temperature 300°C" in result
        assert "pressure 1.0 bar" in result
        assert "GHSV 50000" in result

    def test_with_catalyst(self):
        tc = _make_testcond_dict()
        catalyst = _make_tc_catalyst_dict()
        result = compose_testcondition_text(tc, catalyst=catalyst)
        assert "5%Pt/TiO2" in result
        assert "TiO2" in result
        assert "Pt" in result

    def test_with_feed(self):
        tc = _make_testcond_dict()
        feed = _make_feed_dict()
        result = compose_testcondition_text(tc, feed=feed)
        assert "NO" in result
        assert "5.0%" in result
        assert "N2" in result

    def test_with_all_linked_entities(self):
        tc = _make_testcond_dict()
        catalyst = _make_tc_catalyst_dict()
        feed = _make_feed_dict()
        result = compose_testcondition_text(tc, catalyst=catalyst, feed=feed)
        assert "5%Pt/TiO2 on TiO2" in result
        assert "temperature 300°C" in result
        assert "NO" in result

    def test_minimal_tc(self):
        tc = {"id": "tc:1", "paper_id": "p:1"}
        result = compose_testcondition_text(tc)
        assert result == "Test condition"

    def test_catalyst_no_name(self):
        tc = _make_testcond_dict()
        catalyst = {"catalyst_id": "c:1", "catalyst_name": None, "support_name": None, "metals": []}
        result = compose_testcondition_text(tc, catalyst=catalyst)
        assert "temperature 300°C" in result

    def test_feed_invalid_json(self):
        tc = _make_testcond_dict()
        feed = {"feed_id": "f:1", "components_json": "not-json"}
        result = compose_testcondition_text(tc, feed=feed)
        # Should not raise, just skip feed
        assert "temperature 300°C" in result

    def test_metals_without_loading(self):
        tc = _make_testcond_dict()
        catalyst = {
            "catalyst_name": "Pt/TiO2",
            "support_name": "TiO2",
            "metals": [{"element": "Pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": None}],
        }
        result = compose_testcondition_text(tc, catalyst=catalyst)
        assert "Pt" in result

    def test_no_conditions(self):
        tc = {"id": "tc:1", "paper_id": "p:1", "metals": []}
        result = compose_testcondition_text(tc)
        assert result == "Test condition"


# ---------------------------------------------------------------------------
# Tests: compose_parsedblock_text
# ---------------------------------------------------------------------------

class TestComposeParsedblockText:
    def test_returns_text(self):
        block = _make_parsed_block_dict(text="The catalyst was prepared by impregnation.")
        result = compose_parsedblock_text(block)
        assert result == "The catalyst was prepared by impregnation."

    def test_empty_text(self):
        block = _make_parsed_block_dict(text="")
        result = compose_parsedblock_text(block)
        assert result == ""

    def test_no_text_key(self):
        block = {"block_id": "b:1", "section": "experimental"}
        result = compose_parsedblock_text(block)
        assert result == ""


# ---------------------------------------------------------------------------
# Tests: compose_catalyst_text
# ---------------------------------------------------------------------------

class TestComposeCatalystText:
    def test_full_catalyst(self):
        cat = _make_catalyst_with_metals_dict()
        result = compose_catalyst_text(cat)
        assert "5%Pt/TiO2" in result
        assert "TiO2" in result
        assert "5.0 wt% HAS_ACTIVE_METAL Pt" in result

    def test_catalyst_no_support(self):
        cat = _make_catalyst_with_metals_dict(support_name=None)
        result = compose_catalyst_text(cat)
        assert "5%Pt/TiO2" in result
        assert "supported on" not in result

    def test_catalyst_multiple_metals(self):
        cat = _make_catalyst_with_metals_dict(metals=[
            {"element": "Pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 5.0},
            {"element": "Ce", "role": "HAS_PROMOTER", "loading_wt_pct": 2.0},
        ])
        result = compose_catalyst_text(cat)
        assert "Pt" in result
        assert "Ce" in result
        assert "5.0 wt%" in result
        assert "2.0 wt%" in result

    def test_catalyst_metals_no_loading(self):
        cat = _make_catalyst_with_metals_dict(metals=[
            {"element": "Pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": None},
        ])
        result = compose_catalyst_text(cat)
        assert "HAS_ACTIVE_METAL Pt" in result

    def test_empty_catalyst(self):
        cat = {"id": "c:1"}
        result = compose_catalyst_text(cat)
        assert result == "Catalyst"

    def test_catalyst_no_metals(self):
        cat = _make_catalyst_with_metals_dict(metals=[])
        result = compose_catalyst_text(cat)
        assert "5%Pt/TiO2" in result
        assert "composition:" not in result


# ---------------------------------------------------------------------------
# Tests: EmbeddingRunner orchestrator
# ---------------------------------------------------------------------------

class TestEmbeddingRunner:
    """Tests for the EmbeddingRunner orchestrator with mock Neo4j."""

    def _make_runner(
        self,
        paper_rows: list[dict] | None = None,
        first_block_rows: list[dict] | None = None,
        tc_rows: list[dict] | None = None,
        tc_catalyst_rows: dict[str, list[dict]] | None = None,
        tc_feed_rows: dict[str, list[dict]] | None = None,
        block_rows: list[dict] | None = None,
        cat_rows: list[dict] | None = None,
        config: dict | None = None,
        embed_fn: Any | None = None,
    ) -> tuple[EmbeddingRunner, _MockSession]:
        # Store all query response data for the patched run method
        _data = {
            "paper_rows": paper_rows or [],
            "first_block_rows": first_block_rows or [],
            "tc_rows": tc_rows or [],
            "block_rows": block_rows or [],
            "cat_rows": cat_rows or [],
            "tc_catalyst_rows": tc_catalyst_rows or {},
            "tc_feed_rows": tc_feed_rows or {},
        }

        class _EmbeddingMockSession:
            """Session that dispatches based on query content."""

            def __init__(self):
                self.run_calls: list[tuple[str, dict]] = []

            def run(self, query: str, **params):
                self.run_calls.append((query, params))
                tc_id = params.get("tc_id")
                if "USES_CATALYST" in query and tc_id:
                    return _MockResult(_data["tc_catalyst_rows"].get(tc_id, []))
                if "HAS_FEED" in query and tc_id:
                    return _MockResult(_data["tc_feed_rows"].get(tc_id, []))
                if "FETCH_PAPER" in query or (
                    "Paper" in query and "RETURN p.id AS id, p.title" in query
                ):
                    return _MockResult(_data["paper_rows"])
                if "FETCH_FIRST_BLOCK" in query or "LIMIT 1" in query:
                    return _MockResult(_data["first_block_rows"])
                if "TestCondition" in query and "paper_id" in query:
                    return _MockResult(_data["tc_rows"])
                if "block_id AS block_id" in query:
                    return _MockResult(_data["block_rows"])
                if "SUPPORTED_ON" in query or (
                    "Catalyst" in query and "HAS_ACTIVE_METAL" in query
                ):
                    return _MockResult(_data["cat_rows"])
                return _MockResult([])

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

        session = _EmbeddingMockSession()
        driver = _MockDriver(session)

        # Mock embed function returns deterministic vectors
        if embed_fn is None:
            def _mock_embed(texts: list[str]) -> list[list[float]]:
                return [[0.1 * (i + 1)] * 4 for i in range(len(texts))]
            embed_fn = _mock_embed

        runner = EmbeddingRunner(driver, config=config, embed_fn=embed_fn)
        return runner, session

    def test_run_paper_empty_graph(self):
        runner, session = self._make_runner()
        receipt = runner.run_paper("paper:doc1", "doc1")

        assert isinstance(receipt, EmbeddingReceipt)
        assert receipt.paper_id == "paper:doc1"
        assert receipt.doi_slug == "doc1"
        assert receipt.papers_embedded == 0
        assert receipt.test_conditions_embedded == 0
        assert receipt.parsed_blocks_embedded == 0
        assert receipt.catalysts_embedded == 0
        assert receipt.wall_time_s is not None

    def test_run_paper_with_paper(self):
        runner, _ = self._make_runner(
            paper_rows=[_make_paper_dict()],
            first_block_rows=[_make_parsed_block_dict(text="Intro text.")],
        )
        receipt = runner.run_paper("paper:doc1", "doc1")

        assert receipt.papers_embedded == 1

    def test_run_paper_paper_abstract_fallback(self):
        runner, _ = self._make_runner(
            paper_rows=[_make_paper_dict(abstract="")],
            first_block_rows=[_make_parsed_block_dict(text="Fallback text.")],
        )
        receipt = runner.run_paper("paper:doc1", "doc1")

        assert receipt.papers_embedded == 1

    def test_run_paper_with_test_conditions(self):
        tc_catalyst = {"testcond:doc1:1": [_make_tc_catalyst_dict()]}
        tc_feed = {"testcond:doc1:1": [_make_feed_dict()]}
        runner, _ = self._make_runner(
            paper_rows=[_make_paper_dict()],
            tc_rows=[_make_testcond_dict()],
            tc_catalyst_rows=tc_catalyst,
            tc_feed_rows=tc_feed,
        )
        receipt = runner.run_paper("paper:doc1", "doc1")

        assert receipt.test_conditions_embedded == 1

    def test_run_paper_with_parsed_blocks(self):
        blocks = [
            _make_parsed_block_dict(block_id="paper:doc1:block:0", text="Block one."),
            _make_parsed_block_dict(block_id="paper:doc1:block:1", text="Block two."),
        ]
        runner, _ = self._make_runner(
            paper_rows=[_make_paper_dict()],
            block_rows=blocks,
        )
        receipt = runner.run_paper("paper:doc1", "doc1")

        assert receipt.parsed_blocks_embedded == 2

    def test_run_paper_empty_blocks_skipped(self):
        blocks = [
            _make_parsed_block_dict(block_id="paper:doc1:block:0", text=""),
        ]
        runner, _ = self._make_runner(
            paper_rows=[_make_paper_dict()],
            block_rows=blocks,
        )
        receipt = runner.run_paper("paper:doc1", "doc1")

        assert receipt.parsed_blocks_embedded == 0

    def test_run_paper_with_catalysts(self):
        cats = [
            _make_catalyst_with_metals_dict(id="catalyst:abc123def456"),
            _make_catalyst_with_metals_dict(
                id="catalyst:xyz789ghi012",
                canonical_name="10%Pd/CeO2",
                support_name="CeO2",
                metals=[{"element": "Pd", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 10.0}],
            ),
        ]
        runner, _ = self._make_runner(
            paper_rows=[_make_paper_dict()],
            cat_rows=cats,
        )
        receipt = runner.run_paper("paper:doc1", "doc1")

        assert receipt.catalysts_embedded == 2

    def test_run_paper_catalyst_empty_composition(self):
        cats = [
            {"id": "c:1"},  # No name, no support, no metals -> fallback text "Catalyst"
        ]
        runner, _ = self._make_runner(
            paper_rows=[_make_paper_dict()],
            cat_rows=cats,
        )
        receipt = runner.run_paper("paper:doc1", "doc1")

        # Fallback text "Catalyst" is non-empty, so it gets embedded
        assert receipt.catalysts_embedded == 1

    def test_run_paper_full_pipeline(self):
        """Integration test: all four embedding targets in one call."""
        tc_catalyst = {"testcond:doc1:1": [_make_tc_catalyst_dict()]}
        tc_feed = {"testcond:doc1:1": [_make_feed_dict()]}
        blocks = [_make_parsed_block_dict(block_id="paper:doc1:block:0", text="Block one.")]
        cats = [_make_catalyst_with_metals_dict()]

        runner, session = self._make_runner(
            paper_rows=[_make_paper_dict()],
            first_block_rows=[_make_parsed_block_dict(text="Intro text.")],
            tc_rows=[_make_testcond_dict()],
            tc_catalyst_rows=tc_catalyst,
            tc_feed_rows=tc_feed,
            block_rows=blocks,
            cat_rows=cats,
        )
        receipt = runner.run_paper("paper:doc1", "doc1")

        assert receipt.papers_embedded == 1
        assert receipt.test_conditions_embedded == 1
        assert receipt.parsed_blocks_embedded == 1
        assert receipt.catalysts_embedded == 1
        assert receipt.model_name == "openai/text-embedding-3-small"
        assert receipt.dimensions == 1536
        assert receipt.embedding_version == "0.1.0"

    def test_run_paper_writes_embeddings(self):
        """Verify SET queries are executed with correct parameters."""
        runner, session = self._make_runner(
            paper_rows=[_make_paper_dict()],
        )
        runner.run_paper("paper:doc1", "doc1")

        # Find the SET query for paper embedding
        set_calls = [
            (q, p) for q, p in session.run_calls
            if "SET n.embedding" in q and "Paper" in q
        ]
        assert len(set_calls) == 1
        _, params = set_calls[0]
        assert params["id"] == "paper:doc1"
        assert isinstance(params["embedding"], list)
        assert params["embedding_model"] == "openai/text-embedding-3-small"
        assert params["embedding_version"] == "0.1.0"

    def test_custom_config(self):
        config = {
            "model_name": "openai/text-embedding-3-large",
            "dimensions": 3072,
        }

        def _mock_embed(texts):
            return [[0.1] * 3072 for _ in texts]

        runner, session = self._make_runner(config=config, embed_fn=_mock_embed)
        receipt = runner.run_paper("paper:doc1", "doc1")

        assert receipt.model_name == "openai/text-embedding-3-large"
        assert receipt.dimensions == 3072

    def test_multiple_test_conditions(self):
        tc_rows = [
            _make_testcond_dict(id="testcond:doc1:1"),
            _make_testcond_dict(id="testcond:doc1:2", temperature_C=350),
        ]
        tc_catalyst = {
            "testcond:doc1:1": [_make_tc_catalyst_dict()],
            "testcond:doc1:2": [_make_tc_catalyst_dict()],
        }
        runner, _ = self._make_runner(
            paper_rows=[_make_paper_dict()],
            tc_rows=tc_rows,
            tc_catalyst_rows=tc_catalyst,
        )
        receipt = runner.run_paper("paper:doc1", "doc1")

        assert receipt.test_conditions_embedded == 2

    def test_tc_without_catalyst(self):
        """TestCondition with no linked catalyst still gets embedded."""
        tc_rows = [_make_testcond_dict()]
        runner, _ = self._make_runner(
            paper_rows=[_make_paper_dict()],
            tc_rows=tc_rows,
            tc_catalyst_rows={"testcond:doc1:1": []},
        )
        receipt = runner.run_paper("paper:doc1", "doc1")

        assert receipt.test_conditions_embedded == 1

    def test_tc_without_feed(self):
        """TestCondition with no linked feed still gets embedded."""
        tc_rows = [_make_testcond_dict()]
        runner, _ = self._make_runner(
            paper_rows=[_make_paper_dict()],
            tc_rows=tc_rows,
            tc_catalyst_rows={"testcond:doc1:1": [_make_tc_catalyst_dict()]},
            tc_feed_rows={"testcond:doc1:1": []},
        )
        receipt = runner.run_paper("paper:doc1", "doc1")

        assert receipt.test_conditions_embedded == 1


# ---------------------------------------------------------------------------
# Tests: ensure_indexes
# ---------------------------------------------------------------------------

class TestEnsureIndexes:
    def test_creates_indexes(self):
        session = _MockSession()
        driver = _MockDriver(session)

        def _mock_embed(texts):
            return [[0.1] * 4 for _ in texts]

        runner = EmbeddingRunner(driver, embed_fn=_mock_embed)
        runner.ensure_indexes()

        # Should have 4 CREATE VECTOR INDEX calls
        index_calls = [
            (q, p) for q, p in session.run_calls
            if "CREATE VECTOR INDEX" in q
        ]
        assert len(index_calls) == 4
        index_names = {p["index_name"] for _, p in index_calls}
        assert index_names == {
            "paper_embedding",
            "testcondition_embedding",
            "parsedblock_embedding",
            "catalyst_embedding",
        }


# ---------------------------------------------------------------------------
# Tests: EmbeddingReceipt model
# ---------------------------------------------------------------------------

class TestEmbeddingReceipt:
    def test_receipt_construction(self):
        receipt = EmbeddingReceipt(
            paper_id="paper:doc1",
            doi_slug="doc1",
            papers_embedded=1,
            test_conditions_embedded=3,
            parsed_blocks_embedded=12,
            catalysts_embedded=5,
            model_name="openai/text-embedding-3-small",
            dimensions=1536,
            embedding_version="0.1.0",
            wall_time_s=2.5,
        )
        assert receipt.paper_id == "paper:doc1"
        assert receipt.papers_embedded == 1
        assert receipt.catalysts_embedded == 5
        assert receipt.wall_time_s == 2.5

    def test_receipt_defaults(self):
        receipt = EmbeddingReceipt(
            paper_id="paper:doc1",
            doi_slug="doc1",
            model_name="openai/text-embedding-3-small",
            dimensions=1536,
            embedding_version="0.1.0",
        )
        assert receipt.papers_embedded == 0
        assert receipt.test_conditions_embedded == 0
        assert receipt.parsed_blocks_embedded == 0
        assert receipt.catalysts_embedded == 0
        assert receipt.wall_time_s is None
