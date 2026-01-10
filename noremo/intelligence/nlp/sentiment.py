"""Sentiment analysis using TextBlob."""

from dataclasses import dataclass
from typing import Optional


@dataclass
class SentimentResult:
    """Result of sentiment analysis."""

    polarity: float  # -1.0 (negative) to 1.0 (positive)
    subjectivity: float  # 0.0 (objective) to 1.0 (subjective)
    label: str  # positive, negative, neutral

    @classmethod
    def from_polarity(cls, polarity: float, subjectivity: float = 0.5) -> "SentimentResult":
        """Create result from polarity score."""
        if polarity > 0.1:
            label = "positive"
        elif polarity < -0.1:
            label = "negative"
        else:
            label = "neutral"

        return cls(
            polarity=polarity,
            subjectivity=subjectivity,
            label=label,
        )


class SentimentAnalyzer:
    """Analyze sentiment of text using TextBlob."""

    def __init__(self):
        self._textblob = None

    def _load_textblob(self):
        """Lazy load TextBlob."""
        if self._textblob is None:
            from textblob import TextBlob

            self._textblob = TextBlob
        return self._textblob

    def analyze(self, text: str, max_length: int = 50000) -> SentimentResult:
        """Analyze sentiment of text.

        Args:
            text: The text to analyze
            max_length: Maximum text length

        Returns:
            SentimentResult with polarity and subjectivity scores
        """
        TextBlob = self._load_textblob()

        # Truncate if too long
        if len(text) > max_length:
            text = text[:max_length]

        blob = TextBlob(text)
        sentiment = blob.sentiment

        return SentimentResult.from_polarity(
            polarity=sentiment.polarity,
            subjectivity=sentiment.subjectivity,
        )

    def analyze_article(
        self,
        title: str,
        content: str,
        title_weight: float = 0.3,
    ) -> SentimentResult:
        """Analyze sentiment of an article.

        Weights title sentiment higher as it often sets the tone.

        Args:
            title: Article title
            content: Article content
            title_weight: Weight for title sentiment (0-1)

        Returns:
            Combined SentimentResult
        """
        title_sentiment = self.analyze(title)
        content_sentiment = self.analyze(content)

        # Weighted average
        content_weight = 1 - title_weight
        combined_polarity = (
            title_sentiment.polarity * title_weight
            + content_sentiment.polarity * content_weight
        )
        combined_subjectivity = (
            title_sentiment.subjectivity * title_weight
            + content_sentiment.subjectivity * content_weight
        )

        return SentimentResult.from_polarity(
            polarity=combined_polarity,
            subjectivity=combined_subjectivity,
        )

    def is_sensational(self, text: str, threshold: float = 0.6) -> bool:
        """Check if text appears sensationalized.

        High subjectivity with strong polarity indicates sensationalism.
        """
        result = self.analyze(text)
        return result.subjectivity > threshold and abs(result.polarity) > 0.3
