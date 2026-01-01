"""Suppressed news detection and legitimacy analysis."""

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from noremo.db.models import (
    Article,
    Snapshot,
    Source,
    SuppressedNews,
    SuppressionIndicator,
)
from noremo.processor.hasher import normalize_content


# Known credible mainstream sources (domain patterns)
MAINSTREAM_SOURCES = {
    "reuters.com", "apnews.com", "bbc.com", "bbc.co.uk",
    "nytimes.com", "washingtonpost.com", "theguardian.com",
    "wsj.com", "ft.com", "economist.com", "npr.org",
    "cnn.com", "abcnews.go.com", "cbsnews.com", "nbcnews.com",
    "usatoday.com", "latimes.com", "chicagotribune.com",
    "bloomberg.com", "politico.com", "thehill.com",
}

# Wire services that are typically picked up
WIRE_SERVICES = {"reuters.com", "apnews.com", "afp.com", "upi.com"}

# Patterns indicating sensationalist/clickbait content
SENSATIONALIST_PATTERNS = [
    r"\b(shocking|bombshell|breaking|exclusive|urgent)\b",
    r"\b(you won't believe|what happens next|they don't want you to know)\b",
    r"!{2,}",  # Multiple exclamation marks
    r"\b(exposed|revealed|leaked|secret)\b(?!.*official)",
    r"\b(deep state|globalist|elites? hiding)\b",
    r"\b(mainstream media won't|msm ignoring)\b",
]

# Patterns indicating quality journalism
QUALITY_INDICATORS = [
    r"according to (documents?|records?|officials?|sources?)",
    r"(obtained by|reviewed by|confirmed by)",
    r"(spokesperson|representative|official) (said|stated|confirmed)",
    r"\b(court (records?|documents?|filings?))\b",
    r"\b(freedom of information|foia)\b",
    r"reached for comment",
    r"declined to comment",
]

# Verifiability patterns
VERIFIABLE_PATTERNS = [
    r"\b(according to|citing|per|based on)\b",
    r"\b(documents?|records?|filings?|reports?)\b.*\b(show|reveal|indicate)\b",
    r"\b(official|spokesperson|representative)\b",
    r"(said|stated|confirmed|told|reported)",
    r"\b(study|research|investigation|inquiry)\b",
]


@dataclass
class SuppressionAnalysisResult:
    """Result of suppression analysis for an article."""

    article_id: int
    article_url: str
    article_title: str
    source_name: str
    analyzed_at: datetime

    # Detection results
    indicators: list[str] = field(default_factory=list)
    source_count: int = 1
    coverage_breadth_score: float = 0.0
    is_potentially_suppressed: bool = False

    # Legitimacy components (0.0 - 1.0)
    source_credibility_score: float = 0.5
    corroboration_score: float = 0.0
    content_quality_score: float = 0.5
    verifiability_score: float = 0.5
    consistency_score: float = 0.5

    # Final scores (1-10)
    legitimacy_rating: int = 5
    suppression_likelihood: int = 1

    # Analysis notes
    notes: str = ""
    keywords: list[str] = field(default_factory=list)


class SuppressionAnalyzer:
    """Analyzes articles for potential suppression and evaluates legitimacy."""

    # Weights for legitimacy score calculation
    WEIGHTS = {
        "source_credibility": 0.25,
        "corroboration": 0.30,
        "content_quality": 0.20,
        "verifiability": 0.15,
        "consistency": 0.10,
    }

    # Thresholds
    LOW_COVERAGE_THRESHOLD = 2  # Stories on <= this many sources are flagged
    COVERAGE_DROP_RATIO = 0.5  # >50% drop in coverage = suspicious
    MIN_KEYWORDS_FOR_MATCHING = 3

    def __init__(self, session: AsyncSession):
        """Initialize the analyzer.

        Args:
            session: Database session
        """
        self.session = session

    async def analyze_article(self, article: Article) -> SuppressionAnalysisResult:
        """Analyze a single article for suppression indicators and legitimacy.

        Args:
            article: Article to analyze

        Returns:
            SuppressionAnalysisResult with full analysis
        """
        now = datetime.now(timezone.utc)
        source_name = article.source.name if article.source else "Unknown"
        source_url = article.source.url if article.source else ""

        # Get article content from latest snapshot
        content = await self._get_article_content(article.id)

        # Extract keywords for cross-referencing
        keywords = self._extract_keywords(article.title, content)

        # Initialize result
        result = SuppressionAnalysisResult(
            article_id=article.id,
            article_url=article.url,
            article_title=article.title,
            source_name=source_name,
            analyzed_at=now,
            keywords=keywords,
        )

        # 1. Analyze coverage breadth
        await self._analyze_coverage(result, article, keywords)

        # 2. Check for coverage drop patterns
        await self._check_coverage_patterns(result, article)

        # 3. Analyze source credibility
        self._analyze_source_credibility(result, source_url, article.url)

        # 4. Analyze content quality
        self._analyze_content_quality(result, article.title, content)

        # 5. Analyze verifiability
        self._analyze_verifiability(result, content)

        # 6. Check consistency
        self._analyze_consistency(result, article.title, content)

        # 7. Look for corroboration
        await self._analyze_corroboration(result, keywords)

        # 8. Calculate final scores
        self._calculate_final_scores(result)

        # 9. Generate analysis notes
        self._generate_notes(result)

        return result

    async def _get_article_content(self, article_id: int) -> str:
        """Get the content from the latest snapshot."""
        stmt = (
            select(Snapshot.content)
            .where(Snapshot.article_id == article_id)
            .order_by(Snapshot.captured_at.desc())
            .limit(1)
        )
        res = await self.session.execute(stmt)
        content = res.scalar_one_or_none()
        return content or ""

    def _extract_keywords(self, title: str, content: str) -> list[str]:
        """Extract significant keywords from title and content."""
        # Combine and normalize
        text = normalize_content(f"{title} {content[:2000]}")

        # Remove common stop words
        stop_words = {
            "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
            "of", "with", "by", "from", "as", "is", "was", "are", "were", "been",
            "be", "have", "has", "had", "do", "does", "did", "will", "would",
            "could", "should", "may", "might", "must", "shall", "can", "need",
            "this", "that", "these", "those", "it", "its", "they", "them",
            "he", "she", "his", "her", "we", "our", "you", "your", "i", "my",
            "said", "says", "say", "told", "according", "also", "more", "new",
            "just", "now", "than", "into", "out", "up", "down", "over", "after",
            "before", "between", "through", "during", "about", "against", "all",
            "each", "every", "both", "few", "most", "other", "some", "such", "no",
            "not", "only", "own", "same", "so", "very", "just", "first", "last",
            "one", "two", "three", "year", "years", "day", "days", "time", "people",
        }

        words = text.split()
        # Filter: length >= 4, not in stop words, alphanumeric
        keywords = [
            w for w in words
            if len(w) >= 4
            and w not in stop_words
            and w.isalnum()
        ]

        # Count frequency and return top keywords
        freq = {}
        for w in keywords:
            freq[w] = freq.get(w, 0) + 1

        sorted_keywords = sorted(freq.items(), key=lambda x: x[1], reverse=True)
        return [k for k, _ in sorted_keywords[:20]]

    async def _analyze_coverage(
        self,
        result: SuppressionAnalysisResult,
        article: Article,
        keywords: list[str],
    ) -> None:
        """Analyze how widely this story is covered."""
        if len(keywords) < self.MIN_KEYWORDS_FOR_MATCHING:
            return

        # Find articles with similar keywords
        # Use top 5 keywords for matching
        top_keywords = keywords[:5]

        # Search for articles with matching keywords in title
        matching_count = 0
        unique_sources = set()

        for keyword in top_keywords:
            stmt = (
                select(Article)
                .where(Article.title.ilike(f"%{keyword}%"))
                .where(Article.id != article.id)
                .limit(50)
            )
            res = await self.session.execute(stmt)
            matches = res.scalars().all()

            for match in matches:
                # Count if multiple keywords match
                title_lower = match.title.lower()
                matching_keywords = sum(1 for kw in top_keywords if kw in title_lower)
                if matching_keywords >= 2:
                    matching_count += 1
                    if match.source_id:
                        unique_sources.add(match.source_id)

        result.source_count = len(unique_sources) + 1  # +1 for original source

        # Calculate coverage breadth (0-1 scale)
        # More sources = higher score
        total_sources_result = await self.session.execute(
            select(func.count()).select_from(Source).where(Source.active == True)
        )
        total_sources = total_sources_result.scalar() or 1

        result.coverage_breadth_score = min(1.0, result.source_count / max(total_sources * 0.3, 1))

        # Check for low coverage
        if result.source_count <= self.LOW_COVERAGE_THRESHOLD:
            result.indicators.append(SuppressionIndicator.LOW_COVERAGE.value)
            result.is_potentially_suppressed = True

    async def _check_coverage_patterns(
        self,
        result: SuppressionAnalysisResult,
        article: Article,
    ) -> None:
        """Check for suspicious coverage patterns."""
        # Check if article was published on weekend (low attention period)
        if article.published_at:
            weekday = article.published_at.weekday()
            if weekday >= 5:  # Saturday or Sunday
                result.indicators.append(SuppressionIndicator.WEEKEND_RELEASE.value)

        # Check for no follow-up on significant stories
        # (Would need external data to fully implement - placeholder logic)
        if article.check_count > 5 and result.source_count == 1:
            result.indicators.append(SuppressionIndicator.NO_FOLLOWUP.value)
            result.is_potentially_suppressed = True

    def _analyze_source_credibility(
        self,
        result: SuppressionAnalysisResult,
        source_url: str,
        article_url: str,
    ) -> None:
        """Analyze the credibility of the source."""
        score = 0.5  # Default neutral

        # Extract domain
        try:
            parsed = urlparse(article_url)
            domain = parsed.netloc.lower().replace("www.", "")
        except Exception:
            domain = ""

        # Check if mainstream
        if any(ms in domain for ms in MAINSTREAM_SOURCES):
            score = 0.85

        # Check if wire service
        if any(ws in domain for ws in WIRE_SERVICES):
            score = 0.95

        # Check for suspicious TLD patterns
        suspicious_tlds = [".xyz", ".top", ".click", ".info", ".biz"]
        if any(domain.endswith(tld) for tld in suspicious_tlds):
            score = max(0.2, score - 0.3)

        # Check for news-like but suspicious domains
        if re.search(r"(news|times|post|journal)\d+\.", domain):
            score = max(0.2, score - 0.2)

        result.source_credibility_score = score

        # Flag if only on alternative/independent sources
        if score < 0.5:
            result.indicators.append(SuppressionIndicator.SOURCE_ISOLATION.value)

    def _analyze_content_quality(
        self,
        result: SuppressionAnalysisResult,
        title: str,
        content: str,
    ) -> None:
        """Analyze content quality indicators."""
        combined = f"{title} {content}".lower()

        # Check for sensationalist patterns (negative)
        sensationalist_count = sum(
            1 for pattern in SENSATIONALIST_PATTERNS
            if re.search(pattern, combined, re.IGNORECASE)
        )

        # Check for quality journalism patterns (positive)
        quality_count = sum(
            1 for pattern in QUALITY_INDICATORS
            if re.search(pattern, combined, re.IGNORECASE)
        )

        # Calculate score
        # Start at 0.5, adjust based on patterns
        score = 0.5
        score -= sensationalist_count * 0.1  # Penalize sensationalism
        score += quality_count * 0.08  # Reward quality indicators

        # Clamp to 0-1
        result.content_quality_score = max(0.0, min(1.0, score))

    def _analyze_verifiability(
        self,
        result: SuppressionAnalysisResult,
        content: str,
    ) -> None:
        """Analyze how verifiable the claims are."""
        if not content:
            result.verifiability_score = 0.3
            return

        content_lower = content.lower()

        # Count verifiable patterns
        verifiable_count = sum(
            1 for pattern in VERIFIABLE_PATTERNS
            if re.search(pattern, content_lower)
        )

        # Check for named sources
        named_sources = len(re.findall(
            r'\b[A-Z][a-z]+ [A-Z][a-z]+,?\s*(said|told|confirmed|stated)',
            content
        ))

        # Check for document references
        doc_refs = len(re.findall(
            r'(document|record|filing|report|study)\b',
            content_lower
        ))

        # Calculate score
        score = 0.3  # Base score
        score += min(0.3, verifiable_count * 0.06)
        score += min(0.2, named_sources * 0.05)
        score += min(0.2, doc_refs * 0.04)

        result.verifiability_score = min(1.0, score)

    def _analyze_consistency(
        self,
        result: SuppressionAnalysisResult,
        title: str,
        content: str,
    ) -> None:
        """Analyze internal consistency of the article."""
        if not content:
            result.consistency_score = 0.5
            return

        score = 0.5

        # Check if title keywords appear in content (basic relevance)
        title_words = set(normalize_content(title).split())
        content_words = set(normalize_content(content[:1000]).split())

        if title_words:
            overlap = len(title_words & content_words) / len(title_words)
            score = 0.3 + (overlap * 0.5)

        # Check for contradictory language patterns (simplified)
        contradiction_patterns = [
            r"however.*but.*although",
            r"(confirmed|true).*later.*(denied|false)",
        ]

        for pattern in contradiction_patterns:
            if re.search(pattern, content.lower()):
                score -= 0.1

        result.consistency_score = max(0.2, min(1.0, score))

    async def _analyze_corroboration(
        self,
        result: SuppressionAnalysisResult,
        keywords: list[str],
    ) -> None:
        """Check for corroborating articles from different sources."""
        if not keywords or len(keywords) < 3:
            result.corroboration_score = 0.0
            return

        # Find corroborating articles
        primary_keyword = keywords[0]
        stmt = (
            select(Article)
            .where(Article.title.ilike(f"%{primary_keyword}%"))
            .where(Article.source_id != None)
            .limit(20)
        )
        res = await self.session.execute(stmt)
        potential_matches = res.scalars().all()

        corroborating_sources = set()

        for match in potential_matches:
            # Check keyword overlap
            match_title_lower = match.title.lower()
            matching = sum(1 for kw in keywords[:5] if kw in match_title_lower)

            if matching >= 2:
                corroborating_sources.add(match.source_id)

        # Score based on corroboration
        if len(corroborating_sources) >= 5:
            result.corroboration_score = 0.9
        elif len(corroborating_sources) >= 3:
            result.corroboration_score = 0.7
        elif len(corroborating_sources) >= 1:
            result.corroboration_score = 0.4
        else:
            result.corroboration_score = 0.1

    def _calculate_final_scores(self, result: SuppressionAnalysisResult) -> None:
        """Calculate final legitimacy and suppression scores."""
        # Calculate weighted legitimacy score (0-1)
        weighted_score = (
            result.source_credibility_score * self.WEIGHTS["source_credibility"]
            + result.corroboration_score * self.WEIGHTS["corroboration"]
            + result.content_quality_score * self.WEIGHTS["content_quality"]
            + result.verifiability_score * self.WEIGHTS["verifiability"]
            + result.consistency_score * self.WEIGHTS["consistency"]
        )

        # Convert to 1-10 scale
        result.legitimacy_rating = max(1, min(10, round(weighted_score * 10)))

        # Calculate suppression likelihood (1-10)
        suppression_score = 0

        # Each indicator adds to suppression likelihood
        indicator_weights = {
            SuppressionIndicator.LOW_COVERAGE.value: 3,
            SuppressionIndicator.COVERAGE_DROP.value: 4,
            SuppressionIndicator.SOURCE_ISOLATION.value: 2,
            SuppressionIndicator.WIRE_IGNORED.value: 4,
            SuppressionIndicator.INTERNATIONAL_ONLY.value: 3,
            SuppressionIndicator.WEEKEND_RELEASE.value: 1,
            SuppressionIndicator.NO_FOLLOWUP.value: 3,
        }

        for indicator in result.indicators:
            suppression_score += indicator_weights.get(indicator, 1)

        # Inversely related to coverage breadth
        suppression_score += int((1 - result.coverage_breadth_score) * 3)

        # High legitimacy + low coverage = more likely suppressed
        if result.legitimacy_rating >= 7 and result.source_count <= 2:
            suppression_score += 2

        result.suppression_likelihood = max(1, min(10, suppression_score))

    def _generate_notes(self, result: SuppressionAnalysisResult) -> None:
        """Generate human-readable analysis notes."""
        notes = []

        # Coverage assessment
        if result.source_count == 1:
            notes.append("Single-source story (no corroboration found)")
        elif result.source_count <= 3:
            notes.append(f"Limited coverage ({result.source_count} sources)")
        else:
            notes.append(f"Good coverage breadth ({result.source_count} sources)")

        # Legitimacy assessment
        if result.legitimacy_rating >= 8:
            notes.append("High legitimacy indicators")
        elif result.legitimacy_rating >= 6:
            notes.append("Moderate legitimacy indicators")
        elif result.legitimacy_rating >= 4:
            notes.append("Mixed legitimacy signals")
        else:
            notes.append("Low legitimacy indicators - treat with caution")

        # Suppression assessment
        if result.suppression_likelihood >= 7:
            notes.append("HIGH suppression likelihood - may warrant investigation")
        elif result.suppression_likelihood >= 5:
            notes.append("Moderate suppression indicators present")
        elif result.suppression_likelihood >= 3:
            notes.append("Some suppression signals detected")

        # Specific indicators
        if SuppressionIndicator.LOW_COVERAGE.value in result.indicators:
            notes.append("Flag: Low mainstream coverage")
        if SuppressionIndicator.WEEKEND_RELEASE.value in result.indicators:
            notes.append("Flag: Weekend/off-hours release")
        if SuppressionIndicator.NO_FOLLOWUP.value in result.indicators:
            notes.append("Flag: No follow-up coverage detected")

        result.notes = "; ".join(notes)

    async def save_analysis(
        self,
        result: SuppressionAnalysisResult,
    ) -> SuppressedNews:
        """Save the analysis result to the database."""
        # Check if analysis already exists
        existing = await self.session.execute(
            select(SuppressedNews).where(SuppressedNews.article_id == result.article_id)
        )
        record = existing.scalar_one_or_none()

        if record:
            # Update existing
            record.analyzed_at = result.analyzed_at
            record.indicators = result.indicators
            record.source_count = result.source_count
            record.coverage_breadth_score = result.coverage_breadth_score
            record.source_credibility_score = result.source_credibility_score
            record.corroboration_score = result.corroboration_score
            record.content_quality_score = result.content_quality_score
            record.verifiability_score = result.verifiability_score
            record.consistency_score = result.consistency_score
            record.legitimacy_rating = result.legitimacy_rating
            record.suppression_likelihood = result.suppression_likelihood
            record.notes = result.notes
            record.keywords = result.keywords
        else:
            # Create new
            record = SuppressedNews(
                article_id=result.article_id,
                analyzed_at=result.analyzed_at,
                indicators=result.indicators,
                source_count=result.source_count,
                coverage_breadth_score=result.coverage_breadth_score,
                source_credibility_score=result.source_credibility_score,
                corroboration_score=result.corroboration_score,
                content_quality_score=result.content_quality_score,
                verifiability_score=result.verifiability_score,
                consistency_score=result.consistency_score,
                legitimacy_rating=result.legitimacy_rating,
                suppression_likelihood=result.suppression_likelihood,
                notes=result.notes,
                keywords=result.keywords,
            )
            self.session.add(record)

        return record

    async def analyze_all_articles(
        self,
        limit: int = 100,
        min_checks: int = 2,
    ) -> list[SuppressionAnalysisResult]:
        """Analyze multiple articles for suppression.

        Args:
            limit: Maximum articles to analyze
            min_checks: Minimum check count for eligibility

        Returns:
            List of analysis results
        """
        # Get articles that have been checked at least min_checks times
        stmt = (
            select(Article)
            .where(Article.check_count >= min_checks)
            .order_by(Article.last_checked_at.desc())
            .limit(limit)
        )
        res = await self.session.execute(stmt)
        articles = res.scalars().all()

        results = []
        for article in articles:
            # Load source relationship
            await self.session.refresh(article, ["source"])
            result = await self.analyze_article(article)
            await self.save_analysis(result)
            results.append(result)

        return results

    async def get_suppressed_candidates(
        self,
        min_suppression_score: int = 5,
        min_legitimacy: int = 5,
        limit: int = 50,
    ) -> list[SuppressedNews]:
        """Get articles that are likely suppressed AND legitimate.

        These are the most interesting cases: stories that appear real
        but aren't getting coverage.

        Args:
            min_suppression_score: Minimum suppression likelihood (1-10)
            min_legitimacy: Minimum legitimacy rating (1-10)
            limit: Maximum results

        Returns:
            List of SuppressedNews records
        """
        stmt = (
            select(SuppressedNews)
            .where(SuppressedNews.suppression_likelihood >= min_suppression_score)
            .where(SuppressedNews.legitimacy_rating >= min_legitimacy)
            .order_by(SuppressedNews.suppression_likelihood.desc())
            .limit(limit)
        )
        res = await self.session.execute(stmt)
        return list(res.scalars().all())
