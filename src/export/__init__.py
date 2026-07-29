"""ML_EXPORT — flat feature table from the knowledge graph.

Public API::

    from src.export import ExportEngine, MlExportRow

    engine = ExportEngine(driver)
    rows = engine.export_all()          # list[MlExportRow]
    dicts = engine.export_to_dicts()    # list[dict]
    n = engine.export_csv("table.csv")  # write CSV, return row count
"""

from .engine import ExportEngine
from .models import MlExportRow

__all__ = [
    "ExportEngine",
    "MlExportRow",
]
