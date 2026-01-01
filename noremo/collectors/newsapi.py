"""NewsAPI.org collector."""

from datetime import datetime, timezone
from typing import AsyncIterator, Optional

from noremo.collectors.base import BaseCollector, CollectedArticle
from noremo.config import settings
from noremo.processor.extractor import extract_article_content


class NewsAPICollector(BaseCollector):
    """Collector for NewsAPI.org."""

    API_BASE = "https://newsapi.org/v2"

    def __init__(self, source_url: str, config: Optional[dict] = None):
        """Initialize NewsAPI collector.

        Args:
            source_url: The NewsAPI endpoint (e.g., "everything" or "top-headlines")
            config: Configuration including:
                - api_key: NewsAPI key (or uses settings)
                - q: Search query
                - sources: Comma-separated source IDs
                - category: News category
                - country: Country code
                - language: Language code
                - page_size: Results per page (max 100)
        """
        super().__init__(source_url, config)
        self.api_key = config.get("api_key") if config else None
        if not self.api_key:
            self.api_key = settings.newsapi_key

    async def collect(self) -> AsyncIterator[CollectedArticle]:
        """Collect articles from NewsAPI.

        Yields:
            CollectedArticle for each article returned by the API
        """
        if not self.api_key:
            return

        # Build API URL
        endpoint = self.source_url if self.source_url in ["everything", "top-headlines"] else "everything"
        url = f"{self.API_BASE}/{endpoint}"

        # Build query parameters
        params = {
            "apiKey": self.api_key,
            "pageSize": self.config.get("page_size", 100),
        }

        # Add optional parameters
        for key in ["q", "sources", "category", "country", "language", "from", "to", "sortBy"]:
            if key in self.config:
                params[key] = self.config[key]

        # Build query string
        query_string = "&".join(f"{k}={v}" for k, v in params.items())
        full_url = f"{url}?{query_string}"

        status, content, headers = await self.fetch_url(full_url)

        if status != 200:
            return

        # Parse JSON response
        import json
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            return

        if data.get("status") != "ok":
            return

        articles = data.get("articles", [])
        for article_data in articles:
            article = await self._parse_article(article_data)
            if article:
                yield article

    async def _parse_article(self, data: dict) -> Optional[CollectedArticle]:
        """Parse a NewsAPI article into a CollectedArticle.

        Args:
            data: NewsAPI article dict

        Returns:
            CollectedArticle or None if parsing fails
        """
        url = data.get("url")
        if not url:
            return None

        title = data.get("title", "Untitled")
        content = data.get("content", "")
        description = data.get("description", "")

        # NewsAPI content is often truncated, try to get full article
        if self.config.get("fetch_full_content", True):
            try:
                extracted = await extract_article_content(url, session=self.session)
                if extracted and extracted.get("content"):
                    content = extracted["content"]
            except Exception:
                pass

        # Fall back to description if no content
        if not content:
            content = description

        # Parse published date
        published_at = None
        if "publishedAt" in data and data["publishedAt"]:
            try:
                # NewsAPI uses ISO format
                date_str = data["publishedAt"].replace("Z", "+00:00")
                published_at = datetime.fromisoformat(date_str)
            except (TypeError, ValueError):
                pass

        # Get author
        author = data.get("author")

        # Get source info
        source_info = data.get("source", {})

        return CollectedArticle(
            url=url,
            title=title,
            content=content,
            author=author,
            published_at=published_at,
            source_url=f"newsapi:{source_info.get('id', 'unknown')}",
            metadata={
                "source_name": source_info.get("name"),
                "source_id": source_info.get("id"),
                "description": description,
                "image_url": data.get("urlToImage"),
            },
        )
