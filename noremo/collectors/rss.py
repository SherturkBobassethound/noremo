"""RSS/Atom feed collector."""

import asyncio
from datetime import datetime, timezone
from typing import AsyncIterator, Optional
from email.utils import parsedate_to_datetime

import feedparser

from noremo.collectors.base import BaseCollector, CollectedArticle
from noremo.processor.extractor import extract_article_content


class RSSCollector(BaseCollector):
    """Collector for RSS and Atom feeds."""

    async def collect(self) -> AsyncIterator[CollectedArticle]:
        """Collect articles from the RSS/Atom feed.

        Yields:
            CollectedArticle for each entry in the feed
        """
        status, content, headers = await self.fetch_url(self.source_url)

        if status != 200:
            return

        # Parse feed in a thread pool to avoid blocking
        loop = asyncio.get_event_loop()
        feed = await loop.run_in_executor(None, feedparser.parse, content)

        if feed.bozo and not feed.entries:
            # Feed parsing failed completely
            return

        for entry in feed.entries:
            article = await self._parse_entry(entry)
            if article:
                yield article

    async def _parse_entry(self, entry: dict) -> Optional[CollectedArticle]:
        """Parse a feed entry into a CollectedArticle.

        Args:
            entry: A feedparser entry dict

        Returns:
            CollectedArticle or None if parsing fails
        """
        # Get URL
        url = entry.get("link")
        if not url:
            return None

        # Get title
        title = entry.get("title", "Untitled")

        # Get content - try multiple fields
        content = ""
        if "content" in entry and entry.content:
            content = entry.content[0].get("value", "")
        elif "summary" in entry:
            content = entry.get("summary", "")
        elif "description" in entry:
            content = entry.get("description", "")

        # If content is just a summary, try to fetch full article
        if len(content) < 500 and self.config.get("fetch_full_content", True):
            try:
                extracted = await extract_article_content(url, session=self.session)
                if extracted and len(extracted.get("content", "")) > len(content):
                    content = extracted["content"]
                    if not title or title == "Untitled":
                        title = extracted.get("title", title)
            except Exception:
                pass  # Keep the summary if extraction fails

        # Get author
        author = None
        if "author" in entry:
            author = entry.author
        elif "authors" in entry and entry.authors:
            author = entry.authors[0].get("name")

        # Get published date
        published_at = None
        if "published_parsed" in entry and entry.published_parsed:
            try:
                published_at = datetime(*entry.published_parsed[:6], tzinfo=timezone.utc)
            except (TypeError, ValueError):
                pass
        elif "published" in entry:
            try:
                published_at = parsedate_to_datetime(entry.published)
            except (TypeError, ValueError):
                pass
        elif "updated_parsed" in entry and entry.updated_parsed:
            try:
                published_at = datetime(*entry.updated_parsed[:6], tzinfo=timezone.utc)
            except (TypeError, ValueError):
                pass

        return CollectedArticle(
            url=url,
            title=title,
            content=content,
            author=author,
            published_at=published_at,
            source_url=self.source_url,
            metadata={
                "feed_title": entry.get("title"),
                "tags": [tag.term for tag in entry.get("tags", [])],
            },
        )
