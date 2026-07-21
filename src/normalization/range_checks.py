"""Range check functions for numeric fields.

Each check returns a CheckResult-compatible dict:
{"check_name": str, "passed": bool, "detail": str|None, "node_id": str|None, "field_name": str|None}

Range check results are attached to ProvenancePointer.range_check on violating entities.
"""

from __future__ import annotations

from typing import Any, Optional


def check_loading_range(
    loading_wt_pct: float,
    node_id: str | None = None,
    max_val: float = 100.0,
) -> dict[str, Any]:
    """Check that a metal loading is within [0, max_val]."""
    passed = 0.0 <= loading_wt_pct <= max_val
    return {
        "check_name": "loading_range",
        "passed": passed,
        "detail": None if passed else f"Loading {loading_wt_pct} wt% outside [0, {max_val}]",
        "node_id": node_id,
        "field_name": "loading_wt_pct",
    }


def check_selectivity_range(
    selectivity_pct: float | None,
    node_id: str | None = None,
) -> dict[str, Any] | None:
    """Check that selectivity is within [0, 100] if provided."""
    if selectivity_pct is None:
        return None
    passed = 0.0 <= selectivity_pct <= 100.0
    return {
        "check_name": "selectivity_range",
        "passed": passed,
        "detail": None if passed else f"Selectivity {selectivity_pct}% outside [0, 100]",
        "node_id": node_id,
        "field_name": "selectivity_pct",
    }


def check_conversion_range(
    conversion_pct: float | None,
    node_id: str | None = None,
) -> dict[str, Any] | None:
    """Check that conversion is within [0, 100] if provided."""
    if conversion_pct is None:
        return None
    passed = 0.0 <= conversion_pct <= 100.0
    return {
        "check_name": "conversion_range",
        "passed": passed,
        "detail": None if passed else f"Conversion {conversion_pct}% outside [0, 100]",
        "node_id": node_id,
        "field_name": "conversion_pct",
    }


def check_yield_range(
    yield_pct: float | None,
    node_id: str | None = None,
) -> dict[str, Any] | None:
    """Check that yield is within [0, 100] if provided."""
    if yield_pct is None:
        return None
    passed = 0.0 <= yield_pct <= 100.0
    return {
        "check_name": "yield_range",
        "passed": passed,
        "detail": None if passed else f"Yield {yield_pct}% outside [0, 100]",
        "node_id": node_id,
        "field_name": "yield_pct",
    }


def check_selectivity_sum(
    experiments: list[Any],
    node_id: str | None = None,
    tolerance: float = 5.0,
) -> dict[str, Any] | None:
    """Check that selectivity values for a test condition sum ≈ 100%.

    Expects experiments with selectivity_pct attributes. Only checks if
    at least 2 experiments have selectivity values.
    """
    values = [
        exp.selectivity_pct
        for exp in experiments
        if getattr(exp, "selectivity_pct", None) is not None
    ]
    if len(values) < 2:
        return None
    total = sum(values)
    passed = abs(total - 100.0) <= tolerance
    return {
        "check_name": "selectivity_sum",
        "passed": passed,
        "detail": (
            None
            if passed
            else f"Selectivity sum {total:.1f}% deviates from 100% by >{tolerance}%"
        ),
        "node_id": node_id,
        "field_name": "selectivity_pct",
    }


def check_feed_sum(
    components: list[Any],
    node_id: str | None = None,
    tolerance: float = 5.0,
) -> dict[str, Any]:
    """Check that feed composition sums ≈ 100 mol%."""
    total = sum(c.mol_pct for c in components)
    passed = abs(total - 100.0) <= tolerance
    return {
        "check_name": "feed_sum",
        "passed": passed,
        "detail": (
            None
            if passed
            else f"Feed sum {total:.1f}% deviates from 100% by >{tolerance}%"
        ),
        "node_id": node_id,
        "field_name": "mol_pct",
    }


def check_dispersion_range(
    dispersion: float | None,
    node_id: str | None = None,
) -> dict[str, Any] | None:
    """Check that dispersion is within [0, 1] (fraction) if provided."""
    if dispersion is None:
        return None
    passed = 0.0 <= dispersion <= 1.0
    return {
        "check_name": "dispersion_range",
        "passed": passed,
        "detail": None if passed else f"Dispersion {dispersion} outside [0, 1]",
        "node_id": node_id,
        "field_name": "dispersion",
    }
