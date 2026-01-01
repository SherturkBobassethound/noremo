"""Removal detection and analysis."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from noremo.db.models import Article, ArticleStatus, Removal, RemovalType, Snapshot
from noremo.detector.checker import AvailabilityChecker, AvailabilityStatus, CheckResult
from noremo.processor.hasher import compute_content_hash, content_similarity


@dataclass
class RemovalEvent:
    """A detected removal or modification event."""

    article_id: int
    article_url: str
    article_title: str
    source_name: str
    removal_type: RemovalType
    detected_at: datetime
    first_seen_at: datetime
    last_seen_at: datetime
    redirect_url: Optional[str] = None
    similarity_score: Optional[float] = None
    notes: Optional[str] = None


class RemovalAnalyzer:
    """Analyzes check results to detect removals and modifications."""

    # Threshold for considering content as "significantly changed"
    # Lower = more sensitive (0.5 means 50% of words must differ)
    MODIFICATION_THRESHOLD = 0.4

    # Minimum checks before flagging modifications (avoids false positives
    # from RSS summary vs full content differences)
    MIN_CHECKS_FOR_MODIFICATION = 2

    def __init__(self, session: AsyncSession):
        """Initialize the analyzer.

        Args:
            session: Database session
        """
        self.session = session
        self.checker = AvailabilityChecker()

    async def close(self) -> None:
        """Clean up resources."""
        await self.checker.close()

    async def check_article(self, article: Article) -> Optional[RemovalEvent]:
        """Check a single article for removal or modification.

        Args:
            article: Article to check

        Returns:
            RemovalEvent if removal/modification detected, None otherwise
        """
        # Get the original content hash
        result = await self.checker.check_url(article.url, article.content_hash)

        # Update article check metadata
        article.last_checked_at = result.checked_at
        article.check_count += 1

        # Analyze the result
        event = await self._analyze_result(article, result)

        if event:
            # Update article status
            article.status = self._get_article_status(event.removal_type)
            article.fail_count += 1

            # Create removal record
            await self._create_removal_record(article, result, event)

        return event

    async def check_articles(
        self,
        articles: list[Article],
    ) -> list[RemovalEvent]:
        """Check multiple articles for removal.

        Args:
            articles: List of articles to check

        Returns:
            List of detected removal events
        """
        events = []

        # Build URL to hash mapping
        url_hashes = {a.url: a.content_hash for a in articles}
        urls = list(url_hashes.keys())

        # Check all URLs
        results = await self.checker.check_urls(urls, url_hashes)

        # Create URL to result mapping
        result_map = {r.url: r for r in results}

        # Analyze each article
        for article in articles:
            result = result_map.get(article.url)
            if not result:
                continue

            article.last_checked_at = result.checked_at
            article.check_count += 1

            event = await self._analyze_result(article, result)

            if event:
                article.status = self._get_article_status(event.removal_type)
                article.fail_count += 1
                await self._create_removal_record(article, result, event)
                events.append(event)

        return events

    async def _analyze_result(
        self,
        article: Article,
        result: CheckResult,
    ) -> Optional[RemovalEvent]:
        """Analyze a check result to determine if removal occurred.

        Args:
            article: The article being checked
            result: The check result

        Returns:
            RemovalEvent if removal detected, None otherwise
        """
        now = datetime.now(timezone.utc)
        source_name = article.source.name if article.source else "Unknown"

        # HTTP 404 - Page not found
        if result.status == AvailabilityStatus.NOT_FOUND:
            return RemovalEvent(
                article_id=article.id,
                article_url=article.url,
                article_title=article.title,
                source_name=source_name,
                removal_type=RemovalType.HTTP_404,
                detected_at=now,
                first_seen_at=article.first_seen_at,
                last_seen_at=article.last_seen_at,
                notes=f"HTTP 404 - Page not found",
            )

        # HTTP 410 - Gone
        if result.status == AvailabilityStatus.GONE:
            return RemovalEvent(
                article_id=article.id,
                article_url=article.url,
                article_title=article.title,
                source_name=source_name,
                removal_type=RemovalType.HTTP_410,
                detected_at=now,
                first_seen_at=article.first_seen_at,
                last_seen_at=article.last_seen_at,
                notes="HTTP 410 - Content explicitly removed",
            )

        # Redirect to different domain
        if result.status == AvailabilityStatus.REDIRECTED:
            return RemovalEvent(
                article_id=article.id,
                article_url=article.url,
                article_title=article.title,
                source_name=source_name,
                removal_type=RemovalType.REDIRECT,
                detected_at=now,
                first_seen_at=article.first_seen_at,
                last_seen_at=article.last_seen_at,
                redirect_url=result.redirect_url,
                notes=f"Redirected to: {result.redirect_url}",
            )

        # Content removed (page exists but article content gone)
        if result.status == AvailabilityStatus.CONTENT_REMOVED:
            return RemovalEvent(
                article_id=article.id,
                article_url=article.url,
                article_title=article.title,
                source_name=source_name,
                removal_type=RemovalType.CONTENT_GONE,
                detected_at=now,
                first_seen_at=article.first_seen_at,
                last_seen_at=article.last_seen_at,
                notes="Page exists but article content is missing",
            )

        # Content changed significantly
        if result.status == AvailabilityStatus.CONTENT_CHANGED:
            # On first check, update the hash to full content (RSS summaries differ)
            # Only flag modifications on subsequent checks
            if article.check_count < self.MIN_CHECKS_FOR_MODIFICATION:
                # Update article hash to the full content hash
                if result.content_hash:
                    article.content_hash = result.content_hash
                    article.last_seen_at = now

                    # Save a new snapshot with full content
                    if result.content:
                        from noremo.db.models import Snapshot
                        snapshot = Snapshot(
                            article_id=article.id,
                            title=result.title or article.title,
                            content=result.content,
                            content_hash=result.content_hash,
                            http_status=result.http_status or 200,
                        )
                        self.session.add(snapshot)
                return None

            # Get last snapshot for comparison
            last_snapshot = await self._get_last_snapshot(article.id)

            if last_snapshot and result.content:
                similarity = content_similarity(
                    last_snapshot.content_hash,
                    last_snapshot.content,
                    result.content_hash,
                    result.content,
                )

                if similarity < self.MODIFICATION_THRESHOLD:
                    return RemovalEvent(
                        article_id=article.id,
                        article_url=article.url,
                        article_title=article.title,
                        source_name=source_name,
                        removal_type=RemovalType.MODIFIED,
                        detected_at=now,
                        first_seen_at=article.first_seen_at,
                        last_seen_at=article.last_seen_at,
                        similarity_score=similarity,
                        notes=f"Content changed significantly (similarity: {similarity:.1%})",
                    )

        return None

    async def _get_last_snapshot(self, article_id: int) -> Optional[Snapshot]:
        """Get the most recent snapshot for an article."""
        result = await self.session.execute(
            select(Snapshot)
            .where(Snapshot.article_id == article_id)
            .order_by(Snapshot.captured_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def _create_removal_record(
        self,
        article: Article,
        result: CheckResult,
        event: RemovalEvent,
    ) -> Removal:
        """Create a removal record in the database."""
        last_snapshot = await self._get_last_snapshot(article.id)

        removal = Removal(
            article_id=article.id,
            detected_at=event.detected_at,
            removal_type=event.removal_type.value,
            last_http_status=result.http_status,
            redirect_url=event.redirect_url,
            last_snapshot_id=last_snapshot.id if last_snapshot else None,
            notes=event.notes,
        )

        self.session.add(removal)
        return removal

    def _get_article_status(self, removal_type: RemovalType) -> str:
        """Map removal type to article status."""
        if removal_type in (RemovalType.HTTP_404, RemovalType.HTTP_410, RemovalType.CONTENT_GONE):
            return ArticleStatus.REMOVED.value
        elif removal_type == RemovalType.REDIRECT:
            return ArticleStatus.REDIRECTED.value
        elif removal_type == RemovalType.MODIFIED:
            return ArticleStatus.MODIFIED.value
        return ArticleStatus.UNKNOWN.value
