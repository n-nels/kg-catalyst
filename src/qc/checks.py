"""QC check functions — range, coherence, completeness, space-velocity, version-integrity.

Each function accepts plain data (lists of dicts from Cypher results) and
returns a list of CheckResult-compatible dicts.  No Neo4j dependency;
the orchestrator in qc.py handles data fetching.
"""

from __future__ import annotations

from typing import Any

from schemas.manifests import CheckResult


# ---------------------------------------------------------------------------
# Range checks
# ---------------------------------------------------------------------------

def check_loading_ranges(
    catalysts: list[dict[str, Any]],
    max_val: float = 100.0,
) -> list[CheckResult]:
    """Check that every metal loading is within [0, max_val]."""
    results: list[CheckResult] = []
    for cat in catalysts:
        for m in cat.get("metals", []):
            loading = m.get("loading_wt_pct")
            if loading is None:
                continue
            passed = 0.0 <= loading <= max_val
            results.append(CheckResult(
                check_name="loading_range",
                passed=passed,
                detail=None if passed else f"Loading {loading} wt% outside [0, {max_val}]",
                node_id=cat.get("id"),
                field_name="loading_wt_pct",
            ))
    return results


def check_selectivity_ranges(
    experiments: list[dict[str, Any]],
) -> list[CheckResult]:
    """Check that selectivity is within [0, 100] if provided."""
    results: list[CheckResult] = []
    for exp in experiments:
        sel = exp.get("selectivity_pct")
        if sel is None:
            continue
        passed = 0.0 <= sel <= 100.0
        results.append(CheckResult(
            check_name="selectivity_range",
            passed=passed,
            detail=None if passed else f"Selectivity {sel}% outside [0, 100]",
            node_id=exp.get("id"),
            field_name="selectivity_pct",
        ))
    return results


def check_conversion_ranges(
    experiments: list[dict[str, Any]],
) -> list[CheckResult]:
    """Check that conversion is within [0, 100] if provided."""
    results: list[CheckResult] = []
    for exp in experiments:
        conv = exp.get("conversion_pct")
        if conv is None:
            continue
        passed = 0.0 <= conv <= 100.0
        results.append(CheckResult(
            check_name="conversion_range",
            passed=passed,
            detail=None if passed else f"Conversion {conv}% outside [0, 100]",
            node_id=exp.get("id"),
            field_name="conversion_pct",
        ))
    return results


def check_yield_ranges(
    experiments: list[dict[str, Any]],
) -> list[CheckResult]:
    """Check that yield is within [0, 100] if provided."""
    results: list[CheckResult] = []
    for exp in experiments:
        yld = exp.get("yield_pct")
        if yld is None:
            continue
        passed = 0.0 <= yld <= 100.0
        results.append(CheckResult(
            check_name="yield_range",
            passed=passed,
            detail=None if passed else f"Yield {yld}% outside [0, 100]",
            node_id=exp.get("id"),
            field_name="yield_pct",
        ))
    return results


def check_dispersion_ranges(
    catalysts: list[dict[str, Any]],
) -> list[CheckResult]:
    """Check that dispersion is within [0, 1] (fraction) if provided."""
    results: list[CheckResult] = []
    for cat in catalysts:
        disp = cat.get("dispersion")
        if disp is None:
            continue
        passed = 0.0 <= disp <= 1.0
        results.append(CheckResult(
            check_name="dispersion_range",
            passed=passed,
            detail=None if passed else f"Dispersion {disp} outside [0, 1]",
            node_id=cat.get("id"),
            field_name="dispersion",
        ))
    return results


# ---------------------------------------------------------------------------
# Coherence checks
# ---------------------------------------------------------------------------

def check_selectivity_sums(
    experiments: list[dict[str, Any]],
    tolerance: float = 5.0,
) -> list[CheckResult]:
    """Check that selectivity values for each test condition sum ≈ 100%.

    Groups experiments by test_condition_id.  Only checks groups with ≥2
    experiments that have selectivity values.
    """
    from collections import defaultdict

    tc_groups: dict[str | None, list[dict[str, Any]]] = defaultdict(list)
    for exp in experiments:
        tc_id = exp.get("test_condition_id")
        if exp.get("selectivity_pct") is not None:
            tc_groups[tc_id].append(exp)

    results: list[CheckResult] = []
    for tc_id, exps in tc_groups.items():
        if len(exps) < 2:
            continue
        total = sum(e["selectivity_pct"] for e in exps)
        passed = abs(total - 100.0) <= tolerance
        detail = None if passed else (
            f"Selectivity sum {total:.1f}% deviates from 100% by >{tolerance}%"
        )
        results.append(CheckResult(
            check_name="selectivity_sum",
            passed=passed,
            detail=detail,
            node_id=tc_id,
            field_name="selectivity_pct",
        ))
    return results


def check_metal_loading_sums(
    catalysts: list[dict[str, Any]],
) -> list[CheckResult]:
    """Check that total metal loading per catalyst ≤ 100 wt%."""
    results: list[CheckResult] = []
    for cat in catalysts:
        metals = cat.get("metals", [])
        if not metals:
            continue
        total = sum(m.get("loading_wt_pct", 0) for m in metals if m.get("loading_wt_pct") is not None)
        passed = total <= 100.0
        results.append(CheckResult(
            check_name="metal_loading_sum",
            passed=passed,
            detail=None if passed else f"Total metal loading {total:.1f} wt% exceeds 100%",
            node_id=cat.get("id"),
            field_name="loading_wt_pct",
        ))
    return results


def check_feed_sums(
    test_conditions: list[dict[str, Any]],
    tolerance: float = 5.0,
) -> list[CheckResult]:
    """Check that feed composition sums ≈ 100 mol%."""
    import json

    results: list[CheckResult] = []
    for tc in test_conditions:
        components_json = tc.get("components_json")
        if not components_json:
            continue
        try:
            components = json.loads(components_json)
        except (json.JSONDecodeError, TypeError):
            results.append(CheckResult(
                check_name="feed_sum",
                passed=False,
                detail="Feed components_json is not valid JSON",
                node_id=tc.get("id"),
                field_name="components_json",
            ))
            continue
        total = sum(c.get("mol_pct", 0) for c in components)
        passed = abs(total - 100.0) <= tolerance
        detail = None if passed else (
            f"Feed sum {total:.1f}% deviates from 100% by >{tolerance}%"
        )
        results.append(CheckResult(
            check_name="feed_sum",
            passed=passed,
            detail=detail,
            node_id=tc.get("feed_id"),
            field_name="mol_pct",
        ))
    return results


# ---------------------------------------------------------------------------
# Completeness checks
# ---------------------------------------------------------------------------

def check_catalyst_has_active_metal(
    catalysts: list[dict[str, Any]],
) -> list[CheckResult]:
    """Every Catalyst must have ≥1 HAS_ACTIVE_METAL edge."""
    results: list[CheckResult] = []
    for cat in catalysts:
        metals = cat.get("metals", [])
        has_active = any(m.get("role") == "HAS_ACTIVE_METAL" for m in metals)
        results.append(CheckResult(
            check_name="catalyst_has_active_metal",
            passed=has_active,
            detail=None if has_active else f"Catalyst {cat.get('id')} has no active metal",
            node_id=cat.get("id"),
            field_name="metals",
        ))
    return results


def check_catalyst_supported_on(
    catalysts: list[dict[str, Any]],
) -> list[CheckResult]:
    """Every Catalyst must have exactly one SUPPORTED_ON edge."""
    results: list[CheckResult] = []
    for cat in catalysts:
        has_support = cat.get("support_id") is not None
        results.append(CheckResult(
            check_name="catalyst_supported_on",
            passed=has_support,
            detail=None if has_support else f"Catalyst {cat.get('id')} has no SUPPORTED_ON",
            node_id=cat.get("id"),
            field_name="support_id",
        ))
    return results


def check_experiment_has_temperature(
    experiments: list[dict[str, Any]],
) -> list[CheckResult]:
    """Every Experiment must have a temperature value."""
    results: list[CheckResult] = []
    for exp in experiments:
        has_temp = exp.get("temperature_C") is not None
        results.append(CheckResult(
            check_name="experiment_has_temperature",
            passed=has_temp,
            detail=None if has_temp else f"Experiment {exp.get('id')} missing temperature",
            node_id=exp.get("id"),
            field_name="temperature_C",
        ))
    return results


def check_experiment_linked_testcondition(
    experiments: list[dict[str, Any]],
) -> list[CheckResult]:
    """Every Experiment must have a linked TestCondition."""
    results: list[CheckResult] = []
    for exp in experiments:
        has_tc = exp.get("test_condition_id") is not None
        results.append(CheckResult(
            check_name="experiment_linked_testcondition",
            passed=has_tc,
            detail=None if has_tc else f"Experiment {exp.get('id')} has no linked TestCondition",
            node_id=exp.get("id"),
            field_name="test_condition_id",
        ))
    return results


def check_fact_nodes_have_provenance(
    fact_nodes: list[dict[str, Any]],
) -> list[CheckResult]:
    """Every fact-bearing node must have a HAS_PROVENANCE sidecar."""
    results: list[CheckResult] = []
    for node in fact_nodes:
        has_prov = node.get("provenance_id") is not None
        results.append(CheckResult(
            check_name="fact_node_has_provenance",
            passed=has_prov,
            detail=None if has_prov else (
                f"{node.get('label')} node {node.get('id')} has no provenance"
            ),
            node_id=node.get("id"),
            field_name="provenance",
        ))
    return results


# ---------------------------------------------------------------------------
# Space-velocity consistency checks
# ---------------------------------------------------------------------------

def check_space_velocity_values(
    test_conditions: list[dict[str, Any]],
) -> list[CheckResult]:
    """Space velocity must be positive when provided; type must be consistent."""
    results: list[CheckResult] = []
    for tc in test_conditions:
        sv = tc.get("space_velocity")
        sv_type = tc.get("space_velocity_type")
        tc_id = tc.get("id")

        if sv is not None and sv_type is not None:
            passed = sv > 0
            results.append(CheckResult(
                check_name="space_velocity_positive",
                passed=passed,
                detail=None if passed else f"Space velocity {sv} (type={sv_type}) is not positive",
                node_id=tc_id,
                field_name="space_velocity",
            ))
        elif sv is not None and sv_type is None:
            results.append(CheckResult(
                check_name="space_velocity_type_missing",
                passed=False,
                detail=f"Space velocity {sv} provided but type is missing",
                node_id=tc_id,
                field_name="space_velocity_type",
            ))
    return results


# ---------------------------------------------------------------------------
# Version-integrity checks
# ---------------------------------------------------------------------------

def check_version_stamps(
    version_records: list[dict[str, Any]],
) -> list[CheckResult]:
    """All version stamps must be present and non-empty."""
    results: list[CheckResult] = []
    for rec in version_records:
        label = rec.get("label", "unknown")
        for field in ("schema_version", "canonicalization_version", "extraction_version"):
            val = rec.get(field)
            passed = val is not None and val != ""
            results.append(CheckResult(
                check_name="version_stamp_present",
                passed=passed,
                detail=None if passed else f"{label} node missing {field}",
                node_id=None,
                field_name=field,
            ))
    return results
