"""Base collector interface for all news sources."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import AsyncIterator, Optional

import aiohttp

from noremo.config import settings


@dataclass
class CollectedArticle:
    """An article collected from a news source."""

    url: str
    title: str
    content: str
    author: Optional[str] = None
    published_at: Optional[datetime] = None
    source_url: str = ""
    metadata: dict = field(default_factory=dict)


class BaseCollector(ABC):
    """Abstract base class for news collectors."""

    def __init__(self, source_url: str, config: Optional[dict] = None):
        """Initialize the collector.

        Args:
            source_url: URL of the news source
            config: Optional configuration dictionary
        """
        self.source_url = source_url
        self.config = config or {}
        self._session: Optional[aiohttp.ClientSession] = None

    @property
    def session(self) -> aiohttp.ClientSession:
        """Get or create the aiohttp session."""
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=settings.request_timeout)
            self._session = aiohttp.ClientSession(
                timeout=timeout,
                headers={"User-Agent": settings.user_agent},
            )
        return self._session

    async def close(self) -> None:
        """Close the HTTP session."""
        if self._session and not self._session.closed:
            await self._session.close()

    @abstractmethod
    async def collect(self) -> AsyncIterator[CollectedArticle]:
        """Collect articles from the source.

        Yields:
            CollectedArticle objects for each article found
        """
        pass

    async def fetch_url(self, url: str) -> tuple[int, str, dict]:
        """Fetch a URL and return status, content, and headers.

        Args:
            url: The URL to fetch

        Returns:
            Tuple of (status_code, content, headers_dict)
        """
        try:
            async with self.session.get(url, allow_redirects=True) as response:
                content = await response.text()
                headers = dict(response.headers)
                return response.status, content, headers
        except aiohttp.ClientError as e:
            # Return a synthetic error response
            return 0, str(e), {}

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__}(source_url='{self.source_url}')>"
