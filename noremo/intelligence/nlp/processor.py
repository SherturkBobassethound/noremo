"""NLP processing pipeline orchestrator."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from noremo.db.models import Article, SuppressedNews
from noremo.intelligence.nlp.entities import EntityExtractionResult, EntityExtractor
from noremo.intelligence.nlp.sentiment import SentimentAnalyzer, SentimentResult


@dataclass
class NLPAnalysisResult:
    """Combined result of NLP analysis."""

    article_id: int
    entities: EntityExtractionResult
    sentiment: SentimentResult
    analyzed_at: datetime


class NLPProcessor:
    """Orchestrates NLP analysis pipeline."""

    def __init__(self, session: Optional[AsyncSession] = None):
        self.session = session
        self._entity_extractor: Optional[EntityExtractor] = None
        self._sentiment_analyzer: Optional[SentimentAnalyzer] = None

    @property
    def entity_extractor(self) -> EntityExtractor:
        """Lazy load entity extractor."""
        if self._entity_extractor is None:
            self._entity_extractor = EntityExtractor()
        return self._entity_extractor

    @property
    def sentiment_analyzer(self) -> SentimentAnalyzer:
        """Lazy load sentiment analyzer."""
        if self._sentiment_analyzer is None:
            self._sentiment_analyzer = SentimentAnalyzer()
        return self._sentiment_analyzer

    def analyze_text(
        self,
        title: str,
        content: str,
    ) -> tuple[EntityExtractionResult, SentimentResult]:
        """Analyze text for entities and sentiment.

        Args:
            title: Article title
            content: Article content

        Returns:
            Tuple of (entities, sentiment)
        """
        entities = self.entity_extractor.extract_from_article(title, content)
        sentiment = self.sentiment_analyzer.analyze_article(title, content)

        return entities, sentiment

    async def analyze_article(self, article: Article) -> NLPAnalysisResult:
        """Perform NLP analysis on an article.

        Args:
            article: The article to analyze

        Returns:
            NLPAnalysisResult with entities and sentiment
        """
        # Get content from latest snapshot
        content = ""
        if article.snapshots:
            content = article.snapshots[0].content

        if not content:
            content = article.excerpt or ""

        entities, sentiment = self.analyze_text(article.title, content)

        return NLPAnalysisResult(
            article_id=article.id,
            entities=entities,
            sentiment=sentiment,
            analyzed_at=datetime.now(timezone.utc),
        )

    async def save_analysis(self, result: NLPAnalysisResult) -> SuppressedNews:
        """Save NLP analysis to database.

        Args:
            result: The analysis result to save

        Returns:
            Updated SuppressedNews record
        """
        if not self.session:
            raise RuntimeError("Session required to save analysis")

        # Get or create SuppressedNews record
        stmt = select(SuppressedNews).where(
            SuppressedNews.article_id == result.article_id
        )
        existing = await self.session.execute(stmt)
        record = existing.scalar_one_or_none()

        if record:
            # Update existing record
            record.entities = result.entities.to_dict()
            record.sentiment_score = result.sentiment.polarity
            record.sentiment_label = result.sentiment.label
        else:
            # Create new record
            record = SuppressedNews(
                article_id=result.article_id,
                entities=result.entities.to_dict(),
                sentiment_score=result.sentiment.polarity,
                sentiment_label=result.sentiment.label,
            )
            self.session.add(record)

        return record

    async def analyze_batch(
        self,
        articles: list[Article],
        save: bool = True,
    ) -> list[NLPAnalysisResult]:
        """Analyze multiple articles.

        Args:
            articles: List of articles to analyze
            save: Whether to save results to database

        Returns:
            List of analysis results
        """
        results = []

        for article in articles:
            result = await self.analyze_article(article)
            results.append(result)

            if save and self.session:
                await self.save_analysis(result)

        if save and self.session:
            await self.session.commit()

        return results

    def get_key_entities(
        self,
        entities: EntityExtractionResult,
        max_each: int = 5,
    ) -> dict:
        """Get the most important entities.

        Args:
            entities: Extraction result
            max_each: Maximum entities per category

        Returns:
            Dict with top entities per category
        """
        return {
            "persons": entities.persons[:max_each],
            "organizations": entities.organizations[:max_each],
            "locations": entities.locations[:max_each],
        }
