"""URL availability checker with retry logic."""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Optional
from urllib.parse import urlparse

import aiohttp

from noremo.config import settings
from noremo.processor.extractor import extract_article_content
from noremo.processor.hasher import compute_content_hash


class AvailabilityStatus(str, Enum):
    """Status of a URL availability check."""

    AVAILABLE = "available"
    NOT_FOUND = "not_found"  # 404
    GONE = "gone"  # 410
    REDIRECTED = "redirected"
    SERVER_ERROR = "server_error"
    TIMEOUT = "timeout"
    CONNECTION_ERROR = "connection_error"
    CONTENT_CHANGED = "content_changed"
    CONTENT_REMOVED = "content_removed"


@dataclass
class CheckResult:
    """Result of an availability check."""

    url: str
    status: AvailabilityStatus
    http_status: Optional[int]
    checked_at: datetime
    redirect_url: Optional[str] = None
    title: Optional[str] = None
    content: Optional[str] = None
    content_hash: Optional[str] = None
    error_message: Optional[str] = None
    response_time_ms: Optional[int] = None


class AvailabilityChecker:
    """Checks URL availability and content changes."""

    def __init__(self):
        """Initialize the checker."""
        self._session: Optional[aiohttp.ClientSession] = None
        self._semaphore = asyncio.Semaphore(settings.concurrent_requests)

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

    async def check_url(
        self,
        url: str,
        original_hash: Optional[str] = None,
        retries: int = None,
    ) -> CheckResult:
        """Check if a URL is still available and content unchanged.

        Args:
            url: URL to check
            original_hash: Original content hash for comparison
            retries: Number of retries (defaults to settings)

        Returns:
            CheckResult with status and details
        """
        if retries is None:
            retries = settings.max_retries

        async with self._semaphore:
            return await self._check_with_retry(url, original_hash, retries)

    async def _check_with_retry(
        self,
        url: str,
        original_hash: Optional[str],
        retries: int,
    ) -> CheckResult:
        """Check URL with exponential backoff retry."""
        last_error = None

        for attempt in range(retries + 1):
            if attempt > 0:
                # Exponential backoff
                wait_time = 2 ** attempt
                await asyncio.sleep(wait_time)

            try:
                return await self._do_check(url, original_hash)
            except asyncio.TimeoutError:
                last_error = "Request timed out"
            except aiohttp.ClientError as e:
                last_error = str(e)

        # All retries failed
        return CheckResult(
            url=url,
            status=AvailabilityStatus.CONNECTION_ERROR,
            http_status=None,
            checked_at=datetime.now(timezone.utc),
            error_message=last_error,
        )

    async def _do_check(
        self,
        url: str,
        original_hash: Optional[str],
    ) -> CheckResult:
        """Perform the actual URL check."""
        start_time = asyncio.get_event_loop().time()
        checked_at = datetime.now(timezone.utc)

        try:
            async with self.session.get(url, allow_redirects=False) as response:
                elapsed_ms = int((asyncio.get_event_loop().time() - start_time) * 1000)
                http_status = response.status

                # Handle redirects
                if http_status in (301, 302, 303, 307, 308):
                    redirect_url = response.headers.get("Location")
                    if redirect_url:
                        # Check if redirecting to a different domain
                        original_domain = urlparse(url).netloc
                        redirect_domain = urlparse(redirect_url).netloc

                        if redirect_domain and redirect_domain != original_domain:
                            return CheckResult(
                                url=url,
                                status=AvailabilityStatus.REDIRECTED,
                                http_status=http_status,
                                checked_at=checked_at,
                                redirect_url=redirect_url,
                                response_time_ms=elapsed_ms,
                            )

                        # Follow same-domain redirect
                        return await self._do_check(redirect_url, original_hash)

                # Handle 404/410
                if http_status == 404:
                    return CheckResult(
                        url=url,
                        status=AvailabilityStatus.NOT_FOUND,
                        http_status=http_status,
                        checked_at=checked_at,
                        response_time_ms=elapsed_ms,
                    )

                if http_status == 410:
                    return CheckResult(
                        url=url,
                        status=AvailabilityStatus.GONE,
                        http_status=http_status,
                        checked_at=checked_at,
                        response_time_ms=elapsed_ms,
                    )

                # Handle server errors
                if http_status >= 500:
                    return CheckResult(
                        url=url,
                        status=AvailabilityStatus.SERVER_ERROR,
                        http_status=http_status,
                        checked_at=checked_at,
                        response_time_ms=elapsed_ms,
                    )

                # Handle successful response
                if http_status == 200:
                    html = await response.text()

                    # Extract content
                    extracted = await extract_article_content(url, html=html)

                    if not extracted or not extracted.get("content"):
                        return CheckResult(
                            url=url,
                            status=AvailabilityStatus.CONTENT_REMOVED,
                            http_status=http_status,
                            checked_at=checked_at,
                            response_time_ms=elapsed_ms,
                        )

                    content = extracted["content"]
                    title = extracted.get("title", "")
                    content_hash = compute_content_hash(content)

                    # Compare with original hash
                    if original_hash and content_hash != original_hash:
                        return CheckResult(
                            url=url,
                            status=AvailabilityStatus.CONTENT_CHANGED,
                            http_status=http_status,
                            checked_at=checked_at,
                            title=title,
                            content=content,
                            content_hash=content_hash,
                            response_time_ms=elapsed_ms,
                        )

                    return CheckResult(
                        url=url,
                        status=AvailabilityStatus.AVAILABLE,
                        http_status=http_status,
                        checked_at=checked_at,
                        title=title,
                        content=content,
                        content_hash=content_hash,
                        response_time_ms=elapsed_ms,
                    )

                # Other status codes
                return CheckResult(
                    url=url,
                    status=AvailabilityStatus.CONNECTION_ERROR,
                    http_status=http_status,
                    checked_at=checked_at,
                    error_message=f"Unexpected status code: {http_status}",
                    response_time_ms=elapsed_ms,
                )

        except asyncio.TimeoutError:
            return CheckResult(
                url=url,
                status=AvailabilityStatus.TIMEOUT,
                http_status=None,
                checked_at=checked_at,
                error_message="Request timed out",
            )

    async def check_urls(
        self,
        urls: list[str],
        original_hashes: Optional[dict[str, str]] = None,
    ) -> list[CheckResult]:
        """Check multiple URLs concurrently.

        Args:
            urls: List of URLs to check
            original_hashes: Optional dict mapping URL to original content hash

        Returns:
            List of CheckResults
        """
        original_hashes = original_hashes or {}

        tasks = [
            self.check_url(url, original_hashes.get(url))
            for url in urls
        ]

        return await asyncio.gather(*tasks)
