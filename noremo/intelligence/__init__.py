"""Intelligence module for Noremo news suppression detection.

This module provides AI-powered analysis capabilities:
- LLM Analysis: Deep article analysis using Ollama (DeepSeek, etc.)
- NLP Pipeline: Entity extraction, sentiment analysis
- Semantic Similarity: Cross-source story correlation
- Alert System: Desktop and webhook notifications

Note: Some features require optional dependencies.
Install with: pip install noremo[intelligence]
"""

# Lazy imports to handle missing optional dependencies
def __getattr__(name):
    if name == "OllamaClient":
        from noremo.intelligence.llm.client import OllamaClient
        return OllamaClient
    elif name == "LLMAnalyzer":
        from noremo.intelligence.llm.analyzer import LLMAnalyzer
        return LLMAnalyzer
    elif name == "NLPProcessor":
        from noremo.intelligence.nlp.processor import NLPProcessor
        return NLPProcessor
    elif name == "StoryCorrelator":
        from noremo.intelligence.similarity.correlator import StoryCorrelator
        return StoryCorrelator
    elif name == "AlertManager":
        from noremo.intelligence.alerts.manager import AlertManager
        return AlertManager
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "OllamaClient",
    "LLMAnalyzer",
    "NLPProcessor",
    "StoryCorrelator",
    "AlertManager",
]
