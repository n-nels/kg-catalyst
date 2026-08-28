"""Tests for EXTRACTION_PIPELINE — src/extraction/ package."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

# Allow imports from project root
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from schemas.parsed import ParsedBlock, TableGrid
from schemas.provenance import ProvenancePointer


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

SAMPLE_BLOCKS = [
    ParsedBlock(
        block_id="paper:10.1039_c2ee22190j:block:1",
        paper_id="paper:10.1039_c2ee22190j",
        section="abstract",
        byte_start=0,
        byte_end=200,
        text="We studied Pt/Al2O3 catalysts for H2-SCR of NO. The catalyst showed 85% conversion at 200°C.",
        seq=1,
    ),
    ParsedBlock(
        block_id="paper:10.1039_c2ee22190j:block:2",
        paper_id="paper:10.1039_c2ee22190j",
        section="experimental",
        byte_start=200,
        byte_end=500,
        text="Pt/Al2O3 was prepared by incipient wetness impregnation with H2PtCl6. Calcined at 500°C in air.",
        seq=2,
    ),
    ParsedBlock(
        block_id="paper:10.1039_c2ee22190j:block:3",
        paper_id="paper:10.1039_c2ee22190j",
        section="table",
        byte_start=500,
        byte_end=800,
        text="Table 1: Catalytic performance\nT(°C) | X_NO(%)\n200 | 85\n250 | 92",
        seq=3,
        table_structure=TableGrid(
            headers=["T(°C)", "X_NO(%)"],
            rows=[["200", "85"], ["250", "92"]],
            row_count=2,
            col_count=2,
        ),
    ),
]

SAMPLE_PASS1_OUTPUT = {
    "catalysts": [
        {
            "canonical_name": "1 wt% Pt/Al2O3",
            "metals": [
                {
                    "element": "pt",
                    "role": "active",
                    "loading_wt_pct": 1.0,
                    "raw_value": "1",
                    "raw_unit": "wt%",
                }
            ],
            "support_name": "gamma-Al2O3",
            "prep_method_name": "incipient-wetness",
            "particle_size_nm": None,
            "bet_area_m2_per_g": None,
            "dispersion": None,
            "supporting_text": "Pt/Al2O3 catalysts for H2-SCR",
        }
    ],
    "supports": [
        {
            "canonical_name": "gamma-Al2O3",
            "family": "oxide",
            "supporting_text": "Pt/Al2O3 was prepared",
        }
    ],
    "feeds": [
        {
            "components": [
                {"species": "NO", "mol_pct": 0.1, "raw_value": "0.1", "raw_unit": "vol%"},
                {"species": "NH3", "mol_pct": 0.1, "raw_value": "0.1", "raw_unit": "vol%"},
            ],
            "supporting_text": "0.1% NO, 0.1% NH3",
        }
    ],
    "prep_methods": [
        {
            "method_family": "incipient-wetness",
            "calcination_temp_C": 500,
            "calcination_atmosphere": "air",
            "precursor": "h2ptcl6",
            "stirring_rate_rpm": None,
            "drying_time_h": None,
            "ramp_rate_C_per_min": None,
            "ph": None,
            "supporting_text": "prepared by incipient wetness impregnation with H2PtCl6",
        }
    ],
    "reactors": [
        {
            "type": "fixed-bed",
            "bed_geometry": None,
            "dimensions": "quartz tube",
            "supporting_text": "fixed-bed quartz tube reactor",
        }
    ],
    "characterizations": [
        {
            "technique": "xrd",
            "key_finding": "Pt nanoparticles detected",
            "crystallite_size_nm": 5.2,
            "bet_surface_area_m2_per_g": None,
            "particle_size_nm": None,
            "dispersion_pct": None,
            "supporting_text": "XRD showed Pt nanoparticles",
        }
    ],
}

SAMPLE_PASS2_OUTPUT = {
    "test_conditions": [
        {
            "seq": 1,
            "temperature_C": 200,
            "pressure_bar": None,
            "space_velocity": 50000,
            "space_velocity_type": "GHSV",
            "feed_description": "0.1% NO, 0.1% NH3, 3% O2 in N2",
            "reactor_type": "fixed-bed",
            "supporting_text": "T(°C) | X_NO(%)",
        }
    ],
    "experiments": [
        {
            "testcond_seq": 1,
            "seq": 1,
            "temperature_C": 200,
            "conversion_pct": 85.0,
            "selectivity_pct": None,
            "yield_pct": None,
            "time_on_stream_h": None,
            "catalyst_name": "1 wt% Pt/Al2O3",
            "supporting_text": "200 | 85",
        },
        {
            "testcond_seq": 1,
            "seq": 2,
            "temperature_C": 250,
            "conversion_pct": 92.0,
            "selectivity_pct": None,
            "yield_pct": None,
            "time_on_stream_h": None,
            "catalyst_name": "1 wt% Pt/Al2O3",
            "supporting_text": "250 | 92",
        },
    ],
}


# ---------------------------------------------------------------------------
# parser._find_block_for_span
# ---------------------------------------------------------------------------


class TestFindBlockForSpan:
    def test_finds_exact_span(self):
        from src.extraction.parser import _find_block_for_span

        result = _find_block_for_span(SAMPLE_BLOCKS, "Pt/Al2O3 catalysts")
        assert result is not None
        block_id, block_text = result
        assert block_id == "paper:10.1039_c2ee22190j:block:1"
        assert "Pt/Al2O3 catalysts" in block_text

    def test_returns_none_for_missing_span(self):
        from src.extraction.parser import _find_block_for_span

        result = _find_block_for_span(SAMPLE_BLOCKS, "nonexistent text")
        assert result is None

    def test_finds_span_in_second_block(self):
        from src.extraction.parser import _find_block_for_span

        result = _find_block_for_span(SAMPLE_BLOCKS, "incipient wetness")
        assert result is not None
        block_id, _ = result
        assert block_id == "paper:10.1039_c2ee22190j:block:2"


# ---------------------------------------------------------------------------
# parser._make_provenance_pointer
# ---------------------------------------------------------------------------


class TestMakeProvenancePointer:
    def test_creates_pointer_with_span(self):
        from src.extraction.parser import _make_provenance_pointer

        block_text = "We studied Pt/Al2O3 catalysts for H2-SCR of NO."
        prov = _make_provenance_pointer(
            block_id="test:block:1",
            block_text=block_text,
            supporting_text="Pt/Al2O3 catalysts",
            confidence=0.9,
            field_name="catalyst",
            raw_value="1.0",
            raw_unit="wt%",
        )
        assert prov.block_id == "test:block:1"
        assert prov.char_start == 11
        assert prov.char_end == 29
        assert prov.confidence == 0.9
        assert prov.status == "extracted"
        assert prov.field_name == "catalyst"
        assert prov.raw_value == "1.0"
        assert prov.raw_unit == "wt%"

    def test_creates_pointer_for_missing_span(self):
        from src.extraction.parser import _make_provenance_pointer

        prov = _make_provenance_pointer(
            block_id="test:block:1",
            block_text="some text",
            supporting_text="missing span",
            confidence=0.8,
        )
        assert prov.status == "ambiguous"
        assert prov.confidence <= 0.3

    def test_empty_span_returns_none_offset(self):
        from src.extraction.parser import _make_provenance_pointer

        prov = _make_provenance_pointer(
            block_id="test:block:1",
            block_text="some text",
            supporting_text="",
            confidence=0.8,
        )
        assert prov.char_start == 0
        assert prov.char_end == 0


# ---------------------------------------------------------------------------
# parser._parse_metal
# ---------------------------------------------------------------------------


class TestParseMetal:
    def test_parses_valid_metal(self):
        from src.extraction.parser import _parse_metal

        raw = {
            "element": "Pt",
            "role": "active",
            "loading_wt_pct": 1.5,
            "raw_value": "1.5",
            "raw_unit": "wt%",
            "supporting_text": "1.5 wt% Pt",
        }
        metal = _parse_metal(raw, "test:block:1", "1.5 wt% Pt loaded")
        assert metal is not None
        assert metal.element == "pt"
        assert metal.role == "active"
        assert metal.loading_wt_pct == 1.5

    def test_missing_loading_defaults_to_zero(self):
        from src.extraction.parser import _parse_metal

        raw = {
            "element": "Pt",
            "role": "active",
            "loading_wt_pct": None,
            "supporting_text": "Pt catalyst",
        }
        metal = _parse_metal(raw, "test:block:1", "Pt catalyst")

        assert metal is not None
        assert metal.element == "pt"
        assert metal.loading_wt_pct == 0.0

    def test_invalid_role_defaults_to_active(self):
        from src.extraction.parser import _parse_metal

        raw = {
            "element": "Pt",
            "role": "invalid_role",
            "loading_wt_pct": 1.0,
            "supporting_text": "1 wt% Pt",
        }
        metal = _parse_metal(raw, "test:block:1", "1 wt% Pt")
        assert metal is not None
        assert metal.role == "active"


# ---------------------------------------------------------------------------
# parser._parse_catalyst
# ---------------------------------------------------------------------------


class TestParseCatalyst:
    def test_parses_valid_catalyst(self):
        from src.extraction.parser import _parse_catalyst

        cat = _parse_catalyst(SAMPLE_PASS1_OUTPUT["catalysts"][0], SAMPLE_BLOCKS)
        assert cat is not None
        assert cat.canonical_name == "1 wt% Pt/Al2O3"
        assert len(cat.metals) == 1
        assert cat.metals[0].element == "pt"
        assert len(cat.provenance_pointers) == 1
        assert cat.provenance_pointers[0].confidence == 0.8

    def test_returns_none_for_empty_metals(self):
        from src.extraction.parser import _parse_catalyst

        raw = {"metals": [], "supporting_text": "no metals"}
        cat = _parse_catalyst(raw, SAMPLE_BLOCKS)
        assert cat is None


# ---------------------------------------------------------------------------
# parser._parse_support
# ---------------------------------------------------------------------------


class TestParseSupport:
    def test_parses_valid_support(self):
        from src.extraction.parser import _parse_support

        sup = _parse_support(SAMPLE_PASS1_OUTPUT["supports"][0], SAMPLE_BLOCKS)
        assert sup is not None
        assert sup.canonical_name == "gamma-Al2O3"
        assert sup.family == "oxide"

    def test_returns_none_for_empty_name(self):
        from src.extraction.parser import _parse_support

        sup = _parse_support({"canonical_name": ""}, SAMPLE_BLOCKS)
        assert sup is None


# ---------------------------------------------------------------------------
# parser._parse_feed
# ---------------------------------------------------------------------------


class TestParseFeed:
    def test_parses_valid_feed(self):
        from src.extraction.parser import _parse_feed

        feed = _parse_feed(SAMPLE_PASS1_OUTPUT["feeds"][0], SAMPLE_BLOCKS)
        assert feed is not None
        assert len(feed.components) == 2
        assert feed.components[0].species == "NO"
        assert feed.components[0].mol_pct == 0.1

    def test_returns_none_for_empty_components(self):
        from src.extraction.parser import _parse_feed

        feed = _parse_feed({"components": []}, SAMPLE_BLOCKS)
        assert feed is None


# ---------------------------------------------------------------------------
# parser._parse_prep_method
# ---------------------------------------------------------------------------


class TestParsePrepMethod:
    def test_parses_valid_prep_method(self):
        from src.extraction.parser import _parse_prep_method

        prep = _parse_prep_method(SAMPLE_PASS1_OUTPUT["prep_methods"][0], SAMPLE_BLOCKS)
        assert prep is not None
        assert prep.method_family == "incipient-wetness"
        assert prep.calcination_temp_C == 500
        assert prep.calcination_atmosphere == "air"
        assert prep.precursor == "h2ptcl6"

    def test_returns_none_for_empty_method(self):
        from src.extraction.parser import _parse_prep_method

        prep = _parse_prep_method({"method_family": ""}, SAMPLE_BLOCKS)
        assert prep is None


# ---------------------------------------------------------------------------
# parser._parse_reactor
# ---------------------------------------------------------------------------


class TestParseReactor:
    def test_parses_valid_reactor(self):
        from src.extraction.parser import _parse_reactor

        reactor = _parse_reactor(SAMPLE_PASS1_OUTPUT["reactors"][0], SAMPLE_BLOCKS)
        assert reactor is not None
        assert reactor.type == "fixed-bed"
        assert reactor.dimensions == "quartz tube"
        # paper_id and seq are set later by extract.py
        assert reactor.paper_id == ""
        assert reactor.seq == 0


# ---------------------------------------------------------------------------
# parser._parse_test_condition
# ---------------------------------------------------------------------------


class TestParseTestCondition:
    def test_parses_valid_test_condition(self):
        from src.extraction.parser import _parse_test_condition

        tc = _parse_test_condition(SAMPLE_PASS2_OUTPUT["test_conditions"][0], SAMPLE_BLOCKS)
        assert tc is not None
        assert tc.temperature_C == 200
        assert tc.space_velocity == 50000
        assert tc.space_velocity_type == "GHSV"

    def test_invalid_sv_type_defaults_to_none(self):
        from src.extraction.parser import _parse_test_condition

        raw = {"space_velocity_type": "INVALID", "supporting_text": "test"}
        tc = _parse_test_condition(raw, SAMPLE_BLOCKS)
        assert tc is not None
        assert tc.space_velocity_type is None


# ---------------------------------------------------------------------------
# parser._parse_experiment
# ---------------------------------------------------------------------------


class TestParseExperiment:
    def test_parses_valid_experiment(self):
        from src.extraction.parser import _parse_experiment

        exp = _parse_experiment(SAMPLE_PASS2_OUTPUT["experiments"][0], SAMPLE_BLOCKS)
        assert exp is not None
        assert exp.temperature_C == 200
        assert exp.conversion_pct == 85.0

    def test_handles_null_fields(self):
        from src.extraction.parser import _parse_experiment

        raw = {"temperature_C": 300, "supporting_text": "300"}
        exp = _parse_experiment(raw, SAMPLE_BLOCKS)
        assert exp is not None
        assert exp.temperature_C == 300
        assert exp.conversion_pct is None
        assert exp.selectivity_pct is None


# ---------------------------------------------------------------------------
# parser._parse_characterization
# ---------------------------------------------------------------------------


class TestParseCharacterization:
    def test_parses_valid_characterization(self):
        from src.extraction.parser import _parse_characterization

        char = _parse_characterization(
            SAMPLE_PASS1_OUTPUT["characterizations"][0], SAMPLE_BLOCKS
        )
        assert char is not None
        assert char.technique == "xrd"
        assert char.key_finding == "Pt nanoparticles detected"
        assert char.crystallite_size_nm == 5.2

    def test_returns_none_for_empty_technique(self):
        from src.extraction.parser import _parse_characterization

        char = _parse_characterization({"technique": ""}, SAMPLE_BLOCKS)
        assert char is None


# ---------------------------------------------------------------------------
# parser.parse_pass1_output
# ---------------------------------------------------------------------------


class TestParsePass1Output:
    def test_parses_all_entity_types(self):
        from src.extraction.parser import parse_pass1_output

        result = parse_pass1_output(SAMPLE_PASS1_OUTPUT, SAMPLE_BLOCKS)
        assert len(result["catalysts"]) == 1
        assert len(result["supports"]) == 1
        assert len(result["feeds"]) == 1
        assert len(result["prep_methods"]) == 1
        assert len(result["reactors"]) == 1
        assert len(result["characterizations"]) == 1

    def test_handles_empty_output(self):
        from src.extraction.parser import parse_pass1_output

        result = parse_pass1_output({}, SAMPLE_BLOCKS)
        assert len(result["catalysts"]) == 0
        assert len(result["supports"]) == 0
        assert len(result["feeds"]) == 0
        assert len(result["prep_methods"]) == 0
        assert len(result["reactors"]) == 0
        assert len(result["characterizations"]) == 0


# ---------------------------------------------------------------------------
# parser.parse_pass2_output
# ---------------------------------------------------------------------------


class TestParsePass2Output:
    def test_parses_test_conditions_and_experiments(self):
        from src.extraction.parser import parse_pass2_output

        result = parse_pass2_output(SAMPLE_PASS2_OUTPUT, SAMPLE_BLOCKS)
        assert len(result["test_conditions"]) == 1
        assert len(result["experiments"]) == 2

    def test_handles_empty_output(self):
        from src.extraction.parser import parse_pass2_output

        result = parse_pass2_output({}, SAMPLE_BLOCKS)
        assert len(result["test_conditions"]) == 0
        assert len(result["experiments"]) == 0


# ---------------------------------------------------------------------------
# extract._assign_paper_scoped_seqs
# ---------------------------------------------------------------------------


class TestAssignPaperScopedSeqs:
    def test_assigns_reactor_seqs(self):
        from src.extraction.extract import _assign_paper_scoped_seqs
        from schemas.entities.reactor import Reactor
        from schemas.entities.test_condition import TestCondition
        from schemas.entities.experiment import Experiment
        from schemas.entities.characterization import Characterization

        reactors = [
            Reactor(paper_id="", seq=0, type="fixed-bed"),
            Reactor(paper_id="", seq=0, type="fluidized-bed"),
        ]
        _assign_paper_scoped_seqs("paper:test", reactors, [], [], [])
        assert reactors[0].seq == 1
        assert reactors[1].seq == 2
        assert reactors[0].paper_id == "paper:test"

    def test_assigns_test_condition_seqs(self):
        from src.extraction.extract import _assign_paper_scoped_seqs
        from schemas.entities.reactor import Reactor
        from schemas.entities.test_condition import TestCondition
        from schemas.entities.experiment import Experiment
        from schemas.entities.characterization import Characterization

        tcs = [
            TestCondition(paper_id="", seq=0, temperature_C=200),
            TestCondition(paper_id="", seq=0, temperature_C=250),
        ]
        _assign_paper_scoped_seqs("paper:test", [], tcs, [], [])
        assert tcs[0].seq == 1
        assert tcs[1].seq == 2

    def test_assigns_experiment_seqs(self):
        from src.extraction.extract import _assign_paper_scoped_seqs
        from schemas.entities.reactor import Reactor
        from schemas.entities.test_condition import TestCondition
        from schemas.entities.experiment import Experiment
        from schemas.entities.characterization import Characterization

        exps = [
            Experiment(paper_id="", testcond_seq=0, seq=0, temperature_C=200),
            Experiment(paper_id="", testcond_seq=0, seq=0, temperature_C=200),
            Experiment(paper_id="", testcond_seq=0, seq=0, temperature_C=250),
        ]
        _assign_paper_scoped_seqs("paper:test", [], [], exps, [])
        # First two share same temperature -> same testcond_seq
        assert exps[0].testcond_seq == exps[1].testcond_seq
        assert exps[0].seq == 1
        assert exps[1].seq == 2
        # Third has different temperature -> different testcond_seq
        assert exps[2].testcond_seq != exps[0].testcond_seq

    def test_assigns_characterization_seqs(self):
        from src.extraction.extract import _assign_paper_scoped_seqs
        from schemas.entities.reactor import Reactor
        from schemas.entities.test_condition import TestCondition
        from schemas.entities.experiment import Experiment
        from schemas.entities.characterization import Characterization

        chars = [
            Characterization(paper_id="", technique="xrd", seq=0),
            Characterization(paper_id="", technique="xrd", seq=0),
            Characterization(paper_id="", technique="bet", seq=0),
        ]
        _assign_paper_scoped_seqs("paper:test", [], [], [], chars)
        assert chars[0].seq == 1
        assert chars[1].seq == 2
        assert chars[2].seq == 1  # different technique, starts at 1


# ---------------------------------------------------------------------------
# extract._compute_config_hash
# ---------------------------------------------------------------------------


class TestComputeConfigHash:
    def test_deterministic(self):
        from src.extraction.extract import _compute_config_hash

        h1 = _compute_config_hash("gpt-4o", 0.1, 4096, "abc123")
        h2 = _compute_config_hash("gpt-4o", 0.1, 4096, "abc123")
        assert h1 == h2
        assert len(h1) == 12

    def test_different_inputs_different_hash(self):
        from src.extraction.extract import _compute_config_hash

        h1 = _compute_config_hash("gpt-4o", 0.1, 4096, "abc123")
        h2 = _compute_config_hash("gpt-4o", 0.5, 4096, "abc123")
        assert h1 != h2


# ---------------------------------------------------------------------------
# prompts.vocab_hash
# ---------------------------------------------------------------------------


class TestVocabHash:
    def test_deterministic(self):
        from src.extraction.prompts import vocab_hash

        h1 = vocab_hash()
        h2 = vocab_hash()
        assert h1 == h2
        assert len(h1) == 12


# ---------------------------------------------------------------------------
# prompts.format_pass1_prompt
# ---------------------------------------------------------------------------


class TestFormatPass1Prompt:
    def test_returns_system_and_user_prompts(self):
        from src.extraction.prompts import format_pass1_prompt

        system, user = format_pass1_prompt(
            title="Test Paper",
            doi="10.1000/test",
            abstract="Abstract text",
            blocks=SAMPLE_BLOCKS[:2],  # Only non-table blocks
        )
        assert "chemistry" in system.lower()
        assert "Test Paper" in user
        assert "10.1000/test" in user
        assert "Abstract text" in user
        # Blocks should be included
        assert "block:1" in user
        assert "block:2" in user

    def test_handles_none_title_and_abstract(self):
        from src.extraction.prompts import format_pass1_prompt

        system, user = format_pass1_prompt(
            title=None,
            doi="10.1000/test",
            abstract=None,
            blocks=SAMPLE_BLOCKS[:1],
        )
        assert "Unknown" in user
        assert "Not available" in user


# ---------------------------------------------------------------------------
# prompts.format_pass2_prompt
# ---------------------------------------------------------------------------


class TestFormatPass2Prompt:
    def test_returns_system_and_user_prompts(self):
        from src.extraction.prompts import format_pass2_prompt

        system, user = format_pass2_prompt(
            title="Test Paper",
            doi="10.1000/test",
            table_blocks=SAMPLE_BLOCKS[2:],  # Only table blocks
            pass1_entities=SAMPLE_PASS1_OUTPUT,
        )
        assert "chemistry" in system.lower()
        assert "Test Paper" in user
        # Pass 1 entities should be included
        assert "1 wt% Pt/Al2O3" in user
        # Table should be included
        assert "block:3" in user


# ---------------------------------------------------------------------------
# LLMClient (unit tests without API calls)
# ---------------------------------------------------------------------------


class TestLLMConfig:
    def test_default_values(self, monkeypatch):
        from src.extraction.llm_client import LLMConfig

        monkeypatch.delenv("OPENAI_MODEL", raising=False)
        monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
        config = LLMConfig()
        assert config.model_name == "openai/gpt-4o"
        assert config.temperature == 1.0
        assert config.max_tokens == 4096
        assert config.max_retries == 3
        assert config.api_key is None
        assert config.api_base is None


class TestLLMResponse:
    def test_creation(self):
        from src.extraction.llm_client import LLMResponse

        resp = LLMResponse(
            content='{"key": "value"}',
            model="gpt-4o",
            usage={"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
            finish_reason="stop",
            wall_time_s=1.5,
            raw_json={"key": "value"},
        )
        assert resp.content == '{"key": "value"}'
        assert resp.raw_json == {"key": "value"}
        assert resp.wall_time_s == 1.5


# ---------------------------------------------------------------------------
# Integration: full parse pipeline
# ---------------------------------------------------------------------------


class TestFullParsePipeline:
    def test_pass1_round_trip(self):
        """Test that Pass 1 output can be parsed into valid entities."""
        from src.extraction.parser import parse_pass1_output
        from schemas.graphs import EntitySet, RawExtraction

        result = parse_pass1_output(SAMPLE_PASS1_OUTPUT, SAMPLE_BLOCKS)

        # Build entity set
        entity_set = EntitySet(
            catalysts=result["catalysts"],
            supports=result["supports"],
            feeds=result["feeds"],
            prep_methods=result["prep_methods"],
            reactors=result["reactors"],
            characterizations=result["characterizations"],
        )

        # Build raw extraction (should serialize without error)
        extraction = RawExtraction(
            paper_id="paper:10.1039_c2ee22190j",
            entities=entity_set,
        )

        # Verify it can be serialized to JSON
        json_str = extraction.model_dump_json()
        assert "1 wt% Pt/Al2O3" in json_str
        assert "gamma-Al2O3" in json_str

    def test_pass2_round_trip(self):
        """Test that Pass 2 output can be parsed into valid entities."""
        from src.extraction.parser import parse_pass2_output
        from schemas.graphs import EntitySet, RawExtraction

        result = parse_pass2_output(SAMPLE_PASS2_OUTPUT, SAMPLE_BLOCKS)

        entity_set = EntitySet(
            test_conditions=result["test_conditions"],
            experiments=result["experiments"],
        )

        extraction = RawExtraction(
            paper_id="paper:10.1039_c2ee22190j",
            entities=entity_set,
        )

        json_str = extraction.model_dump_json()
        assert "85.0" in json_str
        assert "92.0" in json_str
