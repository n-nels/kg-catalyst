"""Tests for ML_EXPORT — src/export/ package."""

from __future__ import annotations

import csv
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest

# Allow imports from project root
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.export.engine import (
    ExportEngine,
    _parse_feed_components,
    _parse_metals_list,
    _record_to_row,
    _row_to_dict,
)
from src.export.models import MlExportRow


# ===================================================================
# Helpers — factory functions for test data dicts
# ===================================================================


def _make_export_record(**kw: Any) -> dict[str, Any]:
    """Simulate a Neo4j record returned by EXPORT_ALL_EXPERIMENTS."""
    return {
        "experiment_id": kw.get("experiment_id", "exp:doc1:1:1"),
        "paper_id": kw.get("paper_id", "paper:doc1"),
        "experiment_temperature_C": kw.get("experiment_temperature_C", 300),
        "conversion_pct": kw.get("conversion_pct", 85.0),
        "selectivity_pct": kw.get("selectivity_pct", 92.0),
        "yield_pct": kw.get("yield_pct"),
        "time_on_stream_h": kw.get("time_on_stream_h", 10.0),
        "catalyst_id": kw.get("catalyst_id", "catalyst:abc123"),
        "catalyst_name": kw.get("catalyst_name", "5%Pt/TiO2"),
        "support_name": kw.get("support_name", "TiO2"),
        "metals": kw.get("metals", [
            {"element": "Pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 5.0},
        ]),
        "prep_methods": kw.get("prep_methods", ["incipient-wetness"]),
        "test_condition_id": kw.get("test_condition_id", "testcond:doc1:1"),
        "tc_temperature_C": kw.get("tc_temperature_C", 300),
        "pressure_bar": kw.get("pressure_bar", 1.0),
        "space_velocity": kw.get("space_velocity", 50000.0),
        "space_velocity_type": kw.get("space_velocity_type", "GHSV"),
        "feed_components_json": kw.get(
            "feed_components_json",
            '[{"species": "NO", "mol_pct": 5.0}, {"species": "N2", "mol_pct": 95.0}]',
        ),
        "provenance_confidence": kw.get("provenance_confidence", 0.95),
        "schema_version": kw.get("schema_version", "0.1.0"),
        "canonicalization_version": kw.get("canonicalization_version", "0.1.0"),
        "extraction_version": kw.get("extraction_version", "0.1.0"),
    }


def _make_empty_record(**kw: Any) -> dict[str, Any]:
    """Simulate a record with only an experiment_id (all else None)."""
    base = {
        "experiment_id": kw.get("experiment_id", "exp:doc1:1:1"),
        "paper_id": kw.get("paper_id", "paper:doc1"),
        "experiment_temperature_C": None,
        "conversion_pct": None,
        "selectivity_pct": None,
        "yield_pct": None,
        "time_on_stream_h": None,
        "catalyst_id": None,
        "catalyst_name": None,
        "support_name": None,
        "metals": None,
        "prep_methods": None,
        "test_condition_id": None,
        "tc_temperature_C": None,
        "pressure_bar": None,
        "space_velocity": None,
        "space_velocity_type": None,
        "feed_components_json": None,
        "provenance_confidence": None,
        "schema_version": None,
        "canonicalization_version": None,
        "extraction_version": None,
    }
    base.update(kw)
    return base


# ===================================================================
# Mock Neo4j helpers (same pattern as test_retrieval.py)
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

    def __init__(self, records: list[dict] | None = None):
        self._records = records or []
        self.run_calls: list[tuple[str, dict]] = []

    def run(self, query: str, **params):
        self.run_calls.append((query, params))
        return _MockResult(self._records)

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
# Tests: MlExportRow model
# ===================================================================


class TestMlExportRow:
    def test_required_fields(self):
        row = MlExportRow(
            experiment_id="exp:doc1:1:1",
            paper_id="paper:doc1",
        )
        assert row.experiment_id == "exp:doc1:1:1"
        assert row.paper_id == "paper:doc1"
        assert row.metals == []
        assert row.feed_components == []
        assert row.prep_methods == []

    def test_full(self):
        row = MlExportRow(
            experiment_id="exp:doc1:1:1",
            paper_id="paper:doc1",
            experiment_temperature_C=300,
            conversion_pct=85.0,
            selectivity_pct=92.0,
            yield_pct=80.0,
            time_on_stream_h=10.0,
            catalyst_id="catalyst:abc123",
            catalyst_name="5%Pt/TiO2",
            support_name="TiO2",
            metals=[{"element": "pt", "role": "active", "loading_wt_pct": 5.0}],
            prep_methods=["incipient-wetness"],
            test_condition_id="testcond:doc1:1",
            tc_temperature_C=300,
            pressure_bar=1.0,
            space_velocity=50000.0,
            space_velocity_type="GHSV",
            feed_components=[{"species": "NO", "mol_pct": 5.0}],
            provenance_confidence=0.95,
            schema_version="0.1.0",
            canonicalization_version="0.1.0",
            extraction_version="0.1.0",
        )
        assert row.catalyst_name == "5%Pt/TiO2"
        assert row.conversion_pct == 85.0
        assert row.metals[0]["element"] == "pt"
        assert row.feed_components[0]["species"] == "NO"
        assert row.provenance_confidence == 0.95

    def test_defaults(self):
        row = MlExportRow(experiment_id="e:1", paper_id="p:1")
        assert row.metals == []
        assert row.feed_components == []
        assert row.prep_methods == []
        assert row.provenance_confidence is None
        assert row.schema_version is None

    def test_conversion_range(self):
        with pytest.raises(ValueError):
            MlExportRow(experiment_id="e:1", paper_id="p:1", conversion_pct=150.0)

    def test_selectivity_range(self):
        with pytest.raises(ValueError):
            MlExportRow(experiment_id="e:1", paper_id="p:1", selectivity_pct=-1.0)


# ===================================================================
# Tests: Helper builders
# ===================================================================


class TestParseMetalsList:
    def test_none(self):
        assert _parse_metals_list(None) == []

    def test_empty(self):
        assert _parse_metals_list([]) == []

    def test_single_metal(self):
        metals = [{"element": "Pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 5.0}]
        result = _parse_metals_list(metals)
        assert len(result) == 1
        assert result[0]["element"] == "Pt"
        assert result[0]["role"] == "active"
        assert result[0]["loading_wt_pct"] == 5.0

    def test_multiple_metals(self):
        metals = [
            {"element": "Pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 5.0},
            {"element": "Ce", "role": "HAS_PROMOTER", "loading_wt_pct": 2.0},
        ]
        result = _parse_metals_list(metals)
        assert len(result) == 2
        assert result[0]["role"] == "active"
        assert result[1]["role"] == "promoter"

    def test_dopant_role(self):
        metals = [{"element": "Zr", "role": "HAS_DOPANT", "loading_wt_pct": 1.0}]
        result = _parse_metals_list(metals)
        assert result[0]["role"] == "dopant"

    def test_non_dict_items_skipped(self):
        metals = [
            {"element": "Pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 5.0},
            "not a dict",
            None,
        ]
        result = _parse_metals_list(metals)
        assert len(result) == 1

    def test_no_loading(self):
        metals = [{"element": "Pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": None}]
        result = _parse_metals_list(metals)
        assert result[0]["loading_wt_pct"] is None


class TestParseFeedComponents:
    def test_none(self):
        assert _parse_feed_components(None) == []

    def test_json_string(self):
        result = _parse_feed_components('[{"species": "NO", "mol_pct": 5.0}]')
        assert len(result) == 1
        assert result[0]["species"] == "NO"
        assert result[0]["mol_pct"] == 5.0

    def test_list_direct(self):
        result = _parse_feed_components([{"species": "O2", "mol_pct": 10.0}])
        assert len(result) == 1
        assert result[0]["species"] == "O2"

    def test_invalid_json(self):
        assert _parse_feed_components("not-json") == []

    def test_empty_string(self):
        assert _parse_feed_components("") == []

    def test_not_a_list(self):
        assert _parse_feed_components({"species": "NO"}) == []


class TestRecordToRow:
    def test_no_experiment_id(self):
        record = {"experiment_id": None}
        assert _record_to_row(record) is None

    def test_full_record(self):
        record = _make_export_record()
        row = _record_to_row(record)
        assert row is not None
        assert row.experiment_id == "exp:doc1:1:1"
        assert row.paper_id == "paper:doc1"
        assert row.conversion_pct == 85.0
        assert row.selectivity_pct == 92.0
        assert row.catalyst_name == "5%Pt/TiO2"
        assert row.support_name == "TiO2"
        assert len(row.metals) == 1
        assert row.metals[0]["element"] == "Pt"
        assert row.metals[0]["role"] == "active"
        assert row.prep_methods == ["incipient-wetness"]
        assert row.tc_temperature_C == 300
        assert row.pressure_bar == 1.0
        assert row.space_velocity == 50000.0
        assert row.space_velocity_type == "GHSV"
        assert len(row.feed_components) == 2
        assert row.provenance_confidence == 0.95
        assert row.schema_version == "0.1.0"

    def test_empty_record(self):
        record = _make_empty_record()
        row = _record_to_row(record)
        assert row is not None
        assert row.experiment_id == "exp:doc1:1:1"
        assert row.conversion_pct is None
        assert row.catalyst_name is None
        assert row.metals == []
        assert row.prep_methods == []
        assert row.feed_components == []

    def test_metal_edge_type_normalised(self):
        """HAS_ACTIVE_METAL edge type should be normalised to 'active'."""
        record = _make_export_record(
            metals=[{"element": "Pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 5.0}],
        )
        row = _record_to_row(record)
        assert row.metals[0]["role"] == "active"

    def test_prep_methods_none_to_empty(self):
        record = _make_export_record(prep_methods=None)
        row = _record_to_row(record)
        assert row.prep_methods == []


# ===================================================================
# Tests: ExportEngine
# ===================================================================


class TestExportEngine:
    def _make_engine(
        self,
        records: list[dict] | None = None,
    ) -> tuple[ExportEngine, _MockSession]:
        session = _MockSession(records or [])
        driver = _MockDriver(session)
        engine = ExportEngine(driver)
        return engine, session

    def test_export_all_empty(self):
        engine, session = self._make_engine()
        rows = engine.export_all()
        assert rows == []
        assert len(session.run_calls) == 1

    def test_export_all_single(self):
        records = [_make_export_record()]
        engine, _ = self._make_engine(records)
        rows = engine.export_all()
        assert len(rows) == 1
        assert rows[0].experiment_id == "exp:doc1:1:1"
        assert rows[0].conversion_pct == 85.0

    def test_export_all_multiple(self):
        records = [
            _make_export_record(experiment_id="exp:doc1:1:1", conversion_pct=85.0),
            _make_export_record(experiment_id="exp:doc2:1:1", conversion_pct=90.0),
            _make_export_record(experiment_id="exp:doc3:1:1", conversion_pct=78.0),
        ]
        engine, _ = self._make_engine(records)
        rows = engine.export_all()
        assert len(rows) == 3
        assert rows[0].experiment_id == "exp:doc1:1:1"
        assert rows[1].conversion_pct == 90.0

    def test_export_all_skips_null_experiment(self):
        records = [
            _make_export_record(experiment_id=None),
            _make_export_record(experiment_id="exp:doc1:1:1"),
        ]
        engine, _ = self._make_engine(records)
        rows = engine.export_all()
        assert len(rows) == 1

    def test_export_all_full_row(self):
        """All fields from the Cypher query map correctly."""
        records = [_make_export_record(
            metals=[{"element": "Pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 5.0}],
            feed_components_json='[{"species": "NO", "mol_pct": 5.0}]',
            provenance_confidence=0.95,
            schema_version="0.1.0",
        )]
        engine, _ = self._make_engine(records)
        rows = engine.export_all()
        assert len(rows) == 1
        r = rows[0]
        assert r.catalyst_name == "5%Pt/TiO2"
        assert r.support_name == "TiO2"
        assert len(r.metals) == 1
        assert r.metals[0]["loading_wt_pct"] == 5.0
        assert len(r.feed_components) == 1
        assert r.feed_components[0]["species"] == "NO"
        assert r.provenance_confidence == 0.95
        assert r.schema_version == "0.1.0"

    def test_export_to_dicts(self):
        records = [_make_export_record()]
        engine, _ = self._make_engine(records)
        dicts = engine.export_to_dicts()
        assert len(dicts) == 1
        d = dicts[0]
        assert d["experiment_id"] == "exp:doc1:1:1"
        assert d["conversion_pct"] == 85.0
        # List fields should be serialised as JSON strings
        assert isinstance(d["metals"], str)
        assert isinstance(d["feed_components"], str)
        assert isinstance(d["prep_methods"], str)
        # Verify JSON round-trips
        metals = json.loads(d["metals"])
        assert metals[0]["element"] == "Pt"

    def test_export_to_dicts_empty(self):
        engine, _ = self._make_engine()
        dicts = engine.export_to_dicts()
        assert dicts == []

    def test_export_to_dicts_empty_lists_to_empty_strings(self):
        """Empty list fields should serialise to empty string."""
        records = [_make_empty_record()]
        engine, _ = self._make_engine(records)
        dicts = engine.export_to_dicts()
        assert dicts[0]["metals"] == ""
        assert dicts[0]["feed_components"] == ""
        assert dicts[0]["prep_methods"] == ""

    def test_export_csv(self):
        records = [
            _make_export_record(experiment_id="exp:doc1:1:1", conversion_pct=85.0),
            _make_export_record(experiment_id="exp:doc2:1:1", conversion_pct=90.0),
        ]
        engine, _ = self._make_engine(records)

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, newline="", encoding="utf-8",
        ) as f:
            path = f.name

        try:
            n = engine.export_csv(path)
            assert n == 2

            with open(path, newline="", encoding="utf-8") as fh:
                reader = csv.DictReader(fh)
                rows = list(reader)
            assert len(rows) == 2
            assert rows[0]["experiment_id"] == "exp:doc1:1:1"
            assert rows[1]["experiment_id"] == "exp:doc2:1:1"
            assert rows[0]["conversion_pct"] == "85.0"
            assert "metals" in rows[0]
            assert "feed_components" in rows[0]
            assert "prep_methods" in rows[0]
        finally:
            Path(path).unlink(missing_ok=True)

    def test_export_csv_empty(self):
        engine, _ = self._make_engine()
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", delete=False, newline="", encoding="utf-8",
        ) as f:
            path = f.name

        try:
            n = engine.export_csv(path)
            assert n == 0

            with open(path, newline="", encoding="utf-8") as fh:
                reader = csv.DictReader(fh)
                rows = list(reader)
            assert len(rows) == 0
        finally:
            Path(path).unlink(missing_ok=True)


# ===================================================================
# Tests: _row_to_dict
# ===================================================================


class TestRowToDict:
    def test_basic(self):
        row = MlExportRow(experiment_id="e:1", paper_id="p:1")
        d = _row_to_dict(row)
        assert d["experiment_id"] == "e:1"
        assert d["metals"] == ""
        assert d["feed_components"] == ""
        assert d["prep_methods"] == ""

    def test_with_metals(self):
        row = MlExportRow(
            experiment_id="e:1",
            paper_id="p:1",
            metals=[{"element": "pt", "role": "active", "loading_wt_pct": 5.0}],
        )
        d = _row_to_dict(row)
        metals = json.loads(d["metals"])
        assert metals[0]["element"] == "pt"
        assert metals[0]["loading_wt_pct"] == 5.0

    def test_with_feed(self):
        row = MlExportRow(
            experiment_id="e:1",
            paper_id="p:1",
            feed_components=[{"species": "NO", "mol_pct": 5.0}],
        )
        d = _row_to_dict(row)
        feed = json.loads(d["feed_components"])
        assert feed[0]["species"] == "NO"

    def test_with_prep_methods(self):
        row = MlExportRow(
            experiment_id="e:1",
            paper_id="p:1",
            prep_methods=["incipient-wetness", "co-precipitation"],
        )
        d = _row_to_dict(row)
        methods = json.loads(d["prep_methods"])
        assert methods == ["incipient-wetness", "co-precipitation"]
