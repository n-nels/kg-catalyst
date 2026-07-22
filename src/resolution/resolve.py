"""Resolution orchestrator — applies dedup decisions to produce ResolvedGraphs.

Public API:
    resolve(graph, merge_map) → ResolvedGraph   (single paper, given pre-built map)
    resolve_batch(graphs, ...) → list[ResolvedGraph]  (full pipeline)
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from schemas.entities.catalyst import Catalyst, MetalEdge
from schemas.entities.characterization import Characterization
from schemas.entities.experiment import Experiment
from schemas.entities.feed import FeedComposition
from schemas.entities.prep_method import PreparationMethod
from schemas.entities.reactor import Reactor
from schemas.entities.support import Support
from schemas.entities.test_condition import TestCondition
from schemas.graphs import EntitySet, NormalizedGraph, ResolvedGraph, ResolutionDecision
from schemas.review import ResolutionLogEntry

from .dedup import ExactDedup, FuzzyDedup, ResolutionCandidate
from .registry import EntityRegistry

logger = logging.getLogger(__name__)

# Paper-scoped entity types — never merged across papers
_PAPER_SCOPED_TYPES = ("experiment", "test_condition", "reactor", "characterization")


# ---------------------------------------------------------------------------
# Single-paper resolve
# ---------------------------------------------------------------------------

def resolve(
    graph: NormalizedGraph,
    merge_map: dict[str, str],
) -> ResolvedGraph:
    """Apply a pre-built merge_map to a single NormalizedGraph.

    Args:
        graph: Normalized graph from NORMALIZATION_LAYER.
        merge_map: Mapping of {old_canonical_id → new_canonical_id} for
                   global-scope entities that were deduped.

    Returns:
        ResolvedGraph with IDs remapped and resolution decisions attached.
    """
    decisions: list[ResolutionDecision] = []

    # Remap global-scope entities
    remapped_supports = _remap_supports(graph.entities.supports, merge_map, decisions)
    remapped_prep = _remap_prep_methods(graph.entities.prep_methods, merge_map, decisions)
    remapped_feeds = _remap_feeds(graph.entities.feeds, merge_map, decisions)
    remapped_catalysts = _remap_catalysts(graph.entities.catalysts, merge_map, decisions)

    # Remap cross-references from paper-scoped entities
    remapped_tcs = _remap_test_conditions(
        graph.entities.test_conditions, merge_map, decisions,
    )
    remapped_experiments = _remap_experiments(
        graph.entities.experiments, merge_map, decisions,
    )

    return ResolvedGraph(
        paper_id=graph.paper_id,
        extraction_version=graph.extraction_version,
        canonicalization_version=graph.canonicalization_version,
        schema_version=graph.schema_version,
        entities=EntitySet(
            catalysts=remapped_catalysts,
            supports=remapped_supports,
            feeds=remapped_feeds,
            prep_methods=remapped_prep,
            reactors=list(graph.entities.reactors),  # paper-scoped, unchanged
            test_conditions=remapped_tcs,
            experiments=remapped_experiments,
            characterizations=list(graph.entities.characterizations),  # paper-scoped
        ),
        resolution_decisions=decisions,
    )


# ---------------------------------------------------------------------------
# Batch resolve (full pipeline)
# ---------------------------------------------------------------------------

def resolve_batch(
    graphs: list[NormalizedGraph],
    fuzzy_auto_threshold: float = 0.92,
    fuzzy_review_threshold: float = 0.0,
) -> tuple[list[ResolvedGraph], EntityRegistry, list[ResolutionLogEntry]]:
    """Full entity resolution pipeline across multiple papers.

    Steps:
    1. Build global entity registry from all NormalizedGraphs
    2. Run exact dedup (ID match)
    3. Run fuzzy dedup (name similarity) if threshold > 0
    4. Build merge_map from dedup candidates
    5. Apply merge_map to each paper

    Returns:
        (resolved_graphs, registry, resolution_log_entries)
    """
    # 1. Build registry
    registry = EntityRegistry()
    for graph in graphs:
        registry.ingest(graph)

    logger.info("Registry built: %r", registry)

    # 2. Exact dedup
    exact_dedup = ExactDedup()
    exact_result = exact_dedup.find_candidates(registry)

    # 3. Fuzzy dedup (optional)
    fuzzy_candidates: list[ResolutionCandidate] = []
    fuzzy_review: list[Any] = []
    if fuzzy_auto_threshold > 0:
        fuzzy_dedup = FuzzyDedup(
            auto_merge_threshold=fuzzy_auto_threshold,
            review_threshold=fuzzy_review_threshold,
        )
        fuzzy_result = fuzzy_dedup.find_candidates(registry)
        fuzzy_candidates = fuzzy_result.candidates
        fuzzy_review = fuzzy_result.review_queue

    # 4. Build merge_map
    all_candidates = exact_result.candidates + fuzzy_candidates
    merge_map = _build_merge_map(all_candidates)

    # 5. Apply to each paper
    resolved_graphs: list[ResolvedGraph] = []
    for graph in graphs:
        resolved = resolve(graph, merge_map)
        resolved_graphs.append(resolved)

    # 6. Build resolution log entries
    log_entries = _build_log_entries(all_candidates)

    logger.info(
        "Resolution complete: %d papers, %d merges, %d review items",
        len(graphs), len(merge_map), len(fuzzy_review),
    )

    return resolved_graphs, registry, log_entries


# ---------------------------------------------------------------------------
# ID remapping per entity type
# ---------------------------------------------------------------------------

def _remap_supports(
    supports: list[Support],
    merge_map: dict[str, str],
    decisions: list[ResolutionDecision],
) -> list[Support]:
    """Remap support IDs and record decisions."""
    result: list[Support] = []
    for sup in supports:
        if sup.id and sup.id in merge_map:
            new_id = merge_map[sup.id]
            decisions.append(
                ResolutionDecision(
                    original_id=sup.id,
                    canonical_id=new_id,
                    method="exact" if _is_exact_merge(sup.id, new_id) else "fuzzy",
                    confidence=1.0 if _is_exact_merge(sup.id, new_id) else 0.92,
                )
            )
            result.append(Support(
                id=new_id,
                canonical_name=sup.canonical_name,
                family=sup.family,
                provenance_pointers=sup.provenance_pointers,
            ))
        else:
            result.append(sup)
    return result


def _remap_prep_methods(
    prep_methods: list[PreparationMethod],
    merge_map: dict[str, str],
    decisions: list[ResolutionDecision],
) -> list[PreparationMethod]:
    """Remap prep method IDs and record decisions."""
    result: list[PreparationMethod] = []
    for pm in prep_methods:
        if pm.id and pm.id in merge_map:
            new_id = merge_map[pm.id]
            decisions.append(
                ResolutionDecision(
                    original_id=pm.id,
                    canonical_id=new_id,
                    method="exact" if _is_exact_merge(pm.id, new_id) else "fuzzy",
                    confidence=1.0 if _is_exact_merge(pm.id, new_id) else 0.92,
                )
            )
            result.append(PreparationMethod(
                id=new_id,
                method_family=pm.method_family,
                calcination_temp_C=pm.calcination_temp_C,
                calcination_atmosphere=pm.calcination_atmosphere,
                precursor=pm.precursor,
                stirring_rate_rpm=pm.stirring_rate_rpm,
                drying_time_h=pm.drying_time_h,
                ramp_rate_C_per_min=pm.ramp_rate_C_per_min,
                ph=pm.ph,
                provenance_pointers=pm.provenance_pointers,
            ))
        else:
            result.append(pm)
    return result


def _remap_feeds(
    feeds: list[FeedComposition],
    merge_map: dict[str, str],
    decisions: list[ResolutionDecision],
) -> list[FeedComposition]:
    """Remap feed IDs and record decisions."""
    result: list[FeedComposition] = []
    for feed in feeds:
        if feed.id and feed.id in merge_map:
            new_id = merge_map[feed.id]
            decisions.append(
                ResolutionDecision(
                    original_id=feed.id,
                    canonical_id=new_id,
                    method="exact" if _is_exact_merge(feed.id, new_id) else "fuzzy",
                    confidence=1.0 if _is_exact_merge(feed.id, new_id) else 0.92,
                )
            )
            result.append(FeedComposition(
                id=new_id,
                components=feed.components,
                provenance_pointers=feed.provenance_pointers,
            ))
        else:
            result.append(feed)
    return result


def _remap_catalysts(
    catalysts: list[Catalyst],
    merge_map: dict[str, str],
    decisions: list[ResolutionDecision],
) -> list[Catalyst]:
    """Remap catalyst IDs and record decisions."""
    result: list[Catalyst] = []
    for cat in catalysts:
        if cat.id and cat.id in merge_map:
            new_id = merge_map[cat.id]
            decisions.append(
                ResolutionDecision(
                    original_id=cat.id,
                    canonical_id=new_id,
                    method="exact" if _is_exact_merge(cat.id, new_id) else "fuzzy",
                    confidence=1.0 if _is_exact_merge(cat.id, new_id) else 0.92,
                )
            )
            result.append(Catalyst(
                id=new_id,
                composition_hash=cat.composition_hash,
                canonical_name=cat.canonical_name,
                support_id=cat.support_id,  # remapped separately if needed
                metals=cat.metals,
                prep_method_ids=cat.prep_method_ids,
                particle_size_nm=cat.particle_size_nm,
                bet_area_m2_per_g=cat.bet_area_m2_per_g,
                dispersion=cat.dispersion,
                provenance_pointers=cat.provenance_pointers,
            ))
        else:
            result.append(cat)
    return result


def _remap_test_conditions(
    test_conditions: list[TestCondition],
    merge_map: dict[str, str],
    decisions: list[ResolutionDecision],
) -> list[TestCondition]:
    """Remap feed_id references in test conditions (cross-reference to global)."""
    result: list[TestCondition] = []
    for tc in test_conditions:
        new_feed_id = merge_map.get(tc.feed_id, tc.feed_id) if tc.feed_id else tc.feed_id
        if new_feed_id != tc.feed_id:
            result.append(TestCondition(
                id=tc.id,
                paper_id=tc.paper_id,
                seq=tc.seq,
                temperature_C=tc.temperature_C,
                pressure_bar=tc.pressure_bar,
                space_velocity=tc.space_velocity,
                space_velocity_type=tc.space_velocity_type,
                feed_id=new_feed_id,
                reactor_id=tc.reactor_id,
                provenance_pointers=tc.provenance_pointers,
            ))
        else:
            result.append(tc)
    return result


def _remap_experiments(
    experiments: list[Experiment],
    merge_map: dict[str, str],
    decisions: list[ResolutionDecision],
) -> list[Experiment]:
    """Remap catalyst_id references in experiments (cross-reference to global)."""
    result: list[Experiment] = []
    for exp in experiments:
        new_cat_id = merge_map.get(exp.catalyst_id, exp.catalyst_id) if exp.catalyst_id else exp.catalyst_id
        if new_cat_id != exp.catalyst_id:
            result.append(Experiment(
                id=exp.id,
                paper_id=exp.paper_id,
                testcond_seq=exp.testcond_seq,
                seq=exp.seq,
                temperature_C=exp.temperature_C,
                conversion_pct=exp.conversion_pct,
                selectivity_pct=exp.selectivity_pct,
                yield_pct=exp.yield_pct,
                time_on_stream_h=exp.time_on_stream_h,
                catalyst_id=new_cat_id,
                test_condition_id=exp.test_condition_id,
                provenance_pointers=exp.provenance_pointers,
            ))
        else:
            result.append(exp)
    return result


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _is_exact_merge(old_id: str, new_id: str) -> bool:
    """Check if two IDs represent an exact merge (same ID prefix + hash)."""
    # For exact merges, the IDs are identical — but merge_map maps old → new
    # where old == new. This shouldn't happen in practice since we only add
    # entries where original_id != canonical_id.
    return old_id == new_id


def _build_merge_map(candidates: list[ResolutionCandidate]) -> dict[str, str]:
    """Build a merge_map from dedup candidates.

    Handles transitivity: if A→B and B→C, then A→C.
    """
    merge_map: dict[str, str] = {}

    # Sort by confidence descending so higher-confidence merges take precedence
    sorted_candidates = sorted(candidates, key=lambda c: -c.confidence)

    for cand in sorted_candidates:
        # Skip if this original_id already has a higher-confidence mapping
        if cand.original_id in merge_map:
            continue
        # Follow transitive chains
        target = cand.canonical_id
        while target in merge_map:
            target = merge_map[target]
        merge_map[cand.original_id] = target

    # Resolve all chains
    for old_id in list(merge_map.keys()):
        target = merge_map[old_id]
        visited = {old_id}
        while target in merge_map and target not in visited:
            visited.add(target)
            target = merge_map[target]
        merge_map[old_id] = target

    return merge_map


def _build_log_entries(candidates: list[ResolutionCandidate]) -> list[ResolutionLogEntry]:
    """Build resolution log entries from dedup candidates."""
    now = datetime.now(timezone.utc).isoformat()
    entries: list[ResolutionLogEntry] = []
    for cand in candidates:
        entries.append(
            ResolutionLogEntry(
                paper_id=cand.paper_id,
                original_id=cand.original_id,
                canonical_id=cand.canonical_id,
                method=cand.method,
                confidence=cand.confidence,
                timestamp=now,
            )
        )
    return entries
