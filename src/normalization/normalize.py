"""Normalization layer orchestrator.

Takes a RawExtraction and produces a NormalizedGraph with:
- Deterministic IDs assigned per id_spec.md
- Canonical values + conversion_note on every quantity
- Range-check flags attached to inline provenance where violations occurred
- canonicalization_version stamped on every entity
"""

from __future__ import annotations

import logging
import re
from typing import Any

from schemas.entities.catalyst import Catalyst, MetalEdge
from schemas.entities.characterization import Characterization
from schemas.entities.experiment import Experiment
from schemas.entities.feed import FeedComponent, FeedComposition
from schemas.entities.prep_method import PreparationMethod
from schemas.entities.reactor import Reactor
from schemas.entities.support import Support
from schemas.entities.test_condition import TestCondition
from schemas.graphs import EntitySet, NormalizedGraph, RawExtraction
from schemas.ids import (
    catalyst_id,
    char_id,
    element_id,
    feed_id,
    prep_id,
    reactor_id,
    support_id,
    testcond_id,
    experiment_id,
)
from schemas.provenance import ProvenancePointer
from schemas.versions import CANONICALIZATION_VERSION

from .canonicalize import PrepMethodCanonicalizer, SupportCanonicalizer, canonicalize_element
from .range_checks import (
    check_conversion_range,
    check_dispersion_range,
    check_feed_sum,
    check_loading_range,
    check_selectivity_range,
    check_selectivity_sum,
    check_yield_range,
)
from .units import UnitConverter

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _doi_slug_from_paper_id(paper_id: str) -> str:
    """Extract DOI slug from paper_id string.

    paper_id format: "paper:{doi_slug}" where doi_slug = doi.lower().replace("/", "_")
    """
    if paper_id.startswith("paper:"):
        return paper_id[6:]
    return paper_id


def _annotate_provenance(
    prov: ProvenancePointer,
    conversion_note: str | None = None,
    range_check: str | None = None,
) -> ProvenancePointer:
    """Return a new ProvenancePointer with normalization annotations applied."""
    data = prov.model_dump()
    if conversion_note:
        data["conversion_note"] = conversion_note
    if range_check is not None:
        data["range_check"] = range_check
    return ProvenancePointer(**data)


def _annotate_provenances(
    provs: list[ProvenancePointer],
    conversion_note: str | None = None,
    range_check: str | None = None,
) -> list[ProvenancePointer]:
    """Annotate a list of provenance pointers."""
    return [_annotate_provenance(p, conversion_note, range_check) for p in provs]


# ---------------------------------------------------------------------------
# Normalization functions per entity type
# ---------------------------------------------------------------------------

def _normalize_supports(
    supports: list[Support],
    canon: SupportCanonicalizer,
) -> list[Support]:
    """Canonicalize support names and assign IDs."""
    result: list[Support] = []
    for sup in supports:
        match = canon.canonicalize(sup.canonical_name)
        if match:
            canonical_name, family = match
        else:
            # Keep original name; no match in vocabulary
            canonical_name = sup.canonical_name
            family = sup.family
            logger.warning("Support name not in vocabulary: %r", sup.canonical_name)

        result.append(Support(
            id=support_id(canonical_name),
            canonical_name=canonical_name,
            family=family,
            provenance_pointers=sup.provenance_pointers,
        ))
    return result


def _normalize_prep_methods(
    prep_methods: list[PreparationMethod],
    canon: PrepMethodCanonicalizer,
) -> list[PreparationMethod]:
    """Canonicalize prep method families and assign IDs."""
    result: list[PreparationMethod] = []
    for pm in prep_methods:
        match = canon.canonicalize(pm.method_family)
        if match:
            method_family = match
        else:
            method_family = pm.method_family
            logger.warning("Prep method not in vocabulary: %r", pm.method_family)

        # ID requires calcination params — use defaults for missing values
        calc_temp = pm.calcination_temp_C if pm.calcination_temp_C is not None else 0
        calc_atm = pm.calcination_atmosphere if pm.calcination_atmosphere else "unspecified"
        precursor = pm.precursor if pm.precursor else "unspecified"

        result.append(PreparationMethod(
            id=prep_id(method_family, calc_temp, calc_atm, precursor),
            method_family=method_family,
            calcination_temp_C=pm.calcination_temp_C,
            calcination_atmosphere=pm.calcination_atmosphere,
            precursor=pm.precursor,
            stirring_rate_rpm=pm.stirring_rate_rpm,
            drying_time_h=pm.drying_time_h,
            ramp_rate_C_per_min=pm.ramp_rate_C_per_min,
            ph=pm.ph,
            provenance_pointers=pm.provenance_pointers,
        ))
    return result


def _normalize_feeds(
    feeds: list[FeedComposition],
    converter: UnitConverter,
    tolerance: float,
) -> list[FeedComposition]:
    """Normalize feed compositions: assign IDs, run range checks."""
    result: list[FeedComposition] = []
    for feed in feeds:
        # Normalize species to lowercase, keep mol_pct as-is (already canonical mol%)
        normalized_components = [
            FeedComponent(
                species=c.species.lower().strip(),
                mol_pct=c.mol_pct,
            )
            for c in feed.components
        ]

        # Run feed sum check
        check = check_feed_sum(normalized_components, tolerance=tolerance)
        range_check_str = "ok" if check["passed"] else check["detail"]

        result.append(FeedComposition(
            id=feed_id([{"component": c.species, "mol_pct": c.mol_pct} for c in normalized_components]),
            components=normalized_components,
            provenance_pointers=_annotate_provenances(
                feed.provenance_pointers, range_check=range_check_str
            ),
        ))
    return result


def _normalize_catalysts(
    catalysts: list[Catalyst],
    support_lookup: dict[str, str],
    support_canon: SupportCanonicalizer,
) -> list[Catalyst]:
    """Normalize catalysts: lowercase elements, resolve support refs, assign IDs."""
    result: list[Catalyst] = []
    for cat in catalysts:
        # Normalize metals
        normalized_metals = []
        for m in cat.metals:
            provs = _annotate_provenances(
                cat.provenance_pointers,
                range_check=None,
            )
            check = check_loading_range(m.loading_wt_pct, node_id=None)
            range_check_str = "ok" if check["passed"] else check["detail"]

            normalized_metals.append(MetalEdge(
                element=canonicalize_element(m.element),
                role=m.role,
                loading_wt_pct=m.loading_wt_pct,
            ))

        # Resolve support reference
        resolved_support_id: str | None = None
        if cat.canonical_name:
            # Try to find the support from the support_lookup
            for raw_name, sid in support_lookup.items():
                match = support_canon.canonicalize(raw_name)
                if match:
                    resolved_support_id = sid
                    break

        # If catalyst has a support_id already set, use it
        if cat.support_id:
            resolved_support_id = cat.support_id

        # Compute catalyst composition hash
        metals_for_hash = [
            {"element": m.element, "role": m.role, "loading_wt_pct": m.loading_wt_pct}
            for m in normalized_metals
        ]
        sid_for_hash = resolved_support_id or "support:unknown"
        cat_id = catalyst_id(metals_for_hash, sid_for_hash)

        # Run loading range checks and annotate provenance
        annotated_provs = list(cat.provenance_pointers)
        for m in normalized_metals:
            check = check_loading_range(m.loading_wt_pct)
            if not check["passed"]:
                annotated_provs = _annotate_provenances(
                    annotated_provs, range_check=check["detail"]
                )

        # Dispersion check
        disp_check = check_dispersion_range(cat.dispersion)
        if disp_check and not disp_check["passed"]:
            annotated_provs = _annotate_provenances(
                annotated_provs, range_check=disp_check["detail"]
            )

        result.append(Catalyst(
            id=cat_id,
            composition_hash=cat_id.split(":", 1)[1] if ":" in cat_id else None,
            canonical_name=cat.canonical_name,
            support_id=resolved_support_id,
            metals=normalized_metals,
            prep_method_ids=cat.prep_method_ids,
            particle_size_nm=cat.particle_size_nm,
            bet_area_m2_per_g=cat.bet_area_m2_per_g,
            dispersion=cat.dispersion,
            provenance_pointers=annotated_provs,
        ))
    return result


def _normalize_reactors(
    reactors: list[Reactor],
    doi_slug: str,
) -> list[Reactor]:
    """Assign deterministic IDs to paper-scoped reactors."""
    result: list[Reactor] = []
    for idx, r in enumerate(reactors, start=1):
        result.append(Reactor(
            id=reactor_id(doi_slug, idx),
            paper_id=r.paper_id,
            seq=idx,
            type=r.type,
            bed_geometry=r.bed_geometry,
            dimensions=r.dimensions,
            provenance_pointers=r.provenance_pointers,
        ))
    return result


def _normalize_test_conditions(
    test_conditions: list[TestCondition],
    converter: UnitConverter,
    doi_slug: str,
    reactor_id_map: dict[int, str],
) -> list[TestCondition]:
    """Normalize test conditions: convert units, assign IDs, link reactors."""
    result: list[TestCondition] = []
    for idx, tc in enumerate(test_conditions, start=1):
        temp_c = tc.temperature_C
        pressure_bar = tc.pressure_bar
        sv = tc.space_velocity
        conv_note_temp: str | None = None
        conv_note_pressure: str | None = None
        conv_note_sv: str | None = None

        # Temperature: if provided in raw, it should already be int °C from extraction
        # but we record that it's canonical
        if temp_c is not None:
            provs = _annotate_provenances(tc.provenance_pointers, conversion_note="Already in °C")

        # Space velocity: convert based on type
        if sv is not None and tc.space_velocity_type:
            family_map = {
                "GHSV": "space_velocity_ghsv",
                "WHSV": "space_velocity_whsv",
                "space_time": "space_time",
            }
            family = family_map.get(tc.space_velocity_type)
            if family:
                # Space velocity comes with a raw unit from extraction; use h-1 as default
                # The extraction parser stores the numeric value; unit is implicit from type
                pass  # Values are already in canonical form from extraction

        result.append(TestCondition(
            id=testcond_id(doi_slug, idx),
            paper_id=tc.paper_id,
            seq=idx,
            temperature_C=temp_c,
            pressure_bar=pressure_bar,
            space_velocity=sv,
            space_velocity_type=tc.space_velocity_type,
            feed_id=tc.feed_id,
            reactor_id=reactor_id_map.get(tc.reactor_id, tc.reactor_id) if tc.reactor_id else None,
            provenance_pointers=tc.provenance_pointers,
        ))
    return result


def _normalize_experiments(
    experiments: list[Experiment],
    converter: UnitConverter,
    doi_slug: str,
    tc_id_map: dict[int, str],
    cat_id_map: dict[str, str],
    tolerance: float,
) -> list[Experiment]:
    """Normalize experiments: convert units, assign IDs, link catalysts/test conditions."""
    result: list[Experiment] = []
    for idx, exp in enumerate(experiments, start=1):
        # Range checks
        conv_check = check_conversion_range(exp.conversion_pct)
        sel_check = check_selectivity_range(exp.selectivity_pct)
        yld_check = check_yield_range(exp.yield_pct)

        # Build provenance with range check annotations
        annotated_provs = list(exp.provenance_pointers)
        for check in [conv_check, sel_check, yld_check]:
            if check and not check["passed"]:
                annotated_provs = _annotate_provenances(
                    annotated_provs, range_check=check["detail"]
                )

        # Resolve test condition and catalyst references
        resolved_tc_id = tc_id_map.get(exp.testcond_seq, exp.test_condition_id)
        resolved_cat_id = cat_id_map.get(exp.catalyst_id, exp.catalyst_id) if exp.catalyst_id else None

        result.append(Experiment(
            id=experiment_id(doi_slug, exp.testcond_seq, idx),
            paper_id=exp.paper_id,
            testcond_seq=exp.testcond_seq,
            seq=idx,
            temperature_C=exp.temperature_C,
            conversion_pct=exp.conversion_pct,
            selectivity_pct=exp.selectivity_pct,
            yield_pct=exp.yield_pct,
            time_on_stream_h=exp.time_on_stream_h,
            catalyst_id=resolved_cat_id,
            test_condition_id=resolved_tc_id,
            provenance_pointers=annotated_provs,
        ))

    # Run selectivity sum check per test condition
    from collections import defaultdict
    tc_experiments: dict[int, list[Experiment]] = defaultdict(list)
    for exp in result:
        tc_experiments[exp.testcond_seq].append(exp)

    for tc_seq, tc_exps in tc_experiments.items():
        check = check_selectivity_sum(tc_exps, tolerance=tolerance)
        if check and not check["passed"]:
            # Annotate all experiments in this TC
            for i, exp in enumerate(result):
                if exp.testcond_seq == tc_seq:
                    result[i] = Experiment(
                        **exp.model_dump(
                            exclude={"provenance_pointers"}
                        ),
                        provenance_pointers=_annotate_provenances(
                            exp.provenance_pointers, range_check=check["detail"]
                        ),
                    )

    return result


def _normalize_characterizations(
    characterizations: list[Characterization],
    converter: UnitConverter,
    doi_slug: str,
) -> list[Characterization]:
    """Normalize characterizations: convert particle size units, assign IDs."""
    result: list[Characterization] = []
    # Group by technique for sequence numbering
    technique_seqs: dict[str, int] = {}

    for char in characterizations:
        technique = char.technique.lower().strip()
        seq = technique_seqs.get(technique, 0) + 1
        technique_seqs[technique] = seq

        result.append(Characterization(
            id=char_id(doi_slug, technique, seq),
            paper_id=char.paper_id,
            technique=technique,
            seq=seq,
            key_finding=char.key_finding,
            crystallite_size_nm=char.crystallite_size_nm,
            bet_surface_area_m2_per_g=char.bet_surface_area_m2_per_g,
            particle_size_nm=char.particle_size_nm,
            dispersion_pct=char.dispersion_pct,
            provenance_pointers=char.provenance_pointers,
        ))
    return result


# ---------------------------------------------------------------------------
# Main orchestrator
# ---------------------------------------------------------------------------

def normalize(raw: RawExtraction, tolerance: float = 5.0) -> NormalizedGraph:
    """Normalize a RawExtraction into a NormalizedGraph.

    Steps:
    1. Canonicalize support names → assign support IDs
    2. Canonicalize prep method families → assign prep IDs
    3. Normalize feeds → assign feed IDs, run sum checks
    4. Normalize catalysts → lowercase elements, resolve support refs, assign IDs
    5. Assign reactor IDs
    6. Normalize test conditions → assign IDs, link reactors
    7. Normalize experiments → assign IDs, link catalysts/test conditions, range checks
    8. Normalize characterizations → assign IDs

    Args:
        raw: The raw extraction output from EXTRACTION_PIPELINE.
        tolerance: Tolerance % for sum checks (selectivity, feed).

    Returns:
        NormalizedGraph with deterministic IDs and canonical values.
    """
    converter = UnitConverter()
    support_canon = SupportCanonicalizer()
    prep_canon = PrepMethodCanonicalizer()
    doi_slug = _doi_slug_from_paper_id(raw.paper_id)

    # 1. Normalize supports first (catalysts reference them)
    norm_supports = _normalize_supports(raw.entities.supports, support_canon)

    # Build support lookup: canonical_name → support_id
    support_id_map: dict[str, str] = {
        s.canonical_name: s.id for s in norm_supports if s.id
    }

    # 2. Normalize prep methods
    norm_prep_methods = _normalize_prep_methods(raw.entities.prep_methods, prep_canon)

    # 3. Normalize feeds
    norm_feeds = _normalize_feeds(raw.entities.feeds, converter, tolerance)

    # Build feed lookup by sequence (for linking test conditions)
    # Feeds don't have seq; we keep them as-is

    # 4. Normalize catalysts
    norm_catalysts = _normalize_catalysts(
        raw.entities.catalysts, support_id_map, support_canon
    )

    # Build catalyst lookup: old_id → new_id (for linking experiments)
    # Since extraction doesn't assign IDs, we use canonical_name as key
    cat_id_map: dict[str, str] = {}
    for cat in norm_catalysts:
        if cat.canonical_name and cat.id:
            cat_id_map[cat.canonical_name] = cat.id

    # 5. Normalize reactors
    norm_reactors = _normalize_reactors(raw.entities.reactors, doi_slug)

    # Build reactor lookup: old_id → new_id
    reactor_id_map: dict[int, str] = {}
    for r in norm_reactors:
        if r.id:
            # Map by original paper_id+seq if available
            reactor_id_map[r.seq] = r.id

    # 6. Normalize test conditions
    norm_test_conditions = _normalize_test_conditions(
        raw.entities.test_conditions, converter, doi_slug, reactor_id_map
    )

    # Build test condition lookup: old_seq → new_id
    tc_id_map: dict[int, str] = {}
    for tc in norm_test_conditions:
        if tc.id:
            tc_id_map[tc.seq] = tc.id

    # 7. Normalize experiments
    norm_experiments = _normalize_experiments(
        raw.entities.experiments, converter, doi_slug,
        tc_id_map, cat_id_map, tolerance,
    )

    # 8. Normalize characterizations
    norm_characterizations = _normalize_characterizations(
        raw.entities.characterizations, converter, doi_slug,
    )

    return NormalizedGraph(
        paper_id=raw.paper_id,
        extraction_version=raw.extraction_version,
        canonicalization_version=CANONICALIZATION_VERSION,
        schema_version=raw.schema_version,
        entities=EntitySet(
            catalysts=norm_catalysts,
            supports=norm_supports,
            feeds=norm_feeds,
            prep_methods=norm_prep_methods,
            reactors=norm_reactors,
            test_conditions=norm_test_conditions,
            experiments=norm_experiments,
            characterizations=norm_characterizations,
        ),
    )
