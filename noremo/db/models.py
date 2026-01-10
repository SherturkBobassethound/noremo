"""SQLAlchemy models for Noremo."""

from datetime import datetime
from enum import Enum
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Base class for all models."""

    pass


class SourceType(str, Enum):
    """Types of news sources."""

    RSS = "rss"
    API = "api"
    SCRAPE = "scrape"


class ArticleStatus(str, Enum):
    """Status of a tracked article."""

    ACTIVE = "active"
    REMOVED = "removed"
    MODIFIED = "modified"
    REDIRECTED = "redirected"
    UNKNOWN = "unknown"


class RemovalType(str, Enum):
    """Types of content removal."""

    HTTP_404 = "http_404"
    HTTP_410 = "http_410"
    REDIRECT = "redirect"
    CONTENT_GONE = "content_gone"
    MODIFIED = "modified"
    SOFT_DELETE = "soft_delete"


class SuppressionIndicator(str, Enum):
    """Indicators of potential news suppression."""

    LOW_COVERAGE = "low_coverage"  # Story only on few sources
    COVERAGE_DROP = "coverage_drop"  # Sudden drop in coverage
    SOURCE_ISOLATION = "source_isolation"  # Only on alternative sources
    WIRE_IGNORED = "wire_ignored"  # Wire story not picked up
    INTERNATIONAL_ONLY = "international_only"  # Only foreign coverage
    WEEKEND_RELEASE = "weekend_release"  # Released during low-attention period
    NO_FOLLOWUP = "no_followup"  # Major story with no follow-up


class Source(Base):
    """A news source (RSS feed, API, or website to scrape)."""

    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    source_type: Mapped[str] = mapped_column(String(50), nullable=False)
    config: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    check_interval: Mapped[int] = mapped_column(Integer, default=300)  # seconds
    last_checked: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    # Relationships
    articles: Mapped[list["Article"]] = relationship(back_populates="source")

    __table_args__ = (Index("ix_sources_active", "active"),)

    def __repr__(self) -> str:
        return f"<Source(id={self.id}, name='{self.name}', type='{self.source_type}')>"


class Article(Base):
    """A news article being tracked."""

    __tablename__ = "articles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"), nullable=False)
    url: Mapped[str] = mapped_column(String(2048), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(1024), nullable=False)
    author: Mapped[Optional[str]] = mapped_column(String(512))
    excerpt: Mapped[Optional[str]] = mapped_column(String(500))  # First ~200 chars of content
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_checked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)  # SHA256
    status: Mapped[str] = mapped_column(String(50), default=ArticleStatus.ACTIVE.value)
    check_count: Mapped[int] = mapped_column(Integer, default=0)
    fail_count: Mapped[int] = mapped_column(Integer, default=0)

    # Relationships
    source: Mapped["Source"] = relationship(back_populates="articles")
    snapshots: Mapped[list["Snapshot"]] = relationship(
        back_populates="article", order_by="desc(Snapshot.captured_at)"
    )
    removal: Mapped[Optional["Removal"]] = relationship(back_populates="article")

    __table_args__ = (
        Index("ix_articles_status", "status"),
        Index("ix_articles_source_id", "source_id"),
        Index("ix_articles_last_checked", "last_checked_at"),
    )

    def __repr__(self) -> str:
        return f"<Article(id={self.id}, title='{self.title[:50]}...', status='{self.status}')>"


class Snapshot(Base):
    """A versioned snapshot of article content."""

    __tablename__ = "snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"), nullable=False)
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    title: Mapped[str] = mapped_column(String(1024), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    http_status: Mapped[int] = mapped_column(Integer, nullable=False)
    headers: Mapped[Optional[dict]] = mapped_column(JSONB)

    # Relationships
    article: Mapped["Article"] = relationship(back_populates="snapshots")

    __table_args__ = (
        Index("ix_snapshots_article_id", "article_id"),
        Index("ix_snapshots_captured_at", "captured_at"),
    )

    def __repr__(self) -> str:
        return f"<Snapshot(id={self.id}, article_id={self.article_id}, captured_at={self.captured_at})>"


class Removal(Base):
    """A detected content removal event."""

    __tablename__ = "removals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id"), nullable=False, unique=True
    )
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    removal_type: Mapped[str] = mapped_column(String(50), nullable=False)
    last_http_status: Mapped[Optional[int]] = mapped_column(Integer)
    redirect_url: Mapped[Optional[str]] = mapped_column(String(2048))
    last_snapshot_id: Mapped[Optional[int]] = mapped_column(ForeignKey("snapshots.id"))
    notes: Mapped[Optional[str]] = mapped_column(Text)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    # Relationships
    article: Mapped["Article"] = relationship(back_populates="removal")
    last_snapshot: Mapped[Optional["Snapshot"]] = relationship()

    __table_args__ = (
        Index("ix_removals_detected_at", "detected_at"),
        Index("ix_removals_removal_type", "removal_type"),
    )

    def __repr__(self) -> str:
        return f"<Removal(id={self.id}, article_id={self.article_id}, type='{self.removal_type}')>"


class SuppressedNews(Base):
    """Analysis of potentially suppressed or under-covered news."""

    __tablename__ = "suppressed_news"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id"), nullable=False, unique=True
    )
    analyzed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # Suppression indicators (JSON array of SuppressionIndicator values)
    indicators: Mapped[Optional[list]] = mapped_column(JSONB, default=list)

    # Coverage analysis
    source_count: Mapped[int] = mapped_column(Integer, default=1)  # How many sources cover this
    coverage_breadth_score: Mapped[float] = mapped_column(Float, default=0.0)  # 0-1
    coverage_dropped: Mapped[bool] = mapped_column(Boolean, default=False)
    initial_sources: Mapped[int] = mapped_column(Integer, default=0)
    current_sources: Mapped[int] = mapped_column(Integer, default=0)

    # Legitimacy scoring components (0.0 - 1.0 each)
    source_credibility_score: Mapped[float] = mapped_column(Float, default=0.5)
    corroboration_score: Mapped[float] = mapped_column(Float, default=0.0)
    content_quality_score: Mapped[float] = mapped_column(Float, default=0.5)
    verifiability_score: Mapped[float] = mapped_column(Float, default=0.5)
    consistency_score: Mapped[float] = mapped_column(Float, default=0.5)

    # Final legitimacy rating (1-10)
    legitimacy_rating: Mapped[int] = mapped_column(Integer, default=5)

    # Suppression likelihood (1-10)
    suppression_likelihood: Mapped[int] = mapped_column(Integer, default=1)

    # Analysis notes
    notes: Mapped[Optional[str]] = mapped_column(Text)

    # Keywords/topics extracted for cross-referencing
    keywords: Mapped[Optional[list]] = mapped_column(JSONB, default=list)

    # LLM Analysis Results
    llm_summary: Mapped[Optional[str]] = mapped_column(Text)
    llm_analysis: Mapped[Optional[dict]] = mapped_column(JSONB)
    llm_confidence: Mapped[Optional[float]] = mapped_column(Float)
    llm_analyzed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    llm_model: Mapped[Optional[str]] = mapped_column(String(100))

    # NLP Analysis Results
    entities: Mapped[Optional[dict]] = mapped_column(JSONB)  # {persons:[], orgs:[], locations:[]}
    sentiment_score: Mapped[Optional[float]] = mapped_column(Float)  # -1.0 to 1.0
    sentiment_label: Mapped[Optional[str]] = mapped_column(String(20))  # positive/negative/neutral

    # Semantic Similarity
    embedding: Mapped[Optional[bytes]] = mapped_column(LargeBinary)  # Serialized numpy array
    similar_article_ids: Mapped[Optional[list]] = mapped_column(JSONB)  # [article_id, ...]
    cluster_id: Mapped[Optional[int]] = mapped_column(Integer)

    # Relationships
    article: Mapped["Article"] = relationship()

    __table_args__ = (
        Index("ix_suppressed_news_analyzed_at", "analyzed_at"),
        Index("ix_suppressed_news_legitimacy", "legitimacy_rating"),
        Index("ix_suppressed_news_suppression", "suppression_likelihood"),
        Index("ix_suppressed_news_cluster", "cluster_id"),
    )

    def __repr__(self) -> str:
        return f"<SuppressedNews(id={self.id}, article_id={self.article_id}, legitimacy={self.legitimacy_rating}, suppression={self.suppression_likelihood})>"


class AlertEvent(Base):
    """Log of sent alerts for tracking and deduplication."""

    __tablename__ = "alert_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    alert_type: Mapped[str] = mapped_column(String(50), nullable=False)  # suppression, removal
    channel: Mapped[str] = mapped_column(String(50), nullable=False)  # desktop, slack, discord
    article_id: Mapped[Optional[int]] = mapped_column(ForeignKey("articles.id"))
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    payload: Mapped[Optional[dict]] = mapped_column(JSONB)  # Full alert content
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text)

    # Relationships
    article: Mapped[Optional["Article"]] = relationship()

    __table_args__ = (
        Index("ix_alert_events_sent_at", "sent_at"),
        Index("ix_alert_events_article_id", "article_id"),
        Index("ix_alert_events_channel", "channel"),
    )

    def __repr__(self) -> str:
        return f"<AlertEvent(id={self.id}, type='{self.alert_type}', channel='{self.channel}', success={self.success})>"
