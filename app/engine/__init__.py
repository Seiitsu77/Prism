"""Boundary between the API and whichever recommendation engine is configured."""
from app.engine.adapter import EngineAdapter, RecommendFn, load_engine

__all__ = ["EngineAdapter", "RecommendFn", "load_engine"]
