"""Unit conversion functions per quantity family.

Each function returns (canonical_value, conversion_note) where conversion_note
is a human-readable string logged to Provenance. Identity conversions return
the input value with note=None.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Vocabulary loading
# ---------------------------------------------------------------------------

_VOCAB_PATH = Path(__file__).resolve().parents[2] / "vocab" / "units.yaml"


def _load_units_vocab() -> dict[str, Any]:
    """Load and return the units vocabulary."""
    with open(_VOCAB_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


# ---------------------------------------------------------------------------
# Conversion function dispatch
# ---------------------------------------------------------------------------

def _identity(value: float, _unit: str) -> tuple[float, str | None]:
    return value, None


def _identity_note_vol(value: float, _unit: str) -> tuple[float, str | None]:
    return value, "vol% treated as mol% for ideal gases"


def _subtract_273_15(value: float, _unit: str) -> tuple[float, str | None]:
    return value - 273.15, "K → °C: subtract 273.15"


def _to_celsius_fahrenheit(value: float, _unit: str) -> tuple[float, str | None]:
    return (value - 32) * 5 / 9, "°F → °C: (F - 32) * 5/9"


def _multiply(factor: float, note: str) -> Any:
    """Return a conversion function that multiplies by a factor."""

    def _convert(value: float, _unit: str) -> tuple[float, str | None]:
        return value * factor, note

    return _convert


# Dispatch table: string name in YAML → callable(value, unit) → (canonical, note)
_CONVERSION_DISPATCH: dict[str, Any] = {
    "identity": _identity,
    "identity_note_vol": _identity_note_vol,
    "subtract_273.15": _subtract_273_15,
    "to_celsius_fahrenheit": _to_celsius_fahrenheit,
    # Multiplication factors
    "multiply_1.01325": _multiply(1.01325, "atm → bar: multiply by 1.01325"),
    "multiply_10": _multiply(10.0, "MPa → bar: multiply by 10"),
    "multiply_0.0689476": _multiply(0.0689476, "psi → bar: multiply by 0.0689476"),
    "multiply_0.00133322": _multiply(0.00133322, "torr/mmHg → bar: multiply by 0.00133322"),
    "multiply_3600": _multiply(3600.0, "s⁻¹ → h⁻¹ / h → s: multiply by 3600"),
    "multiply_60": _multiply(60.0, "min → s: multiply by 60"),
    "multiply_16.6667": _multiply(16.6667, "L/h → mL/min: multiply by 16.667"),
    "multiply_100": _multiply(100.0, "fraction → %: multiply by 100"),
    "multiply_1000": _multiply(1000.0, "μm → nm: multiply by 1000"),
    "multiply_0.1": _multiply(0.1, "Å → nm: multiply by 0.1"),
    # Division factors
    "divide_60": _multiply(1 / 60.0, "min → h: divide by 60"),
    "divide_3600": _multiply(1 / 3600.0, "s → h: divide by 3600"),
    "divide_100": _multiply(1 / 100.0, "kPa → bar: divide by 100"),
    "divide_100000": _multiply(1 / 100000.0, "Pa → bar: divide by 100000"),
}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

class UnitConverter:
    """Stateless unit converter backed by vocab/units.yaml."""

    def __init__(self) -> None:
        vocab = _load_units_vocab()
        self._families: dict[str, dict[str, Any]] = vocab.get("quantity_families", {})

    def convert(
        self, value: float, from_unit: str, quantity_family: str
    ) -> tuple[float, str | None]:
        """Convert *value* from *from_unit* to the canonical unit of *quantity_family*.

        Returns (canonical_value, conversion_note) where conversion_note is None
        for identity conversions.

        Raises ValueError if the quantity family or unit is unknown.
        """
        family = self._families.get(quantity_family)
        if family is None:
            raise ValueError(f"Unknown quantity family: {quantity_family!r}")

        canonical_unit = family["canonical_unit"]
        unit_info = family["input_units"].get(from_unit)
        if unit_info is None:
            raise ValueError(
                f"Unknown unit {from_unit!r} for quantity family {quantity_family!r}. "
                f"Known units: {list(family['input_units'].keys())}"
            )

        func_name = unit_info["to_canonical"]
        converter = _CONVERSION_DISPATCH.get(func_name)
        if converter is None:
            raise ValueError(f"Unknown conversion function: {func_name!r}")

        return converter(value, from_unit)

    def canonical_unit(self, quantity_family: str) -> str:
        """Return the canonical unit string for a quantity family."""
        family = self._families.get(quantity_family)
        if family is None:
            raise ValueError(f"Unknown quantity family: {quantity_family!r}")
        return family["canonical_unit"]

    def families(self) -> list[str]:
        """Return all known quantity family names."""
        return list(self._families.keys())
