"""Tests for ENTITY_RESOLUTION — src/resolution/ package."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Allow imports from project root
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from schemas.entities.catalyst import Catalyst, MetalEdge
from schemas.entities.characterization import Characterization
from schemas.entities.experiment import Experiment
from schemas.entities.feed import FeedComponent, FeedComposition
from schemas.entities.prep_method import PreparationMethod
from schemas.entities.reactor import Reactor
from schemas.entities.support import Support
from schemas.entities.test_condition import TestCondition
from schemas.graphs import EntitySet, NormalizedGraph
from schemas.provenance import ProvenancePointer

from src.resolution.registry import EntityRegistry
from src.resolution.dedup import ExactDedup, FuzzyDedup, _name_similarity
from src.resolution.resolve import resolve, resolve_batch, _build_merge_map


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_prov(block_id: str = "paper:test:block:1") -> list[ProvenancePointer]:
    return [
        ProvenancePointer(
            block_id=block_id,
            char_start=0,
            char_end=10,
            confidence=0.9,
        )
    ]


def _make_support(name: str, paper_id: str = "paper:doc1", **kwargs) -> Support:
    return Support(
        id=kwargs.get("id", f"support:{name.lower().replace(' ', '-')}"),
        canonical_name=name,
        family=kwargs.get("family", "oxide"),
        provenance_pointers=kwargs.get("provenance_pointers", _make_prov()),
    )


def _make_feed(species: list[tuple[str, float]], paper_id: str = "paper:doc1", **kwargs) -> FeedComposition:
    from schemas.ids import feed_id as _feed_id
    components = [FeedComponent(species=s, mol_pct=m) for s, m in species]
    fid = kwargs.get("id", _feed_id([{"component": c.species, "mol_pct": c.mol_pct} for c in components]))
    return FeedComposition(
        id=fid,
        components=components,
        provenance_pointers=kwargs.get("provenance_pointers", _make_prov()),
    )


def _make_prep(
    family: str,
    paper_id: str = "paper:doc1",
    calc_temp: int = 500,
    calc_atm: str = "air",
    precursor: str = "H2PtCl6",
    **kwargs,
) -> PreparationMethod:
    from schemas.ids import prep_id as _prep_id
    pid = kwargs.get("id", _prep_id(family, calc_temp, calc_atm, precursor))
    return PreparationMethod(
        id=pid,
        method_family=family,
        calcination_temp_C=calc_temp,
        calcination_atmosphere=calc_atm,
        precursor=precursor,
        provenance_pointers=kwargs.get("provenance_pointers", _make_prov()),
    )


def _make_catalyst(
    metals: list[dict],
    support_id: str = "support:gamma-al2o3",
    paper_id: str = "paper:doc1",
    **kwargs,
) -> Catalyst:
    from schemas.ids import catalyst_id as _cat_id
    cat_id = kwargs.get("id", _cat_id(metals, support_id))
    return Catalyst(
        id=cat_id,
        composition_hash=cat_id.split(":", 1)[1] if ":" in cat_id else None,
        canonical_name=kwargs.get("canonical_name", "test catalyst"),
        support_id=support_id,
        metals=[MetalEdge(**m) for m in metals],
        provenance_pointers=kwargs.get("provenance_pointers", _make_prov()),
    )


def _make_graph(paper_id: str, **kwargs) -> NormalizedGraph:
    """Build a NormalizedGraph with optional overrides for each entity list."""
    return NormalizedGraph(
        paper_id=paper_id,
        entities=EntitySet(
            supports=kwargs.get("supports", []),
            prep_methods=kwargs.get("prep_methods", []),
            feeds=kwargs.get("feeds", []),
            catalysts=kwargs.get("catalysts", []),
            reactors=kwargs.get("reactors", []),
            test_conditions=kwargs.get("test_conditions", []),
            experiments=kwargs.get("experiments", []),
            characterizations=kwargs.get("characterizations", []),
        ),
    )


# ---------------------------------------------------------------------------
# Registry tests
# ---------------------------------------------------------------------------

class TestEntityRegistry:
    def test_empty_registry(self):
        reg = EntityRegistry()
        assert reg.registered_papers() == set()
        assert reg.get_canonical_ids("support") == []

    def test_ingest_single_paper(self):
        sup = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        graph = _make_graph("paper:doc1", supports=[sup])
        reg = EntityRegistry()
        reg.ingest(graph)

        assert "paper:doc1" in reg.registered_papers()
        ids = reg.get_canonical_ids("support")
        assert len(ids) == 1
        assert sup.id in ids

    def test_ingest_multiple_papers(self):
        sup1 = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        sup2 = _make_support("TiO2", paper_id="paper:doc2")
        g1 = _make_graph("paper:doc1", supports=[sup1])
        g2 = _make_graph("paper:doc2", supports=[sup2])

        reg = EntityRegistry()
        reg.ingest(g1)
        reg.ingest(g2)

        assert len(reg.registered_papers()) == 2
        assert len(reg.get_canonical_ids("support")) == 2

    def test_ingest_duplicate_across_papers(self):
        """Two papers with the same support → same canonical_id."""
        sup1 = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        sup2 = _make_support("gamma-Al2O3", paper_id="paper:doc2")
        # Both have the same ID
        sup2.id = sup1.id

        g1 = _make_graph("paper:doc1", supports=[sup1])
        g2 = _make_graph("paper:doc2", supports=[sup2])

        reg = EntityRegistry()
        reg.ingest(g1)
        reg.ingest(g2)

        entries = reg.get_entries("support", sup1.id)
        assert len(entries) == 2
        assert entries[0].paper_id == "paper:doc1"
        assert entries[1].paper_id == "paper:doc2"

    def test_get_name_to_ids(self):
        sup1 = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        sup2 = _make_support("gamma-Al2O3", paper_id="paper:doc2")
        sup2.id = sup1.id
        g1 = _make_graph("paper:doc1", supports=[sup1])
        g2 = _make_graph("paper:doc2", supports=[sup2])

        reg = EntityRegistry()
        reg.ingest(g1)
        reg.ingest(g2)

        name_map = reg.get_name_to_ids("support")
        assert "gamma-Al2O3" in name_map
        assert sup1.id in name_map["gamma-Al2O3"]

    def test_merge_entries(self):
        sup1 = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        sup2 = _make_support("gamma-Al2O3", paper_id="paper:doc2")
        sup2.id = sup1.id
        g1 = _make_graph("paper:doc1", supports=[sup1])
        g2 = _make_graph("paper:doc2", supports=[sup2])

        reg = EntityRegistry()
        reg.ingest(g1)
        reg.ingest(g2)

        # Merge sup1.id → sup1.id (no-op, same ID)
        moved = reg.merge_entries("support", sup1.id, sup1.id)
        assert len(moved) == 2

    def test_remove_entries(self):
        sup = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        graph = _make_graph("paper:doc1", supports=[sup])
        reg = EntityRegistry()
        reg.ingest(graph)

        removed = reg.remove_entries("support", sup.id)
        assert len(removed) == 1
        assert reg.get_canonical_ids("support") == []

    def test_get_all_entries(self):
        sup1 = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        sup2 = _make_support("TiO2", paper_id="paper:doc2")
        g1 = _make_graph("paper:doc1", supports=[sup1])
        g2 = _make_graph("paper:doc2", supports=[sup2])

        reg = EntityRegistry()
        reg.ingest(g1)
        reg.ingest(g2)

        all_entries = reg.get_all_entries("support")
        assert len(all_entries) == 2

    def test_repr(self):
        reg = EntityRegistry()
        r = repr(reg)
        assert "EntityRegistry" in r
        assert "papers=0" in r


# ---------------------------------------------------------------------------
# Name similarity tests
# ---------------------------------------------------------------------------

class TestNameSimilarity:
    def test_identical(self):
        assert _name_similarity("gamma-Al2O3", "gamma-Al2O3") == 1.0

    def test_case_insensitive(self):
        assert _name_similarity("GAMMA-AL2O3", "gamma-al2o3") == 1.0

    def test_similar(self):
        sim = _name_similarity("gamma-Al2O3", "gamma-Al2O3 extra")
        assert 0.7 < sim < 1.0

    def test_different(self):
        sim = _name_similarity("gamma-Al2O3", "titanium dioxide")
        assert sim < 0.5

    def test_empty(self):
        assert _name_similarity("", "") == 1.0

    def test_one_empty(self):
        assert _name_similarity("something", "") < 0.5


# ---------------------------------------------------------------------------
# Exact dedup tests
# ---------------------------------------------------------------------------

class TestExactDedup:
    def test_no_duplicates(self):
        sup1 = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        sup2 = _make_support("TiO2", paper_id="paper:doc2")
        g1 = _make_graph("paper:doc1", supports=[sup1])
        g2 = _make_graph("paper:doc2", supports=[sup2])

        reg = EntityRegistry()
        reg.ingest(g1)
        reg.ingest(g2)

        dedup = ExactDedup()
        result = dedup.find_candidates(reg)
        assert len(result.candidates) == 0

    def test_same_id_across_papers(self):
        """Two papers with the same canonical ID → no remap needed (self-loop)."""
        sup1 = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        sup2 = _make_support("gamma-Al2O3", paper_id="paper:doc2")
        sup2.id = sup1.id  # Same canonical ID

        g1 = _make_graph("paper:doc1", supports=[sup1])
        g2 = _make_graph("paper:doc2", supports=[sup2])

        reg = EntityRegistry()
        reg.ingest(g1)
        reg.ingest(g2)

        dedup = ExactDedup()
        result = dedup.find_candidates(reg)
        # Same IDs → self-loop → skipped (no remap needed)
        assert len(result.candidates) == 0

    def test_multiple_papers_same_id(self):
        """Three papers sharing the same support ID → no candidates (self-loops)."""
        sup1 = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        sup2 = _make_support("gamma-Al2O3", paper_id="paper:doc2")
        sup3 = _make_support("gamma-Al2O3", paper_id="paper:doc3")
        sup2.id = sup1.id
        sup3.id = sup1.id

        g1 = _make_graph("paper:doc1", supports=[sup1])
        g2 = _make_graph("paper:doc2", supports=[sup2])
        g3 = _make_graph("paper:doc3", supports=[sup3])

        reg = EntityRegistry()
        reg.ingest(g1)
        reg.ingest(g2)
        reg.ingest(g3)

        dedup = ExactDedup()
        result = dedup.find_candidates(reg)
        # All same IDs → self-loops → no candidates
        assert len(result.candidates) == 0

    def test_different_entity_types(self):
        """Exact dedup for feeds with same IDs → no candidates (self-loop)."""
        feed1 = _make_feed([("NO", 10.0), ("N2", 90.0)], paper_id="paper:doc1")
        feed2 = _make_feed([("NO", 10.0), ("N2", 90.0)], paper_id="paper:doc2")
        feed2.id = feed1.id

        g1 = _make_graph("paper:doc1", feeds=[feed1])
        g2 = _make_graph("paper:doc2", feeds=[feed2])

        reg = EntityRegistry()
        reg.ingest(g1)
        reg.ingest(g2)

        dedup = ExactDedup()
        result = dedup.find_candidates(reg)
        # Same IDs → self-loop → no candidates
        assert len(result.candidates) == 0

    def test_single_paper_no_candidates(self):
        sup = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        graph = _make_graph("paper:doc1", supports=[sup])

        reg = EntityRegistry()
        reg.ingest(graph)

        dedup = ExactDedup()
        result = dedup.find_candidates(reg)
        assert len(result.candidates) == 0


# ---------------------------------------------------------------------------
# Fuzzy dedup tests
# ---------------------------------------------------------------------------

class TestFuzzyDedup:
    def test_similar_names_auto_merge(self):
        """Supports with very similar names should auto-merge."""
        sup1 = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        sup2 = _make_support(
            "gamma Al2O3",  # space vs hyphen
            paper_id="paper:doc2",
            id="support:gamma-al2o3-space",  # different ID so fuzzy dedup can find the pair
        )

        g1 = _make_graph("paper:doc1", supports=[sup1])
        g2 = _make_graph("paper:doc2", supports=[sup2])

        reg = EntityRegistry()
        reg.ingest(g1)
        reg.ingest(g2)

        dedup = FuzzyDedup(auto_merge_threshold=0.85, review_threshold=0.5)
        result = dedup.find_candidates(reg)

        # γ-Al2O3 vs gamma-Al2O3 should be very similar
        assert len(result.candidates) >= 1
        assert result.candidates[0].confidence >= 0.85

    def test_dissimilar_names_no_merge(self):
        """Supports with very different names should not merge."""
        sup1 = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        sup2 = _make_support("titanium dioxide", paper_id="paper:doc2")

        g1 = _make_graph("paper:doc1", supports=[sup1])
        g2 = _make_graph("paper:doc2", supports=[sup2])

        reg = EntityRegistry()
        reg.ingest(g1)
        reg.ingest(g2)

        dedup = FuzzyDedup(auto_merge_threshold=0.92, review_threshold=0.7)
        result = dedup.find_candidates(reg)
        assert len(result.candidates) == 0
        assert len(result.review_queue) == 0

    def test_medium_similarity_goes_to_review(self):
        """Supports with moderate similarity should go to review queue."""
        sup1 = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        sup2 = _make_support("gamma Al2O3 support", paper_id="paper:doc2")

        g1 = _make_graph("paper:doc1", supports=[sup1])
        g2 = _make_graph("paper:doc2", supports=[sup2])

        reg = EntityRegistry()
        reg.ingest(g1)
        reg.ingest(g2)

        dedup = FuzzyDedup(auto_merge_threshold=0.95, review_threshold=0.5)
        result = dedup.find_candidates(reg)
        # "gamma-Al2O3" vs "gamma Al2O3 support" — moderate similarity
        total = len(result.candidates) + len(result.review_queue)
        assert total >= 1

    def test_same_name_different_id(self):
        """Same display name but different IDs should be handled by exact dedup."""
        sup1 = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        sup2 = _make_support("gamma-Al2O3", paper_id="paper:doc2")
        # Different IDs despite same name
        sup2.id = "support:gamma-al2o3-v2"

        g1 = _make_graph("paper:doc1", supports=[sup1])
        g2 = _make_graph("paper:doc2", supports=[sup2])

        reg = EntityRegistry()
        reg.ingest(g1)
        reg.ingest(g2)

        dedup = FuzzyDedup(auto_merge_threshold=0.92, review_threshold=0.7)
        result = dedup.find_candidates(reg)
        # Should find a fuzzy match since names are identical
        assert len(result.candidates) >= 1
        assert result.candidates[0].confidence == 1.0

    def test_threshold_boundaries(self):
        """Verify threshold boundary behavior."""
        with pytest.raises(ValueError):
            FuzzyDedup(auto_merge_threshold=0.5, review_threshold=0.8)

    def test_empty_registry(self):
        reg = EntityRegistry()
        dedup = FuzzyDedup()
        result = dedup.find_candidates(reg)
        assert len(result.candidates) == 0
        assert len(result.review_queue) == 0

    def test_single_entity_no_pairs(self):
        sup = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        graph = _make_graph("paper:doc1", supports=[sup])

        reg = EntityRegistry()
        reg.ingest(graph)

        dedup = FuzzyDedup()
        result = dedup.find_candidates(reg)
        assert len(result.candidates) == 0


# ---------------------------------------------------------------------------
# resolve() tests
# ---------------------------------------------------------------------------

class TestResolve:
    def test_no_merge_map(self):
        """Empty merge_map → ResolvedGraph unchanged."""
        sup = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        graph = _make_graph("paper:doc1", supports=[sup])

        resolved = resolve(graph, merge_map={})
        assert resolved.paper_id == "paper:doc1"
        assert len(resolved.entities.supports) == 1
        assert resolved.entities.supports[0].id == sup.id
        assert len(resolved.resolution_decisions) == 0

    def test_support_id_remap(self):
        sup = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        graph = _make_graph("paper:doc1", supports=[sup])

        merge_map = {sup.id: "support:canonical-gamma-al2o3"}
        resolved = resolve(graph, merge_map)

        assert resolved.entities.supports[0].id == "support:canonical-gamma-al2o3"
        assert len(resolved.resolution_decisions) == 1
        d = resolved.resolution_decisions[0]
        assert d.original_id == sup.id
        assert d.canonical_id == "support:canonical-gamma-al2o3"

    def test_prep_method_id_remap(self):
        pm = _make_prep("incipient-wetness", paper_id="paper:doc1")
        graph = _make_graph("paper:doc1", prep_methods=[pm])

        merge_map = {pm.id: "prep:canonical-incipient:abc12345"}
        resolved = resolve(graph, merge_map)

        assert resolved.entities.prep_methods[0].id == "prep:canonical-incipient:abc12345"
        assert len(resolved.resolution_decisions) == 1

    def test_feed_id_remap(self):
        feed = _make_feed([("NO", 10.0), ("N2", 90.0)], paper_id="paper:doc1")
        graph = _make_graph("paper:doc1", feeds=[feed])

        merge_map = {feed.id: "feed:canonical123456"}
        resolved = resolve(graph, merge_map)

        assert resolved.entities.feeds[0].id == "feed:canonical123456"

    def test_catalyst_id_remap(self):
        metals = [{"element": "pt", "role": "active", "loading_wt_pct": 5.0}]
        cat = _make_catalyst(metals, paper_id="paper:doc1")
        graph = _make_graph("paper:doc1", catalysts=[cat])

        merge_map = {cat.id: "catalyst:canonical123456"}
        resolved = resolve(graph, merge_map)

        assert resolved.entities.catalysts[0].id == "catalyst:canonical123456"

    def test_cross_reference_remap_feed(self):
        """Test condition feed_id should be remapped."""
        feed = _make_feed([("NO", 10.0), ("N2", 90.0)], paper_id="paper:doc1")
        tc = TestCondition(
            id="testcond:doc1:1",
            paper_id="paper:doc1",
            seq=1,
            temperature_C=200,
            feed_id=feed.id,
            provenance_pointers=_make_prov(),
        )
        graph = _make_graph("paper:doc1", feeds=[feed], test_conditions=[tc])

        merge_map = {feed.id: "feed:canonical123456"}
        resolved = resolve(graph, merge_map)

        assert resolved.entities.test_conditions[0].feed_id == "feed:canonical123456"

    def test_cross_reference_remap_catalyst(self):
        """Experiment catalyst_id should be remapped."""
        metals = [{"element": "pt", "role": "active", "loading_wt_pct": 5.0}]
        cat = _make_catalyst(metals, paper_id="paper:doc1")
        exp = Experiment(
            id="exp:doc1:1:1",
            paper_id="paper:doc1",
            testcond_seq=1,
            seq=1,
            catalyst_id=cat.id,
            provenance_pointers=_make_prov(),
        )
        graph = _make_graph("paper:doc1", catalysts=[cat], experiments=[exp])

        merge_map = {cat.id: "catalyst:canonical123456"}
        resolved = resolve(graph, merge_map)

        assert resolved.entities.experiments[0].catalyst_id == "catalyst:canonical123456"

    def test_paper_scoped_entities_unchanged(self):
        """Reactors, test conditions, characterizations should not be merged."""
        reactor = Reactor(
            id="reactor:doc1:1",
            paper_id="paper:doc1",
            seq=1,
            type="fixed-bed",
            provenance_pointers=_make_prov(),
        )
        char = Characterization(
            id="char:doc1:xrd:1",
            paper_id="paper:doc1",
            technique="xrd",
            seq=1,
            key_finding="crystallite size 3nm",
            provenance_pointers=_make_prov(),
        )
        graph = _make_graph(
            "paper:doc1",
            reactors=[reactor],
            characterizations=[char],
        )

        resolved = resolve(graph, merge_map={"reactor:doc1:1": "reactor:doc2:1"})
        # Reactors are paper-scoped — not remapped by merge_map
        assert resolved.entities.reactors[0].id == "reactor:doc1:1"
        assert resolved.entities.characterizations[0].id == "char:doc1:xrd:1"

    def test_multiple_remaps(self):
        """Multiple entity types remapped in one call."""
        sup = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        feed = _make_feed([("NO", 10.0), ("N2", 90.0)], paper_id="paper:doc1")
        pm = _make_prep("incipient-wetness", paper_id="paper:doc1")

        graph = _make_graph(
            "paper:doc1",
            supports=[sup],
            feeds=[feed],
            prep_methods=[pm],
        )

        merge_map = {
            sup.id: "support:canonical",
            feed.id: "feed:canonical",
            pm.id: "prep:canonical",
        }
        resolved = resolve(graph, merge_map)

        assert resolved.entities.supports[0].id == "support:canonical"
        assert resolved.entities.feeds[0].id == "feed:canonical"
        assert resolved.entities.prep_methods[0].id == "prep:canonical"
        assert len(resolved.resolution_decisions) == 3

    def test_version_stamps_preserved(self):
        sup = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        graph = _make_graph("paper:doc1", supports=[sup])

        resolved = resolve(graph, merge_map={})
        assert resolved.extraction_version == "0.1.0"
        assert resolved.canonicalization_version == "0.1.0"
        assert resolved.schema_version == "0.1.0"


# ---------------------------------------------------------------------------
# _build_merge_map tests
# ---------------------------------------------------------------------------

class TestBuildMergeMap:
    def test_empty(self):
        assert _build_merge_map([]) == {}

    def test_single_candidate(self):
        from src.resolution.dedup import ResolutionCandidate
        cand = ResolutionCandidate(
            entity_type="support",
            original_id="support:a",
            canonical_id="support:b",
            method="exact",
            confidence=1.0,
            paper_id="paper:doc1",
        )
        mmap = _build_merge_map([cand])
        assert mmap["support:a"] == "support:b"

    def test_transitivity(self):
        """A→B and B→C should resolve to A→C."""
        from src.resolution.dedup import ResolutionCandidate
        c1 = ResolutionCandidate(
            entity_type="support",
            original_id="support:a",
            canonical_id="support:b",
            method="fuzzy",
            confidence=0.95,
            paper_id="paper:doc1",
        )
        c2 = ResolutionCandidate(
            entity_type="support",
            original_id="support:b",
            canonical_id="support:c",
            method="fuzzy",
            confidence=0.98,
            paper_id="paper:doc2",
        )
        mmap = _build_merge_map([c1, c2])
        assert mmap["support:a"] == "support:c"
        assert mmap["support:b"] == "support:c"

    def test_higher_confidence_wins(self):
        """When two candidates conflict, higher confidence determines canonical."""
        from src.resolution.dedup import ResolutionCandidate
        c1 = ResolutionCandidate(
            entity_type="support",
            original_id="support:a",
            canonical_id="support:b",
            method="fuzzy",
            confidence=0.85,
            paper_id="paper:doc1",
        )
        c2 = ResolutionCandidate(
            entity_type="support",
            original_id="support:a",
            canonical_id="support:c",
            method="fuzzy",
            confidence=0.95,
            paper_id="paper:doc2",
        )
        mmap = _build_merge_map([c1, c2])
        # Higher confidence (c2) should win
        assert mmap["support:a"] == "support:c"


# ---------------------------------------------------------------------------
# resolve_batch() tests
# ---------------------------------------------------------------------------

class TestResolveBatch:
    def test_single_paper_no_duplicates(self):
        sup = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        graph = _make_graph("paper:doc1", supports=[sup])

        resolved, registry, log_entries = resolve_batch([graph])
        assert len(resolved) == 1
        assert resolved[0].paper_id == "paper:doc1"
        assert len(resolved[0].resolution_decisions) == 0
        assert len(log_entries) == 0

    def test_two_papers_same_support(self):
        """Two papers with the same support → same canonical ID, no remap needed."""
        sup1 = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        sup2 = _make_support("gamma-Al2O3", paper_id="paper:doc2")
        sup2.id = sup1.id  # Same canonical ID

        g1 = _make_graph("paper:doc1", supports=[sup1])
        g2 = _make_graph("paper:doc2", supports=[sup2])

        resolved, registry, log_entries = resolve_batch([g1, g2])

        # Both papers should be resolved
        assert len(resolved) == 2
        # Same canonical IDs → no remap needed → no decisions
        total_decisions = sum(len(r.resolution_decisions) for r in resolved)
        assert total_decisions == 0
        assert len(log_entries) == 0

    def test_fuzzy_merge(self):
        """Two papers with similar support names and different IDs → fuzzy merge."""
        sup1 = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        sup2 = _make_support(
            "gamma Al2O3",  # space vs hyphen
            paper_id="paper:doc2",
            id="support:gamma-al2o3-space",  # different ID
        )

        g1 = _make_graph("paper:doc1", supports=[sup1])
        g2 = _make_graph("paper:doc2", supports=[sup2])

        resolved, registry, log_entries = resolve_batch(
            [g1, g2],
            fuzzy_auto_threshold=0.85,
            fuzzy_review_threshold=0.5,
        )

        assert len(resolved) == 2
        # At least one paper should have resolution decisions
        total_decisions = sum(len(r.resolution_decisions) for r in resolved)
        assert total_decisions >= 1

    def test_cross_reference_remapped(self):
        """Feed ID in test condition stays the same when IDs match across papers."""
        feed1 = _make_feed([("NO", 10.0), ("N2", 90.0)], paper_id="paper:doc1")
        feed2 = _make_feed([("NO", 10.0), ("N2", 90.0)], paper_id="paper:doc2")
        feed2.id = feed1.id  # Same feed across papers

        tc = TestCondition(
            id="testcond:doc2:1",
            paper_id="paper:doc2",
            seq=1,
            temperature_C=200,
            feed_id=feed2.id,
            provenance_pointers=_make_prov(),
        )

        g1 = _make_graph("paper:doc1", feeds=[feed1])
        g2 = _make_graph("paper:doc2", feeds=[feed2], test_conditions=[tc])

        resolved, _, _ = resolve_batch([g1, g2])

        # Same IDs → no remap → feed_id unchanged
        assert resolved[1].entities.test_conditions[0].feed_id == feed1.id

    def test_fuzzy_dedup_remaps_cross_references(self):
        """Fuzzy dedup with different IDs should remap feed_id in test conditions."""
        feed1 = _make_feed(
            [("NO", 10.0), ("N2", 90.0)],
            paper_id="paper:doc1",
            id="feed:abc123",
        )
        feed2 = _make_feed(
            [("NO", 10.0), ("N2", 90.0)],
            paper_id="paper:doc2",
            id="feed:def456",  # different ID, same content
        )

        tc = TestCondition(
            id="testcond:doc2:1",
            paper_id="paper:doc2",
            seq=1,
            temperature_C=200,
            feed_id="feed:def456",
            provenance_pointers=_make_prov(),
        )

        g1 = _make_graph("paper:doc1", feeds=[feed1])
        g2 = _make_graph("paper:doc2", feeds=[feed2], test_conditions=[tc])

        resolved, _, _ = resolve_batch(
            [g1, g2],
            fuzzy_auto_threshold=0.85,
            fuzzy_review_threshold=0.5,
        )

        # Feed display names are identical → 1.0 similarity → auto-merge
        # Paper 2's test condition feed_id should be remapped
        remapped_feed_id = resolved[1].entities.test_conditions[0].feed_id
        assert remapped_feed_id is not None
        # Either feed1 or feed2's ID should be the canonical one
        assert remapped_feed_id in ("feed:abc123", "feed:def456")

    def test_empty_graphs(self):
        g1 = _make_graph("paper:doc1")
        g2 = _make_graph("paper:doc2")

        resolved, registry, log_entries = resolve_batch([g1, g2])
        assert len(resolved) == 2
        assert len(log_entries) == 0

    def test_deterministic_output(self):
        """Same inputs → same outputs."""
        sup1 = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        sup2 = _make_support("gamma-Al2O3", paper_id="paper:doc2")
        sup2.id = sup1.id

        g1 = _make_graph("paper:doc1", supports=[sup1])
        g2 = _make_graph("paper:doc2", supports=[sup2])

        r1, _, log1 = resolve_batch([g1, g2])
        r2, _, log2 = resolve_batch([g1, g2])

        assert r1[0].model_dump() == r2[0].model_dump()
        assert r1[1].model_dump() == r2[1].model_dump()

    def test_fuzzy_disabled(self):
        """With fuzzy_review_threshold=0.0, fuzzy dedup is disabled."""
        sup1 = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        sup2 = _make_support("γ-Al2O3", paper_id="paper:doc2")

        g1 = _make_graph("paper:doc1", supports=[sup1])
        g2 = _make_graph("paper:doc2", supports=[sup2])

        resolved, _, log_entries = resolve_batch(
            [g1, g2],
            fuzzy_auto_threshold=0.0,
            fuzzy_review_threshold=0.0,
        )

        # No dedup should fire (different IDs, no fuzzy matching)
        total_decisions = sum(len(r.resolution_decisions) for r in resolved)
        assert total_decisions == 0

    def test_mixed_entity_types(self):
        """Dedup across multiple entity types — same IDs mean no remap needed."""
        sup1 = _make_support("gamma-Al2O3", paper_id="paper:doc1")
        sup2 = _make_support("gamma-Al2O3", paper_id="paper:doc2")
        sup2.id = sup1.id

        feed1 = _make_feed([("NO", 10.0), ("N2", 90.0)], paper_id="paper:doc1")
        feed2 = _make_feed([("NO", 10.0), ("N2", 90.0)], paper_id="paper:doc2")
        feed2.id = feed1.id

        g1 = _make_graph("paper:doc1", supports=[sup1], feeds=[feed1])
        g2 = _make_graph("paper:doc2", supports=[sup2], feeds=[feed2])

        resolved, _, log_entries = resolve_batch([g1, g2])

        # Same canonical IDs → no remap needed → no decisions
        total_decisions = sum(len(r.resolution_decisions) for r in resolved)
        assert total_decisions == 0
