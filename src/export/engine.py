"""ML_EXPORT engine — flat feature table from the knowledge graph.

Public API::

    engine = ExportEngine(driver, database="neo4j")
    rows = engine.export_all()
    # rows is a list of MlExportRow (one per Experiment)
    dicts = engine.export_to_dicts()
    engine.export_csv("experiments.csv")
"""

from __future__ import annotations

import csv
import json
import logging
import time
from typing import Any, Optional

from .cypher import EXPORT_ALL_EXPERIMENTS
from .models import MlExportRow

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers to build row data from Neo4j records (dicts)
# ---------------------------------------------------------------------------


def _parse_metals_list(metals_raw: Any) -> list[dict[str, Any]]:
    """Normalize the metals list from a Neo4j record.

    Handles None, empty list, and list of dicts.  Each dict is cleaned to
    use lowercase role names (stripping the ``HAS_`` prefix from edge types).
    """
    if not metals_raw:
        return []
    cleaned: list[dict[str, Any]] = []
    for m in metals_raw:
        if not isinstance(m, dict):
            continue
        role = m.get("role", "")
        # Normalise edge type like "HAS_ACTIVE_METAL" → "active"
        if role.startswith("HAS_"):
            role = role.replace("HAS_", "").replace("_METAL", "").lower()
        cleaned.append({
            "element": m.get("element", ""),
            "role": role,
            "loading_wt_pct": m.get("loading_wt_pct"),
        })
    return cleaned


def _parse_feed_components(feed_json: Any) -> list[dict[str, Any]]:
    """Parse ``components_json`` from FeedComposition into a list of dicts."""
    if not feed_json:
        return []
    try:
        if isinstance(feed_json, str):
            components = json.loads(feed_json)
        else:
            components = feed_json
        if isinstance(components, list):
            return components
        return []
    except (json.JSONDecodeError, TypeError, ValueError):
        return []


def _record_to_row(record: dict[str, Any]) -> Optional[MlExportRow]:
    """Convert a Neo4j record dict to an MlExportRow, or None if no experiment_id."""
    experiment_id = record.get("experiment_id")
    if not experiment_id:
        return None

    return MlExportRow(
        experiment_id=str(experiment_id),
        paper_id=str(record.get("paper_id", "")),
        experiment_temperature_C=record.get("experiment_temperature_C"),
        conversion_pct=record.get("conversion_pct"),
        selectivity_pct=record.get("selectivity_pct"),
        yield_pct=record.get("yield_pct"),
        time_on_stream_h=record.get("time_on_stream_h"),
        catalyst_id=record.get("catalyst_id"),
        catalyst_name=record.get("catalyst_name"),
        support_name=record.get("support_name"),
        metals=_parse_metals_list(record.get("metals")),
        prep_methods=list(record.get("prep_methods") or []),
        test_condition_id=record.get("test_condition_id"),
        tc_temperature_C=record.get("tc_temperature_C"),
        pressure_bar=record.get("pressure_bar"),
        space_velocity=record.get("space_velocity"),
        space_velocity_type=record.get("space_velocity_type"),
        feed_components=_parse_feed_components(record.get("feed_components_json")),
        provenance_confidence=record.get("provenance_confidence"),
        schema_version=record.get("schema_version"),
        canonicalization_version=record.get("canonicalization_version"),
        extraction_version=record.get("extraction_version"),
    )


# ---------------------------------------------------------------------------
# ExportEngine
# ---------------------------------------------------------------------------


class ExportEngine:
    """Flat-feature-table export from the H2-SCR knowledge graph.

    Args:
        driver: ``neo4j.Driver`` instance.
        database: Neo4j database name (default ``"neo4j"``).
    """

    def __init__(
        self,
        driver: Any,
        database: str = "neo4j",
    ) -> None:
        self._driver = driver
        self._database = database

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def export_all(
        self,
        include_provenance: bool = True,
    ) -> list[MlExportRow]:
        """Export all experiments as a flat feature table.

        Args:
            include_provenance: If True (default), include Provenance
                confidence column.  If False, the query still returns
                provenance fields but they will likely be ``None``
                (the graph always links Provenance for fact-bearing
                nodes, so this parameter is a placeholder for future
                filtering).

        Returns:
            List of :class:`MlExportRow`, one per Experiment.
        """
        t0 = time.monotonic()

        with self._driver.session(database=self._database) as session:
            result = session.run(EXPORT_ALL_EXPERIMENTS)
            records = [dict(r) for r in result]

        rows: list[MlExportRow] = []
        for rec in records:
            row = _record_to_row(rec)
            if row is not None:
                rows.append(row)

        elapsed = time.monotonic() - t0
        logger.info(
            "ML_EXPORT: %d rows in %.3fs",
            len(rows), elapsed,
        )
        return rows

    def export_to_dicts(
        self,
        include_provenance: bool = True,
    ) -> list[dict[str, Any]]:
        """Export all experiments as a list of plain dicts.

        This is convenient for passing to ``pandas.DataFrame()`` or
        similar ML tooling.

        Args:
            include_provenance: Passed through to :meth:`export_all`.

        Returns:
            List of dicts, one per Experiment.  Metals and feed components
            are serialised as JSON strings for flat-table compatibility.
        """
        rows = self.export_all(include_provenance=include_provenance)
        return [_row_to_dict(r) for r in rows]

    def export_csv(
        self,
        path: str,
        include_provenance: bool = True,
    ) -> int:
        """Export all experiments to a CSV file.

        Args:
            path: File path for the CSV output.
            include_provenance: Passed through to :meth:`export_to_dicts`.

        Returns:
            Number of rows written.
        """
        dicts = self.export_to_dicts(include_provenance=include_provenance)
        if not dicts:
            # Write header only
            with open(path, "w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=[])
                writer.writeheader()
            return 0

        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=dicts[0].keys())
            writer.writeheader()
            writer.writerows(dicts)

        logger.info("ML_EXPORT CSV written to %s (%d rows)", path, len(dicts))
        return len(dicts)


# ---------------------------------------------------------------------------
# Serialisation helpers
# ---------------------------------------------------------------------------


def _row_to_dict(row: MlExportRow) -> dict[str, Any]:
    """Convert an MlExportRow to a plain dict with JSON-serialised list fields."""
    d = row.model_dump()
    # Serialise list fields to JSON strings for flat CSV/table compatibility
    if d.get("metals"):
        d["metals"] = json.dumps(d["metals"], separators=(",", ":"))
    else:
        d["metals"] = ""
    if d.get("feed_components"):
        d["feed_components"] = json.dumps(d["feed_components"], separators=(",", ":"))
    else:
        d["feed_components"] = ""
    if d.get("prep_methods"):
        d["prep_methods"] = json.dumps(d["prep_methods"], separators=(",", ":"))
    else:
        d["prep_methods"] = ""
    return d
