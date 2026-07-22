"""QC runner — orchestrates all validation checks for a loaded paper.

Public API::

    runner = QCRunner(driver, database="neo4j", config=config)
    report, review_entries = runner.run_paper(receipt)
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Optional

from schemas.manifests import CheckResult, LoadReceipt, QCReport
from schemas.review import ReviewQueueEntry

from .checks import (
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
from .cypher import (
    FETCH_CATALYSTS_SUPPORTED_ON,
    FETCH_CATALYSTS_WITH_METALS,
    FETCH_EXPERIMENTS,
    FETCH_FACT_NODES,
    FETCH_PROVENANCE,
    FETCH_TEST_CONDITIONS,
    FETCH_VERSION_STAMPS,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Default config values
# ---------------------------------------------------------------------------

_DEFAULT_CONFIG: dict[str, Any] = {
    "selectivity_sum_tolerance": 5.0,
    "metal_loading_max": 100.0,
    "feed_sum_tolerance": 5.0,
    "confidence_threshold": 0.5,
}


# ---------------------------------------------------------------------------
# QCRunner
# ---------------------------------------------------------------------------

class QCRunner:
    """Post-load quality check orchestrator.

    Args:
        driver: ``neo4j.Driver`` instance.
        database: Neo4j database name (default ``"neo4j"``).
        config: Validation config dict (from ``configs/default.yaml``).
    """

    def __init__(
        self,
        driver: Any,
        database: str = "neo4j",
        config: Optional[dict[str, Any]] = None,
    ) -> None:
        self._driver = driver
        self._database = database
        self._cfg: dict[str, Any] = {**_DEFAULT_CONFIG, **(config or {})}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run_paper(
        self,
        receipt: LoadReceipt,
    ) -> tuple[QCReport, list[ReviewQueueEntry]]:
        """Run all QC checks for one paper and return report + review entries."""
        t0 = time.monotonic()

        with self._driver.session(database=self._database) as session:
            catalysts = self._fetch(session, FETCH_CATALYSTS_WITH_METALS)
            catalyst_support = self._fetch(session, FETCH_CATALYSTS_SUPPORTED_ON)
            experiments_data = self._fetch(session, FETCH_EXPERIMENTS)
            test_conditions = self._fetch(session, FETCH_TEST_CONDITIONS)
            provenance = self._fetch(session, FETCH_PROVENANCE)
            fact_nodes = self._fetch(session, FETCH_FACT_NODES)
            version_records = self._fetch(session, FETCH_VERSION_STAMPS)

        # Merge support_id into catalysts from the SUPPORTED_ON query
        support_map = {r["id"]: r.get("support_id") for r in catalyst_support}
        for cat in catalysts:
            if cat.get("support_id") is None:
                cat["support_id"] = support_map.get(cat["id"])

        # Run all checks
        range_checks: list[CheckResult] = []
        coherence_checks: list[CheckResult] = []
        completeness_checks: list[CheckResult] = []

        # -- Range checks --
        range_checks.extend(check_loading_ranges(
            catalysts, max_val=self._cfg["metal_loading_max"],
        ))
        range_checks.extend(check_selectivity_ranges(experiments_data))
        range_checks.extend(check_conversion_ranges(experiments_data))
        range_checks.extend(check_yield_ranges(experiments_data))
        range_checks.extend(check_dispersion_ranges(catalysts))

        # -- Coherence checks --
        coherence_checks.extend(check_selectivity_sums(
            experiments_data, tolerance=self._cfg["selectivity_sum_tolerance"],
        ))
        coherence_checks.extend(check_metal_loading_sums(catalysts))
        coherence_checks.extend(check_feed_sums(
            test_conditions, tolerance=self._cfg["feed_sum_tolerance"],
        ))

        # -- Completeness checks --
        completeness_checks.extend(check_catalyst_has_active_metal(catalysts))
        completeness_checks.extend(check_catalyst_supported_on(catalysts))
        completeness_checks.extend(check_experiment_has_temperature(experiments_data))
        completeness_checks.extend(check_experiment_linked_testcondition(experiments_data))
        completeness_checks.extend(check_fact_nodes_have_provenance(fact_nodes))

        # -- Space-velocity consistency --
        range_checks.extend(check_space_velocity_values(test_conditions))

        # -- Version integrity --
        range_checks.extend(check_version_stamps(version_records))

        # Build report
        all_checks = range_checks + coherence_checks + completeness_checks
        passed = all(c.passed for c in all_checks)

        wall_time = time.monotonic() - t0
        report = QCReport(
            paper_id=receipt.paper_id,
            doi_slug=receipt.doi_slug,
            range_checks=range_checks,
            coherence_checks=coherence_checks,
            completeness_checks=completeness_checks,
            passed=passed,
            wall_time_s=round(wall_time, 3),
        )

        # Build review queue entries
        review_entries = self._build_review_entries(
            receipt.paper_id,
            provenance,
            all_checks,
        )

        logger.info(
            "QC %s: %d checks, passed=%s (%.3fs)",
            receipt.paper_id,
            len(all_checks),
            passed,
            report.wall_time_s or 0,
        )

        return report, review_entries

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _fetch(self, session: Any, query: str) -> list[dict[str, Any]]:
        """Execute a Cypher query and return records as list of dicts."""
        result = session.run(query)
        return [dict(record) for record in result]

    def _build_review_entries(
        self,
        paper_id: str,
        provenance: list[dict[str, Any]],
        all_checks: list[CheckResult],
    ) -> list[ReviewQueueEntry]:
        """Identify nodes that need human review."""
        entries: list[ReviewQueueEntry] = []
        threshold = self._cfg["confidence_threshold"]

        # Provenance-based reasons
        for prov in provenance:
            status = prov.get("status", "")
            confidence = prov.get("confidence", 1.0)
            parent_id = prov.get("parent_id", "")
            parent_type = prov.get("parent_type", "")

            if status in ("extraction_failed", "ambiguous"):
                entries.append(ReviewQueueEntry(
                    paper_id=paper_id,
                    node_id=parent_id,
                    node_type=parent_type,
                    reason=status,  # type: ignore[arg-type]
                    detail=f"Provenance status: {status}",
                    confidence=confidence,
                ))
            elif confidence < threshold:
                entries.append(ReviewQueueEntry(
                    paper_id=paper_id,
                    node_id=parent_id,
                    node_type=parent_type,
                    reason="low_confidence",
                    detail=f"Confidence {confidence:.2f} < threshold {threshold}",
                    confidence=confidence,
                ))

        # Check-failure reasons
        for check in all_checks:
            if not check.passed:
                # Determine the reason category from check_name
                reason = self._check_name_to_reason(check.check_name)
                entries.append(ReviewQueueEntry(
                    paper_id=paper_id,
                    node_id=check.node_id or "",
                    node_type="unknown",
                    reason=reason,
                    field_name=check.field_name,
                    detail=check.detail,
                ))

        return entries

    @staticmethod
    def _check_name_to_reason(check_name: str) -> str:
        """Map a check name to a ReviewQueueEntry reason."""
        _RANGE_NAMES = {
            "loading_range", "selectivity_range", "conversion_range",
            "yield_range", "dispersion_range", "space_velocity_positive",
            "space_velocity_type_missing", "version_stamp_present",
        }
        _COHERENCE_NAMES = {"selectivity_sum", "metal_loading_sum", "feed_sum"}
        if check_name in _RANGE_NAMES:
            return "range_check_failed"
        if check_name in _COHERENCE_NAMES:
            return "coherence_check_failed"
        return "completeness_check_failed"
