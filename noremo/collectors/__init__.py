"""News source collectors for Noremo."""

from noremo.collectors.base import BaseCollector, CollectedArticle
from noremo.collectors.newsapi import NewsAPICollector
from noremo.collectors.rss import RSSCollector
from noremo.collectors.scraper import WebScraperCollector

__all__ = [
    "BaseCollector",
    "CollectedArticle",
    "RSSCollector",
    "NewsAPICollector",
    "WebScraperCollector",
]
