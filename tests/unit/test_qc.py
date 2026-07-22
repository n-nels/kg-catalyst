"""Tests for VALIDATION_QC — src/qc/ package."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

# Allow imports from project root
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from schemas.manifests import CheckResult, LoadReceipt, QCReport
from schemas.review import ReviewQueueEntry

from src.qc.checks import (
    check_catalyst_has_active_metal,
    check_catalyst_supported_on,
    check_conversion_ranges,
    check_dispersion_ranges,
    check_experiment_has_temperature,
    check_experiment_linked_testcondition,
    check_fact_nodes_have_provenance,
    check_feed_sums,
    check_loading_ranges,
    check_metal_loading_sums,
    check_selectivity_ranges,
    check_selectivity_sums,
    check_space_velocity_values,
    check_version_stamps,
    check_yield_ranges,
)
from src.qc.qc import QCRunner


# ---------------------------------------------------------------------------
# Helpers — factory functions for test data dicts
# ---------------------------------------------------------------------------

def _make_catalyst_dict(**kw) -> dict:
    metals = kw.get("metals", [
        {"element": "Pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 5.0},
    ])
    return {
        "id": kw.get("id", "catalyst:abc123def456"),
        "canonical_name": kw.get("canonical_name", "5%Pt/TiO2"),
        "support_id": kw.get("support_id", "support:tio2"),
        "dispersion": kw.get("dispersion"),
        "metals": metals,
    }


def _make_experiment_dict(**kw) -> dict:
    return {
        "id": kw.get("id", "exp:doc1:1:1"),
        "paper_id": kw.get("paper_id", "paper:doc1"),
        "temperature_C": kw.get("temperature_C", 300),
        "conversion_pct": kw.get("conversion_pct", 85.0),
        "selectivity_pct": kw.get("selectivity_pct", 90.0),
        "yield_pct": kw.get("yield_pct", 76.5),
        "time_on_stream_h": kw.get("time_on_stream_h", 10.0),
        "test_condition_id": kw.get("test_condition_id", "testcond:doc1:1"),
        "catalyst_id": kw.get("catalyst_id", "catalyst:abc123def456"),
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
        "components_json": kw.get("components_json"),
    }


def _make_provenance_dict(**kw) -> dict:
    return {
        "id": kw.get("id", "prov:catalyst:abc123def456"),
        "parent_id": kw.get("parent_id", "catalyst:abc123def456"),
        "confidence": kw.get("confidence", 0.9),
        "status": kw.get("status", "extracted"),
        "parent_type": kw.get("parent_type", "Catalyst"),
    }


def _make_fact_node_dict(**kw) -> dict:
    return {
        "id": kw.get("id", "catalyst:abc123def456"),
        "label": kw.get("label", "Catalyst"),
        "provenance_id": kw.get("provenance_id", "prov:catalyst:abc123def456"),
    }


def _make_version_record(**kw) -> dict:
    return {
        "label": kw.get("label", "Catalyst"),
        "schema_version": kw.get("schema_version", "0.1.0"),
        "canonicalization_version": kw.get("canonicalization_version", "0.1.0"),
        "extraction_version": kw.get("extraction_version", "0.1.0"),
    }


def _make_load_receipt(**kw) -> LoadReceipt:
    return LoadReceipt(
        paper_id=kw.get("paper_id", "paper:doc1"),
        doi_slug=kw.get("doi_slug", "doc1"),
        nodes_created=kw.get("nodes_created", 10),
        nodes_updated=kw.get("nodes_updated", 0),
        edges_created=kw.get("edges_created", 15),
        edges_updated=kw.get("edges_updated", 0),
        version_stamps=kw.get("version_stamps", {
            "schema_version": "0.1.0",
            "canonicalization_version": "0.1.0",
            "extraction_version": "0.1.0",
        }),
        wall_time_s=kw.get("wall_time_s", 1.0),
    )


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
        # Match query to preset records by checking for keywords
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
# Tests: Range checks
# ---------------------------------------------------------------------------

class TestLoadingRanges:
    def test_valid_loading(self):
        cats = [_make_catalyst_dict(metals=[
            {"element": "pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 5.0},
        ])]
        results = check_loading_ranges(cats)
        assert len(results) == 1
        assert results[0].passed is True

    def test_loading_exceeds_max(self):
        cats = [_make_catalyst_dict(metals=[
            {"element": "pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 150.0},
        ])]
        results = check_loading_ranges(cats, max_val=100.0)
        assert len(results) == 1
        assert results[0].passed is False
        assert "150.0" in results[0].detail

    def test_loading_at_boundary(self):
        cats = [_make_catalyst_dict(metals=[
            {"element": "pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 0.0},
            {"element": "ce", "role": "HAS_PROMOTER", "loading_wt_pct": 100.0},
        ])]
        results = check_loading_ranges(cats)
        assert all(r.passed for r in results)

    def test_no_metals(self):
        cats = [_make_catalyst_dict(metals=[])]
        results = check_loading_ranges(cats)
        assert len(results) == 0

    def test_none_loading_skipped(self):
        cats = [_make_catalyst_dict(metals=[
            {"element": "pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": None},
        ])]
        results = check_loading_ranges(cats)
        assert len(results) == 0


class TestSelectivityRanges:
    def test_valid_selectivity(self):
        exps = [_make_experiment_dict(selectivity_pct=90.0)]
        results = check_selectivity_ranges(exps)
        assert len(results) == 1
        assert results[0].passed is True

    def test_selectivity_exceeds_100(self):
        exps = [_make_experiment_dict(selectivity_pct=110.0)]
        results = check_selectivity_ranges(exps)
        assert len(results) == 1
        assert results[0].passed is False

    def test_none_selectivity_skipped(self):
        exps = [_make_experiment_dict(selectivity_pct=None)]
        results = check_selectivity_ranges(exps)
        assert len(results) == 0


class TestConversionRanges:
    def test_valid_conversion(self):
        exps = [_make_experiment_dict(conversion_pct=85.0)]
        results = check_conversion_ranges(exps)
        assert len(results) == 1
        assert results[0].passed is True

    def test_negative_conversion(self):
        exps = [_make_experiment_dict(conversion_pct=-5.0)]
        results = check_conversion_ranges(exps)
        assert len(results) == 1
        assert results[0].passed is False


class TestYieldRanges:
    def test_valid_yield(self):
        exps = [_make_experiment_dict(yield_pct=76.5)]
        results = check_yield_ranges(exps)
        assert len(results) == 1
        assert results[0].passed is True

    def test_yield_exceeds_100(self):
        exps = [_make_experiment_dict(yield_pct=105.0)]
        results = check_yield_ranges(exps)
        assert len(results) == 1
        assert results[0].passed is False


class TestDispersionRanges:
    def test_valid_dispersion(self):
        cats = [_make_catalyst_dict(dispersion=0.5)]
        results = check_dispersion_ranges(cats)
        assert len(results) == 1
        assert results[0].passed is True

    def test_dispersion_exceeds_1(self):
        cats = [_make_catalyst_dict(dispersion=1.5)]
        results = check_dispersion_ranges(cats)
        assert len(results) == 1
        assert results[0].passed is False

    def test_none_dispersion_skipped(self):
        cats = [_make_catalyst_dict(dispersion=None)]
        results = check_dispersion_ranges(cats)
        assert len(results) == 0


# ---------------------------------------------------------------------------
# Tests: Coherence checks
# ---------------------------------------------------------------------------

class TestSelectivitySums:
    def test_sums_to_100(self):
        exps = [
            _make_experiment_dict(id="exp:1", selectivity_pct=60.0, test_condition_id="tc:1"),
            _make_experiment_dict(id="exp:2", selectivity_pct=40.0, test_condition_id="tc:1"),
        ]
        results = check_selectivity_sums(exps, tolerance=5.0)
        assert len(results) == 1
        assert results[0].passed is True

    def test_sums_exceeds_tolerance(self):
        exps = [
            _make_experiment_dict(id="exp:1", selectivity_pct=60.0, test_condition_id="tc:1"),
            _make_experiment_dict(id="exp:2", selectivity_pct=50.0, test_condition_id="tc:1"),
        ]
        results = check_selectivity_sums(exps, tolerance=5.0)
        assert len(results) == 1
        assert results[0].passed is False
        assert "110.0" in results[0].detail

    def test_single_experiment_skipped(self):
        exps = [
            _make_experiment_dict(id="exp:1", selectivity_pct=90.0, test_condition_id="tc:1"),
        ]
        results = check_selectivity_sums(exps, tolerance=5.0)
        assert len(results) == 0

    def test_multiple_test_conditions(self):
        exps = [
            _make_experiment_dict(id="exp:1", selectivity_pct=60.0, test_condition_id="tc:1"),
            _make_experiment_dict(id="exp:2", selectivity_pct=40.0, test_condition_id="tc:1"),
            _make_experiment_dict(id="exp:3", selectivity_pct=70.0, test_condition_id="tc:2"),
            _make_experiment_dict(id="exp:4", selectivity_pct=30.0, test_condition_id="tc:2"),
        ]
        results = check_selectivity_sums(exps, tolerance=5.0)
        assert len(results) == 2
        assert all(r.passed for r in results)


class TestMetalLoadingSums:
    def test_within_100(self):
        cats = [_make_catalyst_dict(metals=[
            {"element": "pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 5.0},
            {"element": "ce", "role": "HAS_PROMOTER", "loading_wt_pct": 2.0},
        ])]
        results = check_metal_loading_sums(cats)
        assert len(results) == 1
        assert results[0].passed is True

    def test_exceeds_100(self):
        cats = [_make_catalyst_dict(metals=[
            {"element": "pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 60.0},
            {"element": "ce", "role": "HAS_PROMOTER", "loading_wt_pct": 50.0},
        ])]
        results = check_metal_loading_sums(cats)
        assert len(results) == 1
        assert results[0].passed is False
        assert "110.0" in results[0].detail

    def test_no_metals(self):
        cats = [_make_catalyst_dict(metals=[])]
        results = check_metal_loading_sums(cats)
        assert len(results) == 0


class TestFeedSums:
    def test_sums_to_100(self):
        components = json.dumps([
            {"species": "no", "mol_pct": 5.0},
            {"species": "nh3", "mol_pct": 5.0},
            {"species": "o2", "mol_pct": 10.0},
            {"species": "n2", "mol_pct": 80.0},
        ])
        tcs = [_make_testcond_dict(components_json=components)]
        results = check_feed_sums(tcs, tolerance=5.0)
        assert len(results) == 1
        assert results[0].passed is True

    def test_exceeds_tolerance(self):
        components = json.dumps([
            {"species": "no", "mol_pct": 10.0},
            {"species": "n2", "mol_pct": 80.0},
        ])
        tcs = [_make_testcond_dict(components_json=components)]
        results = check_feed_sums(tcs, tolerance=5.0)
        assert len(results) == 1
        assert results[0].passed is False

    def test_invalid_json(self):
        tcs = [_make_testcond_dict(components_json="not-json")]
        results = check_feed_sums(tcs)
        assert len(results) == 1
        assert results[0].passed is False
        assert "not valid JSON" in results[0].detail

    def test_no_components(self):
        tcs = [_make_testcond_dict(components_json=None)]
        results = check_feed_sums(tcs)
        assert len(results) == 0


# ---------------------------------------------------------------------------
# Tests: Completeness checks
# ---------------------------------------------------------------------------

class TestCatalystHasActiveMetal:
    def test_has_active_metal(self):
        cats = [_make_catalyst_dict(metals=[
            {"element": "pt", "role": "HAS_ACTIVE_METAL", "loading_wt_pct": 5.0},
        ])]
        results = check_catalyst_has_active_metal(cats)
        assert len(results) == 1
        assert results[0].passed is True

    def test_no_active_metal(self):
        cats = [_make_catalyst_dict(metals=[
            {"element": "ce", "role": "HAS_PROMOTER", "loading_wt_pct": 2.0},
        ])]
        results = check_catalyst_has_active_metal(cats)
        assert len(results) == 1
        assert results[0].passed is False

    def test_empty_metals(self):
        cats = [_make_catalyst_dict(metals=[])]
        results = check_catalyst_has_active_metal(cats)
        assert len(results) == 1
        assert results[0].passed is False


class TestCatalystSupportedOn:
    def test_has_support(self):
        cats = [_make_catalyst_dict(support_id="support:tio2")]
        results = check_catalyst_supported_on(cats)
        assert len(results) == 1
        assert results[0].passed is True

    def test_no_support(self):
        cats = [_make_catalyst_dict(support_id=None)]
        results = check_catalyst_supported_on(cats)
        assert len(results) == 1
        assert results[0].passed is False


class TestExperimentHasTemperature:
    def test_has_temperature(self):
        exps = [_make_experiment_dict(temperature_C=300)]
        results = check_experiment_has_temperature(exps)
        assert len(results) == 1
        assert results[0].passed is True

    def test_no_temperature(self):
        exps = [_make_experiment_dict(temperature_C=None)]
        results = check_experiment_has_temperature(exps)
        assert len(results) == 1
        assert results[0].passed is False


class TestExperimentLinkedTestcondition:
    def test_linked(self):
        exps = [_make_experiment_dict(test_condition_id="testcond:doc1:1")]
        results = check_experiment_linked_testcondition(exps)
        assert len(results) == 1
        assert results[0].passed is True

    def test_not_linked(self):
        exps = [_make_experiment_dict(test_condition_id=None)]
        results = check_experiment_linked_testcondition(exps)
        assert len(results) == 1
        assert results[0].passed is False


class TestFactNodesHaveProvenance:
    def test_has_provenance(self):
        nodes = [_make_fact_node_dict(provenance_id="prov:catalyst:abc123def456")]
        results = check_fact_nodes_have_provenance(nodes)
        assert len(results) == 1
        assert results[0].passed is True

    def test_no_provenance(self):
        nodes = [_make_fact_node_dict(provenance_id=None)]
        results = check_fact_nodes_have_provenance(nodes)
        assert len(results) == 1
        assert results[0].passed is False
        assert "Catalyst" in results[0].detail


# ---------------------------------------------------------------------------
# Tests: Space-velocity consistency
# ---------------------------------------------------------------------------

class TestSpaceVelocityValues:
    def test_positive_sv(self):
        tcs = [_make_testcond_dict(space_velocity=50000.0, space_velocity_type="GHSV")]
        results = check_space_velocity_values(tcs)
        assert len(results) == 1
        assert results[0].passed is True

    def test_negative_sv(self):
        tcs = [_make_testcond_dict(space_velocity=-1000.0, space_velocity_type="GHSV")]
        results = check_space_velocity_values(tcs)
        assert len(results) == 1
        assert results[0].passed is False

    def test_zero_sv(self):
        tcs = [_make_testcond_dict(space_velocity=0.0, space_velocity_type="GHSV")]
        results = check_space_velocity_values(tcs)
        assert len(results) == 1
        assert results[0].passed is False

    def test_type_missing(self):
        tcs = [_make_testcond_dict(space_velocity=50000.0, space_velocity_type=None)]
        results = check_space_velocity_values(tcs)
        assert len(results) == 1
        assert results[0].passed is False
        assert "type is missing" in results[0].detail

    def test_both_none(self):
        tcs = [_make_testcond_dict(space_velocity=None, space_velocity_type=None)]
        results = check_space_velocity_values(tcs)
        assert len(results) == 0


# ---------------------------------------------------------------------------
# Tests: Version-integrity checks
# ---------------------------------------------------------------------------

class TestVersionStamps:
    def test_all_present(self):
        records = [_make_version_record()]
        results = check_version_stamps(records)
        assert len(results) == 3
        assert all(r.passed for r in results)

    def test_missing_schema_version(self):
        records = [_make_version_record(schema_version=None)]
        results = check_version_stamps(records)
        assert any(not r.passed for r in results)

    def test_empty_version(self):
        records = [_make_version_record(extraction_version="")]
        results = check_version_stamps(records)
        assert any(not r.passed for r in results)


# ---------------------------------------------------------------------------
# Tests: QCRunner orchestrator
# ---------------------------------------------------------------------------

class TestQCRunner:
    """Tests for the QCRunner orchestrator with mock Neo4j."""

    def _make_runner(
        self,
        catalysts: list[dict] | None = None,
        experiments: list[dict] | None = None,
        test_conditions: list[dict] | None = None,
        provenance: list[dict] | None = None,
        fact_nodes: list[dict] | None = None,
        version_records: list[dict] | None = None,
        catalyst_support: list[dict] | None = None,
    ) -> tuple[QCRunner, _MockSession]:
        query_records = {
            "Catalyst": catalysts or [],
            "Experiment": experiments or [],
            "TestCondition": test_conditions or [],
            "Provenance": provenance or [],
            "labels(n)": version_records or [],
            "fact_node": fact_nodes or [],
        }
        session = _MockSession(query_records)
        driver = _MockDriver(session)
        runner = QCRunner(driver)
        return runner, session

    def test_empty_graph_passes(self):
        runner, _ = self._make_runner()
        receipt = _make_load_receipt()
        report, reviews = runner.run_paper(receipt)

        assert isinstance(report, QCReport)
        assert report.paper_id == "paper:doc1"
        assert report.passed is True
        assert report.wall_time_s is not None
        assert isinstance(reviews, list)

    def test_all_checks_run(self):
        runner, session = self._make_runner(
            catalysts=[_make_catalyst_dict()],
            experiments=[_make_experiment_dict()],
            test_conditions=[_make_testcond_dict()],
            provenance=[_make_provenance_dict()],
            fact_nodes=[_make_fact_node_dict()],
            version_records=[_make_version_record()],
        )
        receipt = _make_load_receipt()
        report, reviews = runner.run_paper(receipt)

        assert isinstance(report, QCReport)
        assert len(report.range_checks) > 0
        assert len(report.coherence_checks) > 0
        assert len(report.completeness_checks) > 0

    def test_failing_check_marks_report_failed(self):
        runner, _ = self._make_runner(
            catalysts=[_make_catalyst_dict(support_id=None)],
        )
        receipt = _make_load_receipt()
        report, reviews = runner.run_paper(receipt)

        assert report.passed is False

    def test_review_entries_for_failing_checks(self):
        runner, _ = self._make_runner(
            catalysts=[_make_catalyst_dict(support_id=None)],
        )
        receipt = _make_load_receipt()
        _, reviews = runner.run_paper(receipt)

        assert len(reviews) > 0
        assert any(r.reason == "completeness_check_failed" for r in reviews)

    def test_review_entries_for_low_confidence(self):
        provenance = [_make_provenance_dict(confidence=0.2)]
        runner, _ = self._make_runner(provenance=provenance)
        receipt = _make_load_receipt()
        _, reviews = runner.run_paper(receipt)

        low_conf = [r for r in reviews if r.reason == "low_confidence"]
        assert len(low_conf) == 1
        assert low_conf[0].confidence == 0.2

    def test_review_entries_for_extraction_failed(self):
        provenance = [_make_provenance_dict(status="extraction_failed")]
        runner, _ = self._make_runner(provenance=provenance)
        receipt = _make_load_receipt()
        _, reviews = runner.run_paper(receipt)

        failed = [r for r in reviews if r.reason == "extraction_failed"]
        assert len(failed) == 1

    def test_review_entries_for_ambiguous(self):
        provenance = [_make_provenance_dict(status="ambiguous")]
        runner, _ = self._make_runner(provenance=provenance)
        receipt = _make_load_receipt()
        _, reviews = runner.run_paper(receipt)

        ambiguous = [r for r in reviews if r.reason == "ambiguous"]
        assert len(ambiguous) == 1

    def test_custom_config(self):
        config = {
            "selectivity_sum_tolerance": 10.0,
            "metal_loading_max": 50.0,
            "feed_sum_tolerance": 10.0,
            "confidence_threshold": 0.8,
        }
        session = _MockSession()
        driver = _MockDriver(session)
        runner = QCRunner(driver, config=config)
        receipt = _make_load_receipt()
        report, _ = runner.run_paper(receipt)

        assert isinstance(report, QCReport)

    def test_receipt_doi_slug_propagated(self):
        runner, _ = self._make_runner()
        receipt = _make_load_receipt(doi_slug="10.1234_test")
        report, _ = runner.run_paper(receipt)

        assert report.doi_slug == "10.1234_test"

    def test_version_stamps_checked(self):
        runner, _ = self._make_runner(
            version_records=[_make_version_record(schema_version=None)],
        )
        receipt = _make_load_receipt()
        report, _ = runner.run_paper(receipt)

        version_fails = [
            c for c in report.range_checks
            if c.check_name == "version_stamp_present" and not c.passed
        ]
        assert len(version_fails) >= 1
