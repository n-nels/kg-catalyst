"""Pipeline orchestration — config, runner, and stage management.

Public API::

    from src.orchestration import PipelineOrchestrator, OrchestratorConfig, load_config

    orchestrator = PipelineOrchestrator()
    orchestrator.run_all()
"""

from .config import OrchestratorConfig, load_config
from .pipeline import PipelineOrchestrator, STAGE_ORDER

__all__ = [
    "OrchestratorConfig",
    "PipelineOrchestrator",
    "STAGE_ORDER",
    "load_config",
]
