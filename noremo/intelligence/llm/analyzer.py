"""LLM-based article analyzer using Ollama."""

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from noremo.config import settings
from noremo.db.models import Article, SuppressedNews
from noremo.intelligence.llm.client import OllamaClient
from noremo.intelligence.llm.prompts import (
    SUPPRESSION_ANALYSIS_PROMPT,
    SUMMARY_PROMPT,
    SYSTEM_PROMPT,
)


@dataclass
class LLMAnalysisResult:
    """Result of LLM analysis on an article."""

    article_id: int
    summary: str
    analysis: dict
    confidence: float
    model: str
    analyzed_at: datetime


class LLMAnalyzer:
    """Analyzer that uses LLM for deep article analysis."""

    def __init__(self, session: AsyncSession, client: Optional[OllamaClient] = None):
        self.session = session
        self.client = client or OllamaClient()

    async def close(self) -> None:
        """Close the LLM client."""
        await self.client.close()

    async def is_available(self) -> bool:
        """Check if the LLM is available."""
        return await self.client.is_available()

    async def analyze_article(
        self,
        article: Article,
        suppressed_news: Optional[SuppressedNews] = None,
    ) -> LLMAnalysisResult:
        """Perform deep LLM analysis on an article.

        Args:
            article: The article to analyze
            suppressed_news: Optional existing suppression analysis data

        Returns:
            LLMAnalysisResult with analysis details
        """
        # Get the latest snapshot content
        content = ""
        if article.snapshots:
            content = article.snapshots[0].content

        # If no content, use excerpt
        if not content:
            content = article.excerpt or article.title

        # Truncate content if too long (LLM context limits)
        max_content_length = 4000
        if len(content) > max_content_length:
            content = content[:max_content_length] + "..."

        # Get suppression data if available
        source_count = 1
        suppression_score = 1
        legitimacy_score = 5
        indicators = []

        if suppressed_news:
            source_count = suppressed_news.source_count
            suppression_score = suppressed_news.suppression_likelihood
            legitimacy_score = suppressed_news.legitimacy_rating
            indicators = suppressed_news.indicators or []

        # Format the analysis prompt
        prompt = SUPPRESSION_ANALYSIS_PROMPT.format(
            title=article.title,
            content=content,
            source_name=article.source.name if article.source else "Unknown",
            source_url=article.url,
            source_count=source_count,
            suppression_score=suppression_score,
            legitimacy_score=legitimacy_score,
            indicators=", ".join(indicators) if indicators else "None detected",
        )

        # Get LLM analysis
        response = await self.client.generate(
            prompt=prompt,
            system=SYSTEM_PROMPT,
        )

        # Parse the response to extract structured data
        analysis = self._parse_analysis(response.response)

        # Get a summary
        summary = await self._get_summary(content)

        return LLMAnalysisResult(
            article_id=article.id,
            summary=summary,
            analysis=analysis,
            confidence=analysis.get("confidence", 0.5),
            model=response.model,
            analyzed_at=datetime.now(timezone.utc),
        )

    async def _get_summary(self, content: str) -> str:
        """Get a brief summary of the article."""
        if len(content) > 3000:
            content = content[:3000] + "..."

        prompt = SUMMARY_PROMPT.format(content=content)
        response = await self.client.generate(prompt=prompt)
        return response.response.strip()

    def _parse_analysis(self, response_text: str) -> dict:
        """Parse the LLM response into structured data."""
        analysis = {
            "raw_response": response_text,
            "newsworthiness": None,
            "coverage_assessment": None,
            "suppression_indicators": [],
            "alternative_explanations": [],
            "confidence": 0.5,
        }

        # Try to extract confidence percentage
        confidence_match = re.search(r"(\d{1,3})%", response_text)
        if confidence_match:
            analysis["confidence"] = int(confidence_match.group(1)) / 100

        # Try to extract newsworthiness rating
        newsworth_match = re.search(
            r"(?:newsworthiness|public interest)[:\s]*(\d+)/10",
            response_text,
            re.IGNORECASE,
        )
        if newsworth_match:
            analysis["newsworthiness"] = int(newsworth_match.group(1))

        # Look for coverage assessment keywords
        response_lower = response_text.lower()
        if "underreport" in response_lower or "low coverage" in response_lower:
            analysis["coverage_assessment"] = "low"
        elif "adequate" in response_lower or "appropriate" in response_lower:
            analysis["coverage_assessment"] = "appropriate"
        elif "extensive" in response_lower or "high coverage" in response_lower:
            analysis["coverage_assessment"] = "high"

        return analysis

    async def save_analysis(
        self,
        result: LLMAnalysisResult,
    ) -> SuppressedNews:
        """Save the LLM analysis to the database.

        Args:
            result: The analysis result to save

        Returns:
            Updated SuppressedNews record
        """
        # Get or create SuppressedNews record
        stmt = select(SuppressedNews).where(
            SuppressedNews.article_id == result.article_id
        )
        existing = await self.session.execute(stmt)
        record = existing.scalar_one_or_none()

        if record:
            # Update existing record
            record.llm_summary = result.summary
            record.llm_analysis = result.analysis
            record.llm_confidence = result.confidence
            record.llm_model = result.model
            record.llm_analyzed_at = result.analyzed_at
        else:
            # Create new record with LLM data
            record = SuppressedNews(
                article_id=result.article_id,
                llm_summary=result.summary,
                llm_analysis=result.analysis,
                llm_confidence=result.confidence,
                llm_model=result.model,
                llm_analyzed_at=result.analyzed_at,
            )
            self.session.add(record)

        return record

    async def analyze_batch(
        self,
        articles: list[Article],
        save: bool = True,
    ) -> list[LLMAnalysisResult]:
        """Analyze multiple articles.

        Args:
            articles: List of articles to analyze
            save: Whether to save results to database

        Returns:
            List of analysis results
        """
        results = []

        for article in articles:
            # Get existing suppression data if available
            stmt = select(SuppressedNews).where(SuppressedNews.article_id == article.id)
            existing = await self.session.execute(stmt)
            suppressed_news = existing.scalar_one_or_none()

            result = await self.analyze_article(article, suppressed_news)
            results.append(result)

            if save:
                await self.save_analysis(result)

        if save:
            await self.session.commit()

        return results
