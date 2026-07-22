"""ENTITY_RESOLUTION — cross-paper dedup of global-scope nodes."""

from .dedup import ExactDedup, FuzzyDedup
from .registry import EntityRegistry
from .resolve import resolve

__all__ = [
    "EntityRegistry",
    "ExactDedup",
    "FuzzyDedup",
    "resolve",
]
