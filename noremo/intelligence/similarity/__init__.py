"""Semantic similarity module for cross-source story correlation."""

def __getattr__(name):
    if name == "StoryCorrelator":
        from noremo.intelligence.similarity.correlator import StoryCorrelator
        return StoryCorrelator
    elif name == "EmbeddingGenerator":
        from noremo.intelligence.similarity.embeddings import EmbeddingGenerator
        return EmbeddingGenerator
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = ["StoryCorrelator", "EmbeddingGenerator"]
