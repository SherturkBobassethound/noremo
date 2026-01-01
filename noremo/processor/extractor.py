"""Article content extraction."""

import asyncio
from datetime import datetime
from typing import Any, Optional

import aiohttp
from bs4 import BeautifulSoup

from noremo.config import settings


async def extract_article_content(
    url: str,
    html: Optional[str] = None,
    session: Optional[aiohttp.ClientSession] = None,
) -> Optional[dict[str, Any]]:
    """Extract article content from a URL or HTML.

    Uses newspaper3k for extraction with fallback to BeautifulSoup.

    Args:
        url: URL of the article
        html: Optional pre-fetched HTML content
        session: Optional aiohttp session to use for fetching

    Returns:
        Dictionary with extracted content or None if extraction fails:
        {
            "title": str,
            "content": str,
            "author": str or None,
            "published_at": datetime or None,
            "top_image": str or None,
            "keywords": list[str],
        }
    """
    try:
        # Import newspaper here to avoid startup cost
        from newspaper import Article, Config

        # Configure newspaper
        config = Config()
        config.browser_user_agent = settings.user_agent
        config.request_timeout = settings.request_timeout
        config.fetch_images = False
        config.memoize_articles = False

        # Create article object
        article = Article(url, config=config)

        # Fetch HTML if not provided
        if html:
            article.set_html(html)
        else:
            # Run download in thread pool
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, article.download)

        # Parse the article
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, article.parse)

        # Try NLP if content was extracted
        if article.text:
            try:
                await loop.run_in_executor(None, article.nlp)
            except Exception:
                pass  # NLP is optional

        return {
            "title": article.title or "",
            "content": article.text or "",
            "author": ", ".join(article.authors) if article.authors else None,
            "published_at": article.publish_date,
            "top_image": article.top_image,
            "keywords": article.keywords or [],
        }

    except Exception as e:
        # Fallback to basic BeautifulSoup extraction
        return await _fallback_extract(url, html, session)


async def _fallback_extract(
    url: str,
    html: Optional[str] = None,
    session: Optional[aiohttp.ClientSession] = None,
) -> Optional[dict[str, Any]]:
    """Fallback extraction using BeautifulSoup.

    Args:
        url: URL of the article
        html: Optional pre-fetched HTML
        session: Optional aiohttp session

    Returns:
        Extracted content dict or None
    """
    try:
        if not html:
            if session:
                async with session.get(url) as response:
                    if response.status != 200:
                        return None
                    html = await response.text()
            else:
                async with aiohttp.ClientSession() as temp_session:
                    async with temp_session.get(url) as response:
                        if response.status != 200:
                            return None
                        html = await response.text()

        soup = BeautifulSoup(html, "lxml")

        # Extract title
        title = ""
        title_tag = soup.find("title")
        if title_tag:
            title = title_tag.get_text(strip=True)

        # Try og:title
        og_title = soup.find("meta", property="og:title")
        if og_title and og_title.get("content"):
            title = og_title["content"]

        # Extract content - try common article selectors
        content = ""
        content_selectors = [
            "article",
            "[role='main']",
            ".article-body",
            ".article-content",
            ".post-content",
            ".entry-content",
            ".story-body",
            "main",
        ]

        for selector in content_selectors:
            element = soup.select_one(selector)
            if element:
                # Remove unwanted elements
                for unwanted in element.select("script, style, nav, aside, .ad, .advertisement"):
                    unwanted.decompose()

                content = element.get_text(separator="\n", strip=True)
                if len(content) > 200:
                    break

        # Fallback to body text
        if not content:
            body = soup.find("body")
            if body:
                for unwanted in body.select("script, style, nav, header, footer, aside"):
                    unwanted.decompose()
                content = body.get_text(separator="\n", strip=True)

        # Extract author
        author = None
        author_meta = soup.find("meta", attrs={"name": "author"})
        if author_meta and author_meta.get("content"):
            author = author_meta["content"]

        # Extract published date
        published_at = None
        date_meta = soup.find("meta", property="article:published_time")
        if date_meta and date_meta.get("content"):
            try:
                date_str = date_meta["content"]
                published_at = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
            except ValueError:
                pass

        # Extract image
        top_image = None
        og_image = soup.find("meta", property="og:image")
        if og_image and og_image.get("content"):
            top_image = og_image["content"]

        return {
            "title": title,
            "content": content,
            "author": author,
            "published_at": published_at,
            "top_image": top_image,
            "keywords": [],
        }

    except Exception:
        return None
