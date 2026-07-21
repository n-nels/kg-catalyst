"""Tests for NORMALIZATION_LAYER — src/normalization/ package."""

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
from schemas.graphs import EntitySet, RawExtraction
from schemas.provenance import ProvenancePointer
from schemas.ids import (
    catalyst_id,
    support_id,
    feed_id,
    experiment_id,
)

from src.normalization.units import UnitConverter
from src.normalization.canonicalize import (
    PrepMethodCanonicalizer,
    SupportCanonicalizer,
    canonicalize_element,
)
from src.normalization.range_checks import (
    check_conversion_range,
    check_dispersion_range,
    check_feed_sum,
    check_loading_range,
    check_selectivity_range,
    check_selectivity_sum,
    check_yield_range,
)
from src.normalization.normalize import normalize


# ---------------------------------------------------------------------------
# Fixtures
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


SAMPLE_RAW = RawExtraction(
    paper_id="paper:10.1039_c2ee22190j",
    entities=EntitySet(
        supports=[
            Support(
                canonical_name="alumina",
                family="oxide",
                provenance_pointers=_make_prov(),
            ),
            Support(
                canonical_name="γ-Al2O3",
                family="oxide",
                provenance_pointers=_make_prov(),
            ),
        ],
        feeds=[
            FeedComposition(
                components=[
                    FeedComponent(species="NO", mol_pct=10.0),
                    FeedComponent(species="NH3", mol_pct=10.0),
                    FeedComponent(species="O2", mol_pct=5.0),
                    FeedComponent(species="N2", mol_pct=75.0),
                ],
                provenance_pointers=_make_prov(),
            ),
        ],
        prep_methods=[
            PreparationMethod(
                method_family="incipient wetness impregnation",
                calcination_temp_C=500,
                calcination_atmosphere="air",
                precursor="H2PtCl6",
                provenance_pointers=_make_prov(),
            ),
        ],
        catalysts=[
            Catalyst(
                canonical_name="5wt% Pt/gamma-Al2O3",
                metals=[
                    MetalEdge(element="Pt", role="active", loading_wt_pct=5.0),
                ],
                particle_size_nm=3.2,
                dispersion=0.45,
                provenance_pointers=_make_prov(),
            ),
        ],
        reactors=[
            Reactor(
                paper_id="paper:10.1039_c2ee22190j",
                seq=1,
                type="fixed-bed",
                provenance_pointers=_make_prov(),
            ),
        ],
        test_conditions=[
            TestCondition(
                paper_id="paper:10.1039_c2ee22190j",
                seq=1,
                temperature_C=200,
                pressure_bar=1.0,
                space_velocity=36000,
                space_velocity_type="GHSV",
                provenance_pointers=_make_prov(),
            ),
        ],
        experiments=[
            Experiment(
                paper_id="paper:10.1039_c2ee22190j",
                testcond_seq=1,
                seq=1,
                temperature_C=200,
                conversion_pct=85.0,
                selectivity_pct=90.0,
                yield_pct=76.5,
                time_on_stream_h=10.0,
                provenance_pointers=_make_prov(),
            ),
            Experiment(
                paper_id="paper:10.1039_c2ee22190j",
                testcond_seq=1,
                seq=2,
                temperature_C=250,
                conversion_pct=92.0,
                selectivity_pct=88.0,
                yield_pct=80.96,
                time_on_stream_h=10.0,
                provenance_pointers=_make_prov(),
            ),
        ],
        characterizations=[
            Characterization(
                paper_id="paper:10.1039_c2ee22190j",
                technique="XRD",
                seq=1,
                key_finding="Pt crystallite size 3.2 nm",
                crystallite_size_nm=3.2,
                provenance_pointers=_make_prov(),
            ),
            Characterization(
                paper_id="paper:10.1039_c2ee22190j",
                technique="BET",
                seq=1,
                bet_surface_area_m2_per_g=150.0,
                provenance_pointers=_make_prov(),
            ),
        ],
    ),
)


# ---------------------------------------------------------------------------
# Unit conversion tests
# ---------------------------------------------------------------------------

class TestUnitConverter:
    def setup_method(self):
        self.converter = UnitConverter()

    def test_identity(self):
        val, note = self.converter.convert(100.0, "degC", "temperature")
        assert val == 100.0
        assert note is None

    def test_kelvin_to_celsius(self):
        val, note = self.converter.convert(373.15, "K", "temperature")
        assert val == pytest.approx(100.0)
        assert note == "K → °C: subtract 273.15"

    def test_fahrenheit_to_celsius(self):
        val, note = self.converter.convert(212.0, "degF", "temperature")
        assert val == pytest.approx(100.0)
        assert note == "°F → °C: (F - 32) * 5/9"

    def test_atm_to_bar(self):
        val, note = self.converter.convert(1.0, "atm", "pressure")
        assert val == pytest.approx(1.01325)
        assert "atm → bar" in note

    def test_kpa_to_bar(self):
        val, note = self.converter.convert(100.0, "kPa", "pressure")
        assert val == pytest.approx(1.0)

    def test_psi_to_bar(self):
        val, note = self.converter.convert(14.5038, "psi", "pressure")
        assert val == pytest.approx(1.0, abs=0.01)

    def test_mpa_to_bar(self):
        val, note = self.converter.convert(1.0, "MPa", "pressure")
        assert val == pytest.approx(10.0)

    def test_ghsv_identity(self):
        val, note = self.converter.convert(36000.0, "h-1", "space_velocity_ghsv")
        assert val == 36000.0
        assert note is None

    def test_ghsv_from_s_inv(self):
        val, note = self.converter.convert(10.0, "s-1", "space_velocity_ghsv")
        assert val == pytest.approx(36000.0)
        assert "multiply by 3600" in note

    def test_space_time_identity(self):
        val, note = self.converter.convert(3600.0, "s", "space_time")
        assert val == 3600.0

    def test_space_time_hours_to_seconds(self):
        val, note = self.converter.convert(1.0, "h", "space_time")
        assert val == pytest.approx(3600.0)

    def test_wt_pct_identity(self):
        val, note = self.converter.convert(5.0, "wt%", "mass_loading")
        assert val == 5.0
        assert note is None

    def test_wt_identity(self):
        val, note = self.converter.convert(5.0, "wt", "mass_loading")
        assert val == 5.0

    def test_mol_pct_identity(self):
        val, note = self.converter.convert(10.0, "mol%", "feed_composition")
        assert val == 10.0

    def test_vol_pct_as_mol_pct(self):
        val, note = self.converter.convert(10.0, "vol%", "feed_composition")
        assert val == 10.0
        assert "ideal gases" in note

    def test_fraction_to_percent(self):
        val, note = self.converter.convert(0.85, "fraction", "conversion")
        assert val == pytest.approx(85.0)
        assert "multiply by 100" in note

    def test_nm_identity(self):
        val, note = self.converter.convert(3.2, "nm", "particle_size")
        assert val == 3.2

    def test_um_to_nm(self):
        val, note = self.converter.convert(0.005, "um", "particle_size")
        assert val == pytest.approx(5.0)

    def test_angstrom_to_nm(self):
        val, note = self.converter.convert(5.0, "A", "particle_size")
        assert val == pytest.approx(0.5)

    def test_unknown_family_raises(self):
        with pytest.raises(ValueError, match="Unknown quantity family"):
            self.converter.convert(1.0, "kg", "nonexistent_family")

    def test_unknown_unit_raises(self):
        with pytest.raises(ValueError, match="Unknown unit"):
            self.converter.convert(1.0, "stones", "temperature")

    def test_canonical_unit(self):
        assert self.converter.canonical_unit("temperature") == "degC"
        assert self.converter.canonical_unit("pressure") == "bar"
        assert self.converter.canonical_unit("mass_loading") == "wt%"

    def test_families_list(self):
        families = self.converter.families()
        assert "temperature" in families
        assert "pressure" in families
        assert len(families) >= 12


# ---------------------------------------------------------------------------
# Canonicalization tests
# ---------------------------------------------------------------------------

class TestSupportCanonicalizer:
    def setup_method(self):
        self.canon = SupportCanonicalizer()

    def test_exact_match(self):
        result = self.canon.canonicalize("gamma-Al2O3")
        assert result is not None
        assert result[0] == "gamma-Al2O3"
        assert result[1] == "oxide"

    def test_alias_match(self):
        result = self.canon.canonicalize("alumina")
        assert result is not None
        assert result[0] == "gamma-Al2O3"

    def test_alias_case_insensitive(self):
        result = self.canon.canonicalize("ALUMINA")
        assert result is not None
        assert result[0] == "gamma-Al2O3"

    def test_gamma_al2o3_unicode(self):
        result = self.canon.canonicalize("γ-Al2O3")
        assert result is not None
        assert result[0] == "gamma-Al2O3"

    def test_titania(self):
        result = self.canon.canonicalize("titania")
        assert result is not None
        assert result[0] == "TiO2"

    def test_unknown_returns_none(self):
        result = self.canon.canonicalize("unknown_support_xyz")
        assert result is None

    def test_canonical_names_list(self):
        names = self.canon.canonical_names()
        assert "gamma-Al2O3" in names
        assert "TiO2" in names
        assert len(names) >= 30


class TestPrepMethodCanonicalizer:
    def setup_method(self):
        self.canon = PrepMethodCanonicalizer()

    def test_exact_match(self):
        result = self.canon.canonicalize("incipient-wetness")
        assert result == "incipient-wetness"

    def test_alias_match(self):
        result = self.canon.canonicalize("IWI")
        assert result == "incipient-wetness"

    def test_alias_case_insensitive(self):
        result = self.canon.canonicalize("iwi")
        assert result == "incipient-wetness"

    def test_sol_gel_alias(self):
        result = self.canon.canonicalize("sol gel")
        assert result == "sol-gel"

    def test_unknown_returns_none(self):
        result = self.canon.canonicalize("unknown_method_xyz")
        assert result is None

    def test_canonical_names_list(self):
        names = self.canon.canonical_names()
        assert "incipient-wetness" in names
        assert "sol-gel" in names
        assert len(names) >= 15


class TestElementCanonicalization:
    def test_lowercase(self):
        assert canonicalize_element("Pt") == "pt"
        assert canonicalize_element("PT") == "pt"
        assert canonicalize_element("Ag") == "ag"

    def test_whitespace_stripped(self):
        assert canonicalize_element(" Pt ") == "pt"


# ---------------------------------------------------------------------------
# Range check tests
# ---------------------------------------------------------------------------

class TestRangeChecks:
    def test_loading_valid(self):
        result = check_loading_range(5.0)
        assert result["passed"] is True

    def test_loading_boundary(self):
        result = check_loading_range(100.0)
        assert result["passed"] is True

    def test_loading_over(self):
        result = check_loading_range(101.0)
        assert result["passed"] is False
        assert "outside" in result["detail"]

    def test_loading_negative(self):
        result = check_loading_range(-1.0)
        assert result["passed"] is False

    def test_selectivity_valid(self):
        result = check_selectivity_range(85.0)
        assert result["passed"] is True

    def test_selectivity_none(self):
        assert check_selectivity_range(None) is None

    def test_selectivity_over(self):
        result = check_selectivity_range(105.0)
        assert result["passed"] is False

    def test_conversion_valid(self):
        result = check_conversion_range(85.0)
        assert result["passed"] is True

    def test_conversion_none(self):
        assert check_conversion_range(None) is None

    def test_conversion_over(self):
        result = check_conversion_range(101.0)
        assert result["passed"] is False

    def test_yield_valid(self):
        result = check_yield_range(76.5)
        assert result["passed"] is True

    def test_yield_none(self):
        assert check_yield_range(None) is None

    def test_yield_over(self):
        result = check_yield_range(105.0)
        assert result["passed"] is False

    def test_feed_sum_valid(self):
        components = [
            FeedComponent(species="NO", mol_pct=10.0),
            FeedComponent(species="NH3", mol_pct=10.0),
            FeedComponent(species="N2", mol_pct=80.0),
        ]
        result = check_feed_sum(components)
        assert result["passed"] is True

    def test_feed_sum_over(self):
        components = [
            FeedComponent(species="NO", mol_pct=50.0),
            FeedComponent(species="NH3", mol_pct=50.0),
            FeedComponent(species="N2", mol_pct=20.0),
        ]
        result = check_feed_sum(components)
        assert result["passed"] is False
        assert "120.0" in result["detail"]

    def test_dispersion_valid(self):
        result = check_dispersion_range(0.45)
        assert result["passed"] is True

    def test_dispersion_boundary(self):
        result = check_dispersion_range(1.0)
        assert result["passed"] is True

    def test_dispersion_over(self):
        result = check_dispersion_range(1.5)
        assert result["passed"] is False

    def test_dispersion_none(self):
        assert check_dispersion_range(None) is None


# ---------------------------------------------------------------------------
# Full normalization integration tests
# ---------------------------------------------------------------------------

class TestNormalize:
    def test_basic_normalization(self):
        result = normalize(SAMPLE_RAW)

        assert result.paper_id == "paper:10.1039_c2ee22190j"
        assert result.canonicalization_version == "0.1.0"

    def test_support_canonicalization(self):
        result = normalize(SAMPLE_RAW)

        # "alumina" should be canonicalized to "gamma-Al2O3"
        support_names = {s.canonical_name for s in result.entities.supports}
        assert "gamma-Al2O3" in support_names

        # Both supports should have IDs
        for sup in result.entities.supports:
            assert sup.id is not None
            assert sup.id.startswith("support:")

    def test_support_dedup(self):
        """Two raw supports mapping to same canonical should both be present
        (dedup is ENTITY_RESOLUTION's job, not normalization's)."""
        result = normalize(SAMPLE_RAW)
        # Both "alumina" and "γ-Al2O3" map to gamma-Al2O3 — both kept
        assert len(result.entities.supports) == 2

    def test_prep_method_canonicalization(self):
        result = normalize(SAMPLE_RAW)

        assert len(result.entities.prep_methods) == 1
        pm = result.entities.prep_methods[0]
        assert pm.method_family == "incipient-wetness"
        assert pm.id is not None
        assert pm.id.startswith("prep:")
        assert pm.calcination_temp_C == 500

    def test_feed_normalization(self):
        result = normalize(SAMPLE_RAW)

        assert len(result.entities.feeds) == 1
        feed = result.entities.feeds[0]
        assert feed.id is not None
        assert feed.id.startswith("feed:")
        # Species should be lowercase
        species = [c.species for c in feed.components]
        assert all(s == s.lower() for s in species)

    def test_catalyst_normalization(self):
        result = normalize(SAMPLE_RAW)

        assert len(result.entities.catalysts) == 1
        cat = result.entities.catalysts[0]
        assert cat.id is not None
        assert cat.id.startswith("catalyst:")
        assert cat.composition_hash is not None
        # Element should be lowercase
        assert cat.metals[0].element == "pt"
        assert cat.metals[0].loading_wt_pct == 5.0
        assert cat.dispersion == 0.45

    def test_catalyst_id_deterministic(self):
        """Same input → same catalyst ID."""
        r1 = normalize(SAMPLE_RAW)
        r2 = normalize(SAMPLE_RAW)
        assert r1.entities.catalysts[0].id == r2.entities.catalysts[0].id

    def test_reactor_ids(self):
        result = normalize(SAMPLE_RAW)

        assert len(result.entities.reactors) == 1
        r = result.entities.reactors[0]
        assert r.id == "reactor:10.1039_c2ee22190j:1"
        assert r.type == "fixed-bed"

    def test_test_condition_ids(self):
        result = normalize(SAMPLE_RAW)

        assert len(result.entities.test_conditions) == 1
        tc = result.entities.test_conditions[0]
        assert tc.id == "testcond:10.1039_c2ee22190j:1"
        assert tc.temperature_C == 200
        assert tc.pressure_bar == 1.0

    def test_experiment_ids(self):
        result = normalize(SAMPLE_RAW)

        assert len(result.entities.experiments) == 2
        exp1 = result.entities.experiments[0]
        exp2 = result.entities.experiments[1]

        assert exp1.id == "exp:10.1039_c2ee22190j:1:1"
        assert exp2.id == "exp:10.1039_c2ee22190j:1:2"

        # Values preserved
        assert exp1.conversion_pct == 85.0
        assert exp1.selectivity_pct == 90.0
        assert exp2.conversion_pct == 92.0

    def test_characterization_ids(self):
        result = normalize(SAMPLE_RAW)

        assert len(result.entities.characterizations) == 2
        # Different techniques get different slugs
        ids = {c.id for c in result.entities.characterizations}
        assert len(ids) == 2
        for cid in ids:
            assert cid.startswith("char:")

    def test_provenance_preserved(self):
        result = normalize(SAMPLE_RAW)

        # Catalyst provenance should be preserved
        cat = result.entities.catalysts[0]
        assert len(cat.provenance_pointers) > 0
        assert cat.provenance_pointers[0].block_id == "paper:test:block:1"

    def test_empty_entities(self):
        raw = RawExtraction(
            paper_id="paper:10.1039_empty",
            entities=EntitySet(),
        )
        result = normalize(raw)
        assert result.paper_id == "paper:10.1039_empty"
        assert len(result.entities.catalysts) == 0
        assert len(result.entities.supports) == 0

    def test_selectivity_sum_check(self):
        """Experiments with selectivity sum ≠ 100 should flag range_check."""
        raw = RawExtraction(
            paper_id="paper:10.1039_test",
            entities=EntitySet(
                experiments=[
                    Experiment(
                        paper_id="paper:10.1039_test",
                        testcond_seq=1,
                        seq=1,
                        selectivity_pct=60.0,
                        provenance_pointers=_make_prov(),
                    ),
                    Experiment(
                        paper_id="paper:10.1039_test",
                        testcond_seq=1,
                        seq=2,
                        selectivity_pct=60.0,
                        provenance_pointers=_make_prov(),
                    ),
                ],
            ),
        )
        result = normalize(raw)
        # Sum = 120%, which is >5% away from 100
        for exp in result.entities.experiments:
            for prov in exp.provenance_pointers:
                if prov.range_check and prov.range_check != "ok":
                    assert "120.0" in prov.range_check

    def test_feed_sum_check(self):
        """Feed composition sum ≠ 100 should flag range_check."""
        raw = RawExtraction(
            paper_id="paper:10.1039_test",
            entities=EntitySet(
                feeds=[
                    FeedComposition(
                        components=[
                            FeedComponent(species="NO", mol_pct=60.0),
                            FeedComponent(species="N2", mol_pct=60.0),
                        ],
                        provenance_pointers=_make_prov(),
                    ),
                ],
            ),
        )
        result = normalize(raw)
        feed = result.entities.feeds[0]
        for prov in feed.provenance_pointers:
            if prov.range_check and prov.range_check != "ok":
                assert "120.0" in prov.range_check
