"""Tests for ID generation — determinism, format compliance, and hash correctness.

Covers schemas/ids.py per docs/id_spec.md v0.1.0.
"""

import pytest

from schemas.ids import (
    _doi_slug,
    _hash12,
    _hash8,
    _round_loading,
    _round_pressure,
    _round_temp,
    _text_slug,
    author_id,
    catalyst_id,
    char_id,
    element_id,
    experiment_id,
    feed_id,
    paper_id,
    prep_id,
    prov_id,
    reactor_id,
    support_id,
    testcond_id as _testcond_id,
)


# ---------------------------------------------------------------------------
# Slug helpers
# ---------------------------------------------------------------------------

class TestDoiSlug:
    def test_basic(self):
        assert _doi_slug("10.1039/C2EE22190J") == "10.1039_c2ee22190j"

    def test_lowercase(self):
        result = _doi_slug("10.1038/S41560-020-0574-2")
        assert result == result.lower()

    def test_replaces_slash_only(self):
        result = _doi_slug("10.1234/test.paper")
        assert "/" not in result
        assert "." in result  # dots preserved in DOI slugs


class TestTextSlug:
    def test_basic(self):
        slug = _text_slug("gamma-Al2O3")
        assert slug == "gamma-al2o3"

    def test_collapses_hyphens(self):
        slug = _text_slug("hello---world")
        assert "--" not in slug

    def test_strips_leading_trailing_hyphens(self):
        slug = _text_slug("-hello-")
        assert not slug.startswith("-")
        assert not slug.endswith("-")

    def test_max_length(self):
        slug = _text_slug("a" * 100)
        assert len(slug) <= 64

    def test_accent_folding(self):
        slug = _text_slug("γ-Al₂O₃")
        # Accents should be stripped, non-alnum → hyphen
        assert "γ" not in slug
        assert "₂" not in slug


# ---------------------------------------------------------------------------
# Hash helpers
# ---------------------------------------------------------------------------

class TestHash12:
    def test_length(self):
        assert len(_hash12("test")) == 12

    def test_determinism(self):
        h1 = _hash12("hello world")
        h2 = _hash12("hello world")
        assert h1 == h2

    def test_different_inputs(self):
        assert _hash12("abc") != _hash12("def")

    def test_hex_only(self):
        h = _hash12("test")
        assert all(c in "0123456789abcdef" for c in h)


class TestHash8:
    def test_length(self):
        assert len(_hash8("test")) == 8


# ---------------------------------------------------------------------------
# Numeric rounding
# ---------------------------------------------------------------------------

class TestRounding:
    def test_round_loading(self):
        assert _round_loading(5.001) == 5.0
        assert _round_loading(0.123) == 0.12
        assert _round_loading(10.0) == 10.0

    def test_round_temp(self):
        assert _round_temp(350.4) == 350
        assert _round_temp(350.6) == 351
        assert _round_temp(350.5) == 350  # banker's rounding

    def test_round_pressure(self):
        assert _round_pressure(1.0) == 1.0
        assert _round_pressure(1.01325) == 1.0
        assert _round_pressure(0.1) == 0.1
        assert _round_pressure(10.0) == 10.0


# ---------------------------------------------------------------------------
# Node ID functions
# ---------------------------------------------------------------------------

class TestPaperId:
    def test_format(self):
        assert paper_id("10.1039/C2EE22190J") == "paper:10.1039_c2ee22190j"

    def test_determinism(self):
        id1 = paper_id("10.1039/C2EE22190J")
        id2 = paper_id("10.1039/C2EE22190J")
        assert id1 == id2


class TestAuthorId:
    def test_format(self):
        assert author_id(1741101) == "author:1741101"

    def test_string_input(self):
        assert author_id("1741101") == "author:1741101"


class TestElementId:
    def test_lowercase(self):
        assert element_id("Pt") == "element:pt"
        assert element_id("pt") == "element:pt"


class TestSupportId:
    def test_format(self):
        result = support_id("gamma-Al2O3")
        assert result.startswith("support:")
        assert "gamma-al2o3" in result


class TestFeedId:
    def test_determinism(self):
        components = [
            {"component": "NO", "mol_pct": 500.0},
            {"component": "NH3", "mol_pct": 500.0},
        ]
        id1 = feed_id(components)
        id2 = feed_id(components)
        assert id1 == id2

    def test_order_independent(self):
        c1 = [{"component": "NO", "mol_pct": 500.0}, {"component": "NH3", "mol_pct": 500.0}]
        c2 = [{"component": "NH3", "mol_pct": 500.0}, {"component": "NO", "mol_pct": 500.0}]
        assert feed_id(c1) == feed_id(c2)

    def test_format(self):
        components = [{"component": "NO", "mol_pct": 100.0}]
        result = feed_id(components)
        assert result.startswith("feed:")
        assert len(result) == len("feed:") + 12


class TestPrepId:
    def test_format(self):
        result = prep_id("incipient-wetness", 500, "air", "h2ptcl6")
        assert result.startswith("prep:")
        parts = result.split(":")
        assert len(parts) == 3  # prep:method:hash

    def test_determinism(self):
        id1 = prep_id("sol-gel", 400, "n2", "pt-acac-2")
        id2 = prep_id("sol-gel", 400, "n2", "pt-acac-2")
        assert id1 == id2

    def test_different_params_different_id(self):
        id1 = prep_id("sol-gel", 400, "n2", "pt-acac-2")
        id2 = prep_id("sol-gel", 500, "n2", "pt-acac-2")
        assert id1 != id2


class TestCatalystId:
    def test_determinism(self):
        metals = [{"element": "pt", "role": "active", "loading_wt_pct": 5.0}]
        sid = "support:gamma-al2o3"
        id1 = catalyst_id(metals, sid)
        id2 = catalyst_id(metals, sid)
        assert id1 == id2

    def test_role_sorted(self):
        metals1 = [
            {"element": "pt", "role": "active", "loading_wt_pct": 5.0},
            {"element": "ce", "role": "promoter", "loading_wt_pct": 2.0},
        ]
        metals2 = [
            {"element": "ce", "role": "promoter", "loading_wt_pct": 2.0},
            {"element": "pt", "role": "active", "loading_wt_pct": 5.0},
        ]
        sid = "support:gamma-al2o3"
        assert catalyst_id(metals1, sid) == catalyst_id(metals2, sid)

    def test_loading_rounded(self):
        metals1 = [{"element": "pt", "role": "active", "loading_wt_pct": 5.001}]
        metals2 = [{"element": "pt", "role": "active", "loading_wt_pct": 5.0}]
        sid = "support:gamma-al2o3"
        assert catalyst_id(metals1, sid) == catalyst_id(metals2, sid)

    def test_format(self):
        metals = [{"element": "pt", "role": "active", "loading_wt_pct": 5.0}]
        result = catalyst_id(metals, "support:gamma-al2o3")
        assert result.startswith("catalyst:")
        assert len(result) == len("catalyst:") + 12


class TestPaperScopedIds:
    def test_reactor_id_format(self):
        result = reactor_id("10.1039_c2ee22190j", 1)
        assert result == "reactor:10.1039_c2ee22190j:1"

    def test_testcond_id_format(self):
        result = _testcond_id("10.1039_c2ee22190j", 3)
        assert result == "testcond:10.1039_c2ee22190j:3"

    def test_experiment_id_format(self):
        result = experiment_id("10.1039_c2ee22190j", 3, 12)
        assert result == "exp:10.1039_c2ee22190j:3:12"

    def test_char_id_format(self):
        result = char_id("10.1039_c2ee22190j", "XRD", 1)
        assert result == "char:10.1039_c2ee22190j:xrd:1"

    def test_prov_id_format(self):
        parent = "exp:10.1039_c2ee22190j:3:12"
        result = prov_id(parent)
        assert result == f"prov:{parent}"


# ---------------------------------------------------------------------------
# Cross-cutting determinism
# ---------------------------------------------------------------------------

class TestCrossRunDeterminism:
    """Verify that ID functions produce identical output across calls
    (simulating cross-run / cross-machine consistency)."""

    def test_all_ids_deterministic(self):
        # Run each function twice, assert byte-identical output
        fns = [
            lambda: paper_id("10.1039/C2EE22190J"),
            lambda: author_id(1741101),
            lambda: element_id("Pt"),
            lambda: support_id("gamma-Al2O3"),
            lambda: feed_id([{"component": "NO", "mol_pct": 500.0}]),
            lambda: prep_id("incipient-wetness", 500, "air", "h2ptcl6"),
            lambda: catalyst_id(
                [{"element": "pt", "role": "active", "loading_wt_pct": 5.0}],
                "support:gamma-al2o3",
            ),
        ]
        for fn in fns:
            assert fn() == fn(), f"{fn} not deterministic"
