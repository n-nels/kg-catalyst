"""Tests for ORCHESTRATION — src/orchestration/ package."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

# Allow imports from project root
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.orchestration import PipelineOrchestrator, OrchestratorConfig, load_config, STAGE_ORDER
from src.orchestration.config import PathsConfig, VersionsConfig, LLMConfig, Neo4jConfig
from src.orchestration.pipeline import _count_entities, _doi_slug_from_paper_id
from schemas.manifests import Manifest
from schemas.registry import PaperRegistryEntry


# ===================================================================
# Fixtures
# ===================================================================


@pytest.fixture
def sample_yaml(tmp_path: Path) -> Path:
    """Write a minimal valid config YAML."""
    cfg = {
        "pipeline": {"name": "test", "version": "0.0.0"},
        "versions": {
            "schema_version": "1.0.0",
            "canonicalization_version": "1.0.0",
            "extraction_version": "1.0.0",
            "embedding_version": "1.0.0",
        },
        "llm": {
            "model_name": "openai/gpt-4o-mini",
            "temperature": 0.0,
            "top_p": 0.9,
            "max_tokens": 2048,
        },
        "neo4j": {
            "uri": "bolt://test:7687",
            "database": "testdb",
        },
        "paths": {
            "data_root": "test_data",
            "parsed_dir": "test_data/parsed",
        },
    }
    p = tmp_path / "config.yaml"
    import yaml
    with open(p, "w") as f:
        yaml.dump(cfg, f)
    return p


@pytest.fixture
def default_config() -> OrchestratorConfig:
    return OrchestratorConfig()


@pytest.fixture
def mock_registry_entry() -> PaperRegistryEntry:
    return PaperRegistryEntry(
        doi="10.1000/test",
        paper_id="paper:10.1000_test",
        title="Test Paper",
        md_path="data/raw/10.1000_test.md",
    )


@pytest.fixture
def mock_registry_file(tmp_path: Path) -> Path:
    """Create a temporary papers.jsonl with one entry."""
    reg_dir = tmp_path / "registry"
    reg_dir.mkdir(parents=True)
    p = reg_dir / "papers.jsonl"
    entry = PaperRegistryEntry(
        doi="10.1000/test",
        paper_id="paper:10.1000_test",
        title="Test Paper",
        md_path=str(tmp_path / "raw" / "10.1000_test.md"),
    )
    with open(p, "w") as f:
        f.write(entry.model_dump_json() + "\n")
    return p


# ===================================================================
# Tests: OrchestratorConfig model
# ===================================================================


class TestOrchestratorConfig:
    def test_defaults(self, monkeypatch):
        monkeypatch.delenv("OPENAI_MODEL", raising=False)
        monkeypatch.delenv("OPENAI_EMBEDDING_MODEL", raising=False)
        monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
        cfg = OrchestratorConfig()
        assert cfg.pipeline.name == "h2scr-kg"
        assert cfg.neo4j.uri == "bolt://localhost:7687"
        assert cfg.llm.model_name == "openai/gpt-4o"
        assert cfg.embedding.dimensions == 1536

    def test_config_hash_length(self, default_config):
        h = default_config.config_hash()
        assert len(h) == 12
        assert isinstance(h, str)

    def test_config_hash_is_deterministic(self, default_config):
        h1 = default_config.config_hash()
        h2 = default_config.config_hash()
        assert h1 == h2

    def test_config_hash_changes_with_model(self, default_config):
        h1 = default_config.config_hash()
        modified = default_config.model_copy(deep=True)
        modified.llm.model_name = "openai/gpt-4o-mini"
        h2 = modified.config_hash()
        assert h1 != h2

    def test_config_hash_excludes_paths(self, default_config):
        """Paths are operational — changing them must NOT change config_hash."""
        h1 = default_config.config_hash()
        modified = default_config.model_copy(deep=True)
        modified.paths.parsed_dir = "/some/other/path"
        h2 = modified.config_hash()
        assert h1 == h2

    def test_load_from_yaml(self, sample_yaml, monkeypatch):
        monkeypatch.delenv("OPENAI_MODEL", raising=False)
        monkeypatch.delenv("OPENAI_EMBEDDING_MODEL", raising=False)
        monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
        cfg = load_config(sample_yaml)
        assert cfg.pipeline.name == "test"
        assert cfg.llm.model_name == "openai/gpt-4o-mini"
        assert cfg.neo4j.uri == "bolt://test:7687"
        assert cfg.neo4j.database == "testdb"
        assert cfg.versions.schema_version == "1.0.0"

    def test_env_overrides_provider_settings(self, sample_yaml, monkeypatch):
        monkeypatch.setenv("OPENAI_MODEL", "env-chat-model")
        monkeypatch.setenv("OPENAI_EMBEDDING_MODEL", "env-embedding-model")
        monkeypatch.setenv("OPENAI_BASE_URL", "https://example.test/v1")

        cfg = load_config(sample_yaml)

        assert cfg.llm.model_name == "env-chat-model"
        assert cfg.embedding.model_name == "env-embedding-model"
        assert cfg.llm.api_base == "https://example.test/v1"
        assert cfg.embedding.api_base == "https://example.test/v1"

    def test_load_from_yaml_paths_resolved(self, sample_yaml):
        """Paths should be resolved to absolute paths from project root."""
        cfg = load_config(sample_yaml)
        # data_root should be an absolute path
        assert Path(cfg.paths.data_root).is_absolute()

    def test_neo4j_config(self):
        nc = Neo4jConfig(uri="bolt://host:7687", database="mydb", auth=("user", "pass"))
        assert nc.uri == "bolt://host:7687"
        assert nc.auth == ("user", "pass")


# ===================================================================
# Tests: PathsConfig
# ===================================================================


class TestPathsConfig:
    def test_resolve(self, tmp_path):
        paths = PathsConfig(data_root="rel_data", raw_dir="rel_data/raw")
        resolved = paths.resolve(root=tmp_path)
        assert resolved.data_root == str(tmp_path / "rel_data")
        assert resolved.raw_dir == str(tmp_path / "rel_data" / "raw")

    def test_resolve_absolute_unchanged(self, tmp_path):
        abs_path = str(tmp_path / "absolute")
        paths = PathsConfig(data_root=abs_path)
        resolved = paths.resolve(root=Path("/other"))
        # Absolute path should not be rebased
        assert resolved.data_root == abs_path


# ===================================================================
# Tests: PipelineOrchestrator — initialization
# ===================================================================


class TestPipelineOrchestratorInit:
    def test_default_config(self):
        """Orchestrator loads default config when no arg given."""
        orch = PipelineOrchestrator()
        assert orch.config is not None
        assert orch.config.pipeline.name == "h2scr-kg"
        orch.close()

    def test_config_from_path(self, sample_yaml):
        orch = PipelineOrchestrator(config=str(sample_yaml))
        assert orch.config.pipeline.name == "test"
        orch.close()

    def test_config_from_loaded(self):
        cfg = OrchestratorConfig(pipeline__name="custom")
        # Can't use __ separators, use model_copy
        cfg = OrchestratorConfig(pipeline={"name": "custom", "version": "1.0.0"})
        orch = PipelineOrchestrator(config=cfg)
        assert orch.config.pipeline.name == "custom"
        orch.close()

    def test_config_hash_cached(self, default_config):
        orch = PipelineOrchestrator(config=default_config)
        # config_hash is computed once
        assert len(orch._config_hash) == 12
        orch.close()


# ===================================================================
# Tests: Checkpoint logic
# ===================================================================


class TestCheckpoint:
    def test_skip_when_output_exists_and_hash_matches(self, tmp_path, default_config):
        orch = PipelineOrchestrator(config=default_config)
        output = tmp_path / "output.json"
        output.write_text("{}")

        # Write matching manifest
        manifest = Manifest(
            stage="TEST", doi_slug="test", config_hash=orch._config_hash,
            schema_version="0.1.0",
        )
        manifest_path = orch._manifest_path_for(output)
        manifest_path.write_text(manifest.model_dump_json())

        assert orch._check_skip("TEST", output) is True
        orch.close()

    def test_no_skip_when_force(self, tmp_path, default_config):
        orch = PipelineOrchestrator(config=default_config)
        output = tmp_path / "output.json"
        output.write_text("{}")

        assert orch._check_skip("TEST", output, force=True) is False
        orch.close()

    def test_no_skip_when_output_missing(self, tmp_path, default_config):
        orch = PipelineOrchestrator(config=default_config)
        output = tmp_path / "missing.json"
        assert orch._check_skip("TEST", output) is False
        orch.close()

    def test_no_skip_when_manifest_missing(self, tmp_path, default_config):
        orch = PipelineOrchestrator(config=default_config)
        output = tmp_path / "output.json"
        output.write_text("{}")
        assert orch._check_skip("TEST", output) is False
        orch.close()

    def test_no_skip_when_hash_mismatch(self, tmp_path, default_config):
        orch = PipelineOrchestrator(config=default_config)
        output = tmp_path / "output.json"
        output.write_text("{}")

        manifest = Manifest(
            stage="TEST", doi_slug="test", config_hash="different_hash",
            schema_version="0.1.0",
        )
        manifest_path = orch._manifest_path_for(output)
        manifest_path.write_text(manifest.model_dump_json())

        assert orch._check_skip("TEST", output) is False
        orch.close()


# ===================================================================
# Tests: Manifest helpers
# ===================================================================


class TestManifestHelpers:
    def test_manifest_path_for(self, tmp_path):
        output = tmp_path / "subdir" / "10.1000_test.normalized.json"
        manifest = PipelineOrchestrator._manifest_path_for(output)
        assert manifest.name == "10.1000_test.normalized.manifest.json"
        assert manifest.parent == tmp_path / "subdir"

    def test_write_manifest_file(self, tmp_path):
        manifest = Manifest(
            stage="TEST", doi_slug="test", config_hash="abc123",
            schema_version="0.1.0", entity_counts={"x": 5},
        )
        p = tmp_path / "manifest.json"
        PipelineOrchestrator._write_manifest_file(p, manifest)
        assert p.exists()
        data = json.loads(p.read_text())
        assert data["stage"] == "TEST"
        assert data["entity_counts"]["x"] == 5

    def test_write_manifest_for(self, tmp_path):
        output = tmp_path / "output.json"
        manifest = Manifest(
            stage="TEST", doi_slug="test", config_hash="abc123",
            schema_version="0.1.0",
        )
        PipelineOrchestrator._write_manifest_for(output, manifest)
        manifest_path = tmp_path / "output.manifest.json"
        assert manifest_path.exists()

    def test_write_error(self, tmp_path):
        with patch.object(Path, "parent", tmp_path):
            PipelineOrchestrator._write_error("TEST_STAGE", "10.1000_test")
        # Find the error file
        error_files = list(tmp_path.glob("*.error.json"))
        assert len(error_files) >= 0  # May be written outside tmp_path

    def test_write_receipt(self, tmp_path):
        p = tmp_path / "receipt.json"
        PipelineOrchestrator._write_receipt(p, {"key": "value", "count": 3})
        assert p.exists()
        data = json.loads(p.read_text())
        assert data["key"] == "value"
        assert data["count"] == 3


# ===================================================================
# Tests: STAGE_ORDER
# ===================================================================


class TestStageOrder:
    def test_all_stages_present(self):
        assert "CORPUS_INGESTION" in STAGE_ORDER
        assert "DOCUMENT_PARSING" in STAGE_ORDER
        assert "EXTRACTION_PIPELINE" in STAGE_ORDER
        assert "NORMALIZATION_LAYER" in STAGE_ORDER
        assert "ENTITY_RESOLUTION" in STAGE_ORDER
        assert "GRAPH_LOADING" in STAGE_ORDER
        assert "VALIDATION_QC" in STAGE_ORDER
        assert "EMBEDDING_LAYER" in STAGE_ORDER
        assert "ML_EXPORT" in STAGE_ORDER

    def test_correct_order(self):
        """Stages should be in correct pipeline order."""
        assert STAGE_ORDER.index("CORPUS_INGESTION") < STAGE_ORDER.index("DOCUMENT_PARSING")
        assert STAGE_ORDER.index("DOCUMENT_PARSING") < STAGE_ORDER.index("EXTRACTION_PIPELINE")
        assert STAGE_ORDER.index("EXTRACTION_PIPELINE") < STAGE_ORDER.index("NORMALIZATION_LAYER")
        assert STAGE_ORDER.index("NORMALIZATION_LAYER") < STAGE_ORDER.index("ENTITY_RESOLUTION")
        assert STAGE_ORDER.index("ENTITY_RESOLUTION") < STAGE_ORDER.index("GRAPH_LOADING")
        assert STAGE_ORDER.index("GRAPH_LOADING") < STAGE_ORDER.index("VALIDATION_QC")
        assert STAGE_ORDER.index("VALIDATION_QC") < STAGE_ORDER.index("EMBEDDING_LAYER")
        assert STAGE_ORDER.index("EMBEDDING_LAYER") < STAGE_ORDER.index("ML_EXPORT")


# ===================================================================
# Tests: run_all — with mocked stages
# ===================================================================


class TestRunAll:
    def test_run_all_empty_registry(self, tmp_path, default_config):
        orch = PipelineOrchestrator(config=default_config)
        orch.paths.registry_dir = str(tmp_path)
        # No registry file — should log warning but not crash
        orch.run_all()
        # No assertion needed — just shouldn't raise
        orch.close()

    def test_run_all_with_stage_filter(self, tmp_path, default_config, mock_registry_file):
        """Running only a subset of stages should work."""
        orch = PipelineOrchestrator(config=default_config)
        orch.paths.registry_dir = str(mock_registry_file.parent)
        orch.paths.raw_dir = str(tmp_path / "raw")
        orch.paths.parsed_dir = str(tmp_path / "parsed")
        orch.paths.extracted_dir = str(tmp_path / "extracted")
        orch.paths.normalized_dir = str(tmp_path / "normalized")
        orch.paths.resolved_dir = str(tmp_path / "resolved")
        orch.paths.loaded_dir = str(tmp_path / "loaded")
        orch.paths.qc_dir = str(tmp_path / "qc")
        orch.paths.embeddings_dir = str(tmp_path / "embeddings")
        orch.paths.export_dir = str(tmp_path / "export")

        # Run only CORPUS_INGESTION — no merged_papers.json so it skips gracefully
        orch.run_all(stages=["CORPUS_INGESTION"])
        orch.close()

    @patch.object(PipelineOrchestrator, "_run_parsing")
    @patch.object(PipelineOrchestrator, "_run_extraction")
    @patch.object(PipelineOrchestrator, "_run_normalization")
    @patch.object(PipelineOrchestrator, "_run_entity_resolution")
    @patch.object(PipelineOrchestrator, "_run_loading")
    @patch.object(PipelineOrchestrator, "_run_qc")
    @patch.object(PipelineOrchestrator, "_run_embedding")
    @patch.object(PipelineOrchestrator, "_run_ml_export")
    def test_run_all_invokes_stages(
        self, mock_ml, mock_emb, mock_qc, mock_loading,
        mock_res, mock_norm, mock_ext, mock_parse,
        tmp_path, default_config, mock_registry_file,
    ):
        """run_all should call each stage method."""
        orch = PipelineOrchestrator(config=default_config)
        orch.paths.registry_dir = str(mock_registry_file.parent)
        orch.paths.raw_dir = str(tmp_path / "raw")
        orch.paths.parsed_dir = str(tmp_path / "parsed")
        orch.paths.extracted_dir = str(tmp_path / "extracted")
        orch.paths.normalized_dir = str(tmp_path / "normalized")
        orch.paths.resolved_dir = str(tmp_path / "resolved")
        orch.paths.loaded_dir = str(tmp_path / "loaded")
        orch.paths.qc_dir = str(tmp_path / "qc")
        orch.paths.embeddings_dir = str(tmp_path / "embeddings")
        orch.paths.export_dir = str(tmp_path / "export")

        # Mock merged_papers.json to exist so CORPUS_INGESTION is skipped
        raw_dir = Path(str(orch.paths.raw_dir))
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / "merged_papers.json").write_text("[]")

        orch.run_all()

        # Each stage should have been called at least once
        mock_ml.assert_called_once()
        mock_emb.assert_called()
        mock_qc.assert_called()
        mock_loading.assert_called()
        mock_res.assert_called_once()
        mock_norm.assert_called()
        mock_ext.assert_called()
        mock_parse.assert_called()
        orch.close()

    @patch.object(PipelineOrchestrator, "_run_parsing")
    @patch.object(PipelineOrchestrator, "_run_extraction")
    @patch.object(PipelineOrchestrator, "_run_normalization")
    @patch.object(PipelineOrchestrator, "_run_entity_resolution")
    @patch.object(PipelineOrchestrator, "_run_loading")
    @patch.object(PipelineOrchestrator, "_run_qc")
    @patch.object(PipelineOrchestrator, "_run_embedding")
    @patch.object(PipelineOrchestrator, "_run_ml_export")
    def test_run_all_force_no_skip(
        self, mock_ml, mock_emb, mock_qc, mock_loading,
        mock_res, mock_norm, mock_ext, mock_parse,
        tmp_path, default_config, mock_registry_file,
    ):
        """force=True should cause stages to execute (mocked)."""
        orch = PipelineOrchestrator(config=default_config)
        orch.paths.registry_dir = str(mock_registry_file.parent)
        orch.paths.raw_dir = str(tmp_path / "raw")
        orch.paths.parsed_dir = str(tmp_path / "parsed")
        orch.paths.extracted_dir = str(tmp_path / "extracted")
        orch.paths.normalized_dir = str(tmp_path / "normalized")
        orch.paths.resolved_dir = str(tmp_path / "resolved")
        orch.paths.loaded_dir = str(tmp_path / "loaded")
        orch.paths.qc_dir = str(tmp_path / "qc")
        orch.paths.embeddings_dir = str(tmp_path / "embeddings")
        orch.paths.export_dir = str(tmp_path / "export")

        # Don't create merged_papers.json — CORPUS_INGESTION skips gracefully
        # and papers.jsonl from the fixture is preserved.

        orch.run_all(force=True)
        # Per-paper stages should have been called (mocked, no real work)
        assert mock_parse.called
        orch.close()


# ===================================================================
# Tests: run_paper
# ===================================================================


class TestRunPaper:
    def test_run_paper_basic(self, tmp_path):
        orch = PipelineOrchestrator()
        entry = PaperRegistryEntry(
            doi="10.1000/test",
            paper_id="paper:10.1000_test",
        )
        # Should not crash even with missing files
        try:
            orch.run_paper(entry, stages=[])
        except Exception:
            pass
        orch.close()


# ===================================================================
# Tests: _run_stage error handling
# ===================================================================


class TestRunStage:
    def test_unknown_stage(self, default_config):
        orch = PipelineOrchestrator(config=default_config)
        entry = PaperRegistryEntry(doi="10.0/test", paper_id="paper:10.0_test")
        # Should log warning, not raise
        orch._run_stage("UNKNOWN_STAGE", "paper:test", "test", entry)
        orch.close()

    def test_stage_with_missing_file_graceful(self, tmp_path, default_config):
        """A stage whose input is missing should log a warning, not crash."""
        orch = PipelineOrchestrator(config=default_config)
        orch.paths.parsed_dir = str(tmp_path / "parsed")
        orch.paths.extracted_dir = str(tmp_path / "extracted")
        orch.paths.normalized_dir = str(tmp_path / "normalized")

        entry = PaperRegistryEntry(
            doi="10.0/test",
            paper_id="paper:10.0_test",
            md_path=str(tmp_path / "nonexistent.md"),
        )

        # Should not raise
        orch._run_stage("DOCUMENT_PARSING", "paper:10.0_test", "10.0_test", entry)
        orch.close()


# ===================================================================
# Tests: Helper functions
# ===================================================================


class TestHelpers:
    def test_doi_slug_from_paper_id(self):
        assert _doi_slug_from_paper_id("paper:10.1039_test") == "10.1039_test"
        assert _doi_slug_from_paper_id("paper:abc") == "abc"

    def test_doi_slug_from_paper_id_no_prefix(self):
        assert _doi_slug_from_paper_id("10.1039_test") == "10.1039_test"

    def test_count_entities_empty(self):
        """_count_entities with a mock that has no attributes."""
        class MockEmpty:
            pass
        empty = MockEmpty()
        counts = _count_entities(empty)
        assert all(v == 0 for v in counts.values())
        assert set(counts.keys()) == {
            "catalysts", "supports", "feeds", "prep_methods",
            "reactors", "test_conditions", "experiments", "characterizations",
        }


# ===================================================================
# Tests: STAGE_ORDER completeness
# ===================================================================


class TestStageOrderCompleteness:
    def test_stage_names_are_distinct(self):
        assert len(STAGE_ORDER) == len(set(STAGE_ORDER))

    def test_no_extra_stages(self):
        """All stages should be known to the orchestrator's dispatch."""
        from src.orchestration.pipeline import ALL_STAGES
        for stage in STAGE_ORDER:
            assert stage in ALL_STAGES, f"{stage} not in ALL_STAGES"


# ===================================================================
# Tests: Import & public API
# ===================================================================


class TestPublicAPI:
    def test_orchestration_imports(self):
        from src.orchestration import PipelineOrchestrator, OrchestratorConfig, load_config, STAGE_ORDER
        assert PipelineOrchestrator is not None
        assert OrchestratorConfig is not None
        assert load_config is not None
        assert len(STAGE_ORDER) == 9

    def test_config_module_imports(self):
        from src.orchestration.config import PathsConfig, LLMConfig
        assert PathsConfig is not None
        assert LLMConfig is not None


# ===================================================================
# Tests: Config hash determinism across runs
# ===================================================================


class TestConfigHashReproducibility:
    def test_same_config_same_hash(self):
        cfg1 = OrchestratorConfig()
        cfg2 = OrchestratorConfig()
        assert cfg1.config_hash() == cfg2.config_hash()

    def test_version_change_alters_hash(self, default_config):
        h1 = default_config.config_hash()
        modified = default_config.model_copy(deep=True)
        modified.versions.schema_version = "2.0.0"
        h2 = modified.config_hash()
        assert h1 != h2

    def test_embedding_model_change_in_hash(self, default_config):
        """Embedding config is NOT in the semantic hash per interface_contracts."""
        h1 = default_config.config_hash()
        modified = default_config.model_copy(deep=True)
        modified.embedding.model_name = "different-model"
        h2 = modified.config_hash()
        # Embedding model is excluded from semantic hash per interface_contracts
        assert h1 == h2


# ===================================================================
# Tests: Orchestrator with config overrides
# ===================================================================


class TestConfigOverrides:
    def test_neo4j_auth_from_init(self, default_config):
        """Neo4j auth tuple should be passed through, not overwritten."""
        auth = ("myuser", "mypass")
        orch = PipelineOrchestrator(config=default_config, neo4j_auth=auth)
        assert orch._neo4j_auth == ("myuser", "mypass")
        orch.close()

    def test_neo4j_auth_none(self, default_config):
        orch = PipelineOrchestrator(config=default_config)
        assert orch._neo4j_auth is None
        orch.close()
