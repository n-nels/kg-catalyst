"""Parse LLM JSON output into entity objects.

Handles validation, provenance pointer construction, and error recovery.
"""

from __future__ import annotations

import logging
from typing import Any

from schemas.entities.catalyst import Catalyst, MetalEdge
from schemas.entities.characterization import Characterization
from schemas.entities.feed import FeedComponent, FeedComposition
from schemas.entities.prep_method import PreparationMethod
from schemas.entities.reactor import Reactor
from schemas.entities.support import Support
from schemas.entities.test_condition import TestCondition
from schemas.parsed import ParsedBlock
from schemas.provenance import ProvenancePointer
from schemas.entities.experiment import Experiment

logger = logging.getLogger(__name__)


def _find_span_offset(text: str, span: str) -> tuple[int, int] | None:
    """Find character offset of span within text.

    Returns (char_start, char_end) or None if not found.
    """
    if not span:
        return None

    idx = text.find(span)
    if idx == -1:
        # Try case-insensitive search as fallback
        idx = text.lower().find(span.lower())
    if idx == -1:
        return None

    return idx, idx + len(span)


def _make_provenance_pointer(
    block_id: str,
    block_text: str,
    supporting_text: str,
    confidence: float,
    field_name: str | None = None,
    raw_value: str | None = None,
    raw_unit: str | None = None,
) -> ProvenancePointer:
    """Construct a ProvenancePointer from supporting text."""
    span = _find_span_offset(block_text, supporting_text)
    if span:
        char_start, char_end = span
        status = "extracted"
    else:
        char_start, char_end = 0, 0
        status = "ambiguous"
        confidence = min(confidence, 0.3)
        logger.debug("Could not find span in block %s: %s", block_id, supporting_text[:50])

    return ProvenancePointer(
        block_id=block_id,
        char_start=char_start,
        char_end=char_end,
        confidence=confidence,
        status=status,
        field_name=field_name,
        raw_value=raw_value,
        raw_unit=raw_unit,
    )


def _parse_metal(raw: dict[str, Any], block_id: str, block_text: str) -> MetalEdge | None:
    """Parse a metal entry from LLM output."""
    try:
        element = str(raw.get("element", "")).lower().strip()
        role = raw.get("role", "active")
        loading_raw = raw.get("loading_wt_pct")
        loading = float(loading_raw) if loading_raw is not None else 0.0

        # Validate role
        if role not in ("active", "promoter", "dopant"):
            logger.warning("Invalid metal role '%s', defaulting to 'active'", role)
            role = "active"

        supporting_text = raw.get("supporting_text", "")
        prov = _make_provenance_pointer(
            block_id=block_id,
            block_text=block_text,
            supporting_text=supporting_text,
            confidence=0.8,
            field_name="metals",
            raw_value=str(raw.get("raw_value", loading)),
            raw_unit=raw.get("raw_unit"),
        )

        return MetalEdge(
            element=element,
            role=role,  # type: ignore[arg-type]
            loading_wt_pct=loading,
        )
    except Exception as e:
        logger.warning("Failed to parse metal: %s", e)
        return None


def _parse_catalyst(
    raw: dict[str, Any],
    blocks: list[ParsedBlock],
) -> Catalyst | None:
    """Parse a catalyst entry from LLM output."""
    try:
        supporting_text = raw.get("supporting_text", "")

        # Find which block contains this text
        block_id = ""
        block_text = ""
        found = _find_block_for_span(blocks, supporting_text)
        if found:
            block_id, block_text = found

        metals = []
        for m in raw.get("metals", []):
            metal = _parse_metal(m, block_id, block_text)
            if metal:
                metals.append(metal)

        if not metals:
            return None

        prov = _make_provenance_pointer(
            block_id=block_id,
            block_text=block_text,
            supporting_text=supporting_text,
            confidence=0.8,
            field_name="catalyst",
        )

        # Parse optional numeric fields
        particle_size = raw.get("particle_size_nm")
        if particle_size is not None:
            particle_size = float(particle_size)

        bet_area = raw.get("bet_area_m2_per_g")
        if bet_area is not None:
            bet_area = float(bet_area)

        dispersion = raw.get("dispersion")
        if dispersion is not None:
            dispersion = float(dispersion)

        return Catalyst(
            canonical_name=raw.get("canonical_name"),
            support_id=None,  # Will be resolved in normalization
            metals=metals,
            particle_size_nm=particle_size,
            bet_area_m2_per_g=bet_area,
            dispersion=dispersion,
            provenance_pointers=[prov],
        )
    except Exception as e:
        logger.warning("Failed to parse catalyst: %s", e)
        return None


def _parse_support(
    raw: dict[str, Any],
    blocks: list[ParsedBlock],
) -> Support | None:
    """Parse a support entry from LLM output."""
    try:
        name = raw.get("canonical_name", "")
        if not name:
            return None

        supporting_text = raw.get("supporting_text", "")
        block_id, block_text = "", ""
        found = _find_block_for_span(blocks, supporting_text)
        if found:
            block_id, block_text = found

        prov = _make_provenance_pointer(
            block_id=block_id,
            block_text=block_text,
            supporting_text=supporting_text,
            confidence=0.8,
            field_name="support",
        )

        return Support(
            canonical_name=name,
            family=raw.get("family"),
            provenance_pointers=[prov],
        )
    except Exception as e:
        logger.warning("Failed to parse support: %s", e)
        return None


def _parse_feed(
    raw: dict[str, Any],
    blocks: list[ParsedBlock],
) -> FeedComposition | None:
    """Parse a feed composition entry from LLM output."""
    try:
        components = []
        for c in raw.get("components", []):
            species = c.get("species", "")
            mol_pct = float(c.get("mol_pct", 0))
            if species:
                components.append(FeedComponent(
                    species=species,
                    mol_pct=mol_pct,
                ))

        if not components:
            return None

        supporting_text = raw.get("supporting_text", "")
        block_id, block_text = "", ""
        found = _find_block_for_span(blocks, supporting_text)
        if found:
            block_id, block_text = found

        prov = _make_provenance_pointer(
            block_id=block_id,
            block_text=block_text,
            supporting_text=supporting_text,
            confidence=0.8,
            field_name="feed",
        )

        return FeedComposition(
            components=components,
            provenance_pointers=[prov],
        )
    except Exception as e:
        logger.warning("Failed to parse feed: %s", e)
        return None


def _parse_prep_method(
    raw: dict[str, Any],
    blocks: list[ParsedBlock],
) -> PreparationMethod | None:
    """Parse a preparation method entry from LLM output."""
    try:
        method_family = raw.get("method_family", "")
        if not method_family:
            return None

        # Parse optional numeric fields
        calc_temp = raw.get("calcination_temp_C")
        if calc_temp is not None:
            calc_temp = int(calc_temp)

        stirring = raw.get("stirring_rate_rpm")
        if stirring is not None:
            stirring = int(stirring)

        drying = raw.get("drying_time_h")
        if drying is not None:
            drying = float(drying)

        ramp = raw.get("ramp_rate_C_per_min")
        if ramp is not None:
            ramp = float(ramp)

        ph = raw.get("ph")
        if ph is not None:
            ph = float(ph)

        supporting_text = raw.get("supporting_text", "")
        block_id, block_text = "", ""
        found = _find_block_for_span(blocks, supporting_text)
        if found:
            block_id, block_text = found

        prov = _make_provenance_pointer(
            block_id=block_id,
            block_text=block_text,
            supporting_text=supporting_text,
            confidence=0.8,
            field_name="prep_method",
        )

        return PreparationMethod(
            method_family=method_family,
            calcination_temp_C=calc_temp,
            calcination_atmosphere=raw.get("calcination_atmosphere"),
            precursor=raw.get("precursor"),
            stirring_rate_rpm=stirring,
            drying_time_h=drying,
            ramp_rate_C_per_min=ramp,
            ph=ph,
            provenance_pointers=[prov],
        )
    except Exception as e:
        logger.warning("Failed to parse prep method: %s", e)
        return None


def _parse_reactor(
    raw: dict[str, Any],
    blocks: list[ParsedBlock],
) -> Reactor | None:
    """Parse a reactor entry from LLM output."""
    try:
        supporting_text = raw.get("supporting_text", "")
        block_id, block_text = "", ""
        found = _find_block_for_span(blocks, supporting_text)
        if found:
            block_id, block_text = found

        prov = _make_provenance_pointer(
            block_id=block_id,
            block_text=block_text,
            supporting_text=supporting_text,
            confidence=0.8,
            field_name="reactor",
        )

        return Reactor(
            paper_id="",  # Will be set by extract.py
            seq=0,  # Will be assigned by extract.py
            type=raw.get("type"),
            bed_geometry=raw.get("bed_geometry"),
            dimensions=raw.get("dimensions"),
            provenance_pointers=[prov],
        )
    except Exception as e:
        logger.warning("Failed to parse reactor: %s", e)
        return None


def _parse_test_condition(
    raw: dict[str, Any],
    blocks: list[ParsedBlock],
) -> TestCondition | None:
    """Parse a test condition entry from LLM output."""
    try:
        temp = raw.get("temperature_C")
        if temp is not None:
            temp = int(temp)

        pressure = raw.get("pressure_bar")
        if pressure is not None:
            pressure = float(pressure)

        sv = raw.get("space_velocity")
        if sv is not None:
            sv = float(sv)

        sv_type = raw.get("space_velocity_type")
        if sv_type and sv_type not in ("GHSV", "WHSV", "space_time"):
            sv_type = None

        supporting_text = raw.get("supporting_text", "")
        block_id, block_text = "", ""
        found = _find_block_for_span(blocks, supporting_text)
        if found:
            block_id, block_text = found

        prov = _make_provenance_pointer(
            block_id=block_id,
            block_text=block_text,
            supporting_text=supporting_text,
            confidence=0.8,
            field_name="test_condition",
        )

        return TestCondition(
            paper_id="",  # Will be set by extract.py
            seq=0,  # Will be assigned by extract.py
            temperature_C=temp,
            pressure_bar=pressure,
            space_velocity=sv,
            space_velocity_type=sv_type,  # type: ignore[arg-type]
            provenance_pointers=[prov],
        )
    except Exception as e:
        logger.warning("Failed to parse test condition: %s", e)
        return None


def _parse_experiment(
    raw: dict[str, Any],
    blocks: list[ParsedBlock],
) -> Experiment | None:
    """Parse an experiment entry from LLM output."""

    try:
        temp = raw.get("temperature_C")
        if temp is not None:
            temp = int(temp)

        conv = raw.get("conversion_pct")
        if conv is not None:
            conv = float(conv)

        sel = raw.get("selectivity_pct")
        if sel is not None:
            sel = float(sel)

        yld = raw.get("yield_pct")
        if yld is not None:
            yld = float(yld)

        tos = raw.get("time_on_stream_h")
        if tos is not None:
            tos = float(tos)

        supporting_text = raw.get("supporting_text", "")
        block_id, block_text = "", ""
        found = _find_block_for_span(blocks, supporting_text)
        if found:
            block_id, block_text = found

        prov = _make_provenance_pointer(
            block_id=block_id,
            block_text=block_text,
            supporting_text=supporting_text,
            confidence=0.8,
            field_name="experiment",
        )

        return Experiment(
            paper_id="",  # Will be set by extract.py
            testcond_seq=0,  # Will be set by extract.py
            seq=0,  # Will be assigned by extract.py
            temperature_C=temp,
            conversion_pct=conv,
            selectivity_pct=sel,
            yield_pct=yld,
            time_on_stream_h=tos,
            provenance_pointers=[prov],
        )
    except Exception as e:
        logger.warning("Failed to parse experiment: %s", e)
        return None


def _parse_characterization(
    raw: dict[str, Any],
    blocks: list[ParsedBlock],
) -> Characterization | None:
    """Parse a characterization entry from LLM output."""
    try:
        technique = raw.get("technique", "")
        if not technique:
            return None

        crystal = raw.get("crystallite_size_nm")
        if crystal is not None:
            crystal = float(crystal)

        bet = raw.get("bet_surface_area_m2_per_g")
        if bet is not None:
            bet = float(bet)

        particle = raw.get("particle_size_nm")
        if particle is not None:
            particle = float(particle)

        disp = raw.get("dispersion_pct")
        if disp is not None:
            disp = float(disp)

        supporting_text = raw.get("supporting_text", "")
        block_id, block_text = "", ""
        found = _find_block_for_span(blocks, supporting_text)
        if found:
            block_id, block_text = found

        prov = _make_provenance_pointer(
            block_id=block_id,
            block_text=block_text,
            supporting_text=supporting_text,
            confidence=0.8,
            field_name="characterization",
        )

        return Characterization(
            paper_id="",  # Will be set by extract.py
            technique=technique,
            seq=0,  # Will be assigned by extract.py
            key_finding=raw.get("key_finding"),
            crystallite_size_nm=crystal,
            bet_surface_area_m2_per_g=bet,
            particle_size_nm=particle,
            dispersion_pct=disp,
            provenance_pointers=[prov],
        )
    except Exception as e:
        logger.warning("Failed to parse characterization: %s", e)
        return None


def _find_block_for_span(
    blocks: list[ParsedBlock],
    supporting_text: str,
) -> tuple[str, str] | None:
    """Find which block contains the supporting text.

    Returns (block_id, block_text) or None.
    """
    for block in blocks:
        if supporting_text in block.text:
            return block.block_id, block.text
    return None


def _resolve_block_text(
    blocks: list[ParsedBlock],
    block_id: str,
) -> str:
    """Find the text content of a block by ID."""
    for block in blocks:
        if block.block_id == block_id:
            return block.text
    return ""


def parse_pass1_output(
    llm_output: dict[str, Any],
    blocks: list[ParsedBlock],
) -> dict[str, Any]:
    """Parse Pass 1 LLM output into entity lists.

    Returns dict with keys: catalysts, supports, feeds, prep_methods,
    reactors, characterizations.
    """
    result = {
        "catalysts": [],
        "supports": [],
        "feeds": [],
        "prep_methods": [],
        "reactors": [],
        "characterizations": [],
    }

    # Parse catalysts
    for raw in llm_output.get("catalysts", []):
        cat = _parse_catalyst(raw, blocks)
        if cat:
            result["catalysts"].append(cat)

    # Parse supports
    for raw in llm_output.get("supports", []):
        sup = _parse_support(raw, blocks)
        if sup:
            result["supports"].append(sup)

    # Parse feeds
    for raw in llm_output.get("feeds", []):
        feed = _parse_feed(raw, blocks)
        if feed:
            result["feeds"].append(feed)

    # Parse prep methods
    for raw in llm_output.get("prep_methods", []):
        prep = _parse_prep_method(raw, blocks)
        if prep:
            result["prep_methods"].append(prep)

    # Parse reactors
    for raw in llm_output.get("reactors", []):
        reactor = _parse_reactor(raw, blocks)
        if reactor:
            result["reactors"].append(reactor)

    # Parse characterizations
    for raw in llm_output.get("characterizations", []):
        char = _parse_characterization(raw, blocks)
        if char:
            result["characterizations"].append(char)

    logger.info(
        "Parsed Pass 1: %d catalysts, %d supports, %d feeds, %d prep_methods, "
        "%d reactors, %d characterizations",
        len(result["catalysts"]),
        len(result["supports"]),
        len(result["feeds"]),
        len(result["prep_methods"]),
        len(result["reactors"]),
        len(result["characterizations"]),
    )

    return result


def parse_pass2_output(
    llm_output: dict[str, Any],
    blocks: list[ParsedBlock],
) -> dict[str, list]:
    """Parse Pass 2 LLM output into entity lists.

    Returns dict with keys: test_conditions, experiments.
    """
    result = {
        "test_conditions": [],
        "experiments": [],
    }

    # Parse test conditions
    for raw in llm_output.get("test_conditions", []):
        tc = _parse_test_condition(raw, blocks)
        if tc:
            result["test_conditions"].append(tc)

    # Parse experiments
    for raw in llm_output.get("experiments", []):
        exp = _parse_experiment(raw, blocks)
        if exp:
            result["experiments"].append(exp)

    logger.info(
        "Parsed Pass 2: %d test_conditions, %d experiments",
        len(result["test_conditions"]),
        len(result["experiments"]),
    )

    return result
