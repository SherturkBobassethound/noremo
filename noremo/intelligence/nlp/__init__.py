"""NLP analysis module for entity extraction and sentiment analysis."""

def __getattr__(name):
    if name == "NLPProcessor":
        from noremo.intelligence.nlp.processor import NLPProcessor
        return NLPProcessor
    elif name == "EntityExtractor":
        from noremo.intelligence.nlp.entities import EntityExtractor
        return EntityExtractor
    elif name == "SentimentAnalyzer":
        from noremo.intelligence.nlp.sentiment import SentimentAnalyzer
        return SentimentAnalyzer
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = ["NLPProcessor", "EntityExtractor", "SentimentAnalyzer"]
