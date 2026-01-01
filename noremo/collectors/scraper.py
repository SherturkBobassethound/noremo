"""Web scraper collector for news websites."""

import re
from datetime import datetime
from typing import AsyncIterator, Optional
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from noremo.collectors.base import BaseCollector, CollectedArticle
from noremo.processor.extractor import extract_article_content


class WebScraperCollector(BaseCollector):
    """Collector that scrapes news websites directly."""

    # Common patterns for article links
    ARTICLE_PATTERNS = [
        r"/\d{4}/\d{2}/\d{2}/",  # Date-based URLs
        r"/article/",
        r"/story/",
        r"/news/",
        r"/post/",
        r"\.html$",
        r"\.htm$",
    ]

    # Patterns to exclude
    EXCLUDE_PATTERNS = [
        r"/tag/",
        r"/category/",
        r"/author/",
        r"/page/\d+",
        r"/search",
        r"/login",
        r"/register",
        r"/subscribe",
        r"#",
        r"\?",
    ]

    def __init__(self, source_url: str, config: Optional[dict] = None):
        """Initialize the web scraper collector.

        Args:
            source_url: URL of the news page to scrape
            config: Configuration including:
                - article_selector: CSS selector for article links
                - title_selector: CSS selector for titles
                - content_selector: CSS selector for content
                - max_articles: Maximum articles to collect per scan
                - include_patterns: Additional regex patterns for article URLs
                - exclude_patterns: Additional regex patterns to exclude
        """
        super().__init__(source_url, config)

        # Custom patterns from config
        if config:
            if "include_patterns" in config:
                self.ARTICLE_PATTERNS.extend(config["include_patterns"])
            if "exclude_patterns" in config:
                self.EXCLUDE_PATTERNS.extend(config["exclude_patterns"])

    async def collect(self) -> AsyncIterator[CollectedArticle]:
        """Collect articles by scraping the news website.

        Yields:
            CollectedArticle for each article found
        """
        status, content, headers = await self.fetch_url(self.source_url)

        if status != 200:
            return

        soup = BeautifulSoup(content, "lxml")
        base_url = self.source_url
        parsed_base = urlparse(base_url)

        # Find article links
        article_links = await self._find_article_links(soup, base_url)

        # Limit number of articles
        max_articles = self.config.get("max_articles", 50)
        article_links = list(article_links)[:max_articles]

        # Collect each article
        for url in article_links:
            article = await self._collect_article(url)
            if article:
                yield article

    async def _find_article_links(self, soup: BeautifulSoup, base_url: str) -> set[str]:
        """Find all article links on the page.

        Args:
            soup: BeautifulSoup object of the page
            base_url: Base URL for resolving relative links

        Returns:
            Set of article URLs
        """
        article_links = set()
        parsed_base = urlparse(base_url)

        # Use custom selector if provided
        link_selector = self.config.get("article_selector", "a[href]")

        for link in soup.select(link_selector):
            href = link.get("href")
            if not href:
                continue

            # Resolve relative URLs
            full_url = urljoin(base_url, href)
            parsed_url = urlparse(full_url)

            # Only keep links to the same domain
            if parsed_url.netloc != parsed_base.netloc:
                continue

            # Check exclude patterns
            if any(re.search(pattern, full_url) for pattern in self.EXCLUDE_PATTERNS):
                continue

            # Check if it looks like an article
            if any(re.search(pattern, full_url) for pattern in self.ARTICLE_PATTERNS):
                article_links.add(full_url)
                continue

            # Also include if the link has article-like text
            link_text = link.get_text(strip=True)
            if len(link_text) > 30:  # Likely a headline
                article_links.add(full_url)

        return article_links

    async def _collect_article(self, url: str) -> Optional[CollectedArticle]:
        """Collect a single article.

        Args:
            url: URL of the article

        Returns:
            CollectedArticle or None if extraction fails
        """
        try:
            extracted = await extract_article_content(url, session=self.session)
            if not extracted:
                return None

            return CollectedArticle(
                url=url,
                title=extracted.get("title", "Untitled"),
                content=extracted.get("content", ""),
                author=extracted.get("author"),
                published_at=extracted.get("published_at"),
                source_url=self.source_url,
                metadata={
                    "top_image": extracted.get("top_image"),
                    "keywords": extracted.get("keywords", []),
                },
            )
        except Exception:
            return None
