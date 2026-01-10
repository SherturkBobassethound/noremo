"""Cross-source story correlation using semantic similarity."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from noremo.config import settings
from noremo.db.models import Article, SuppressedNews
from noremo.intelligence.similarity.embeddings import EmbeddingGenerator


@dataclass
class SimilarArticle:
    """A similar article found through correlation."""

    article_id: int
    title: str
    source_name: str
    similarity_score: float
    url: str


@dataclass
class CorrelationResult:
    """Result of correlation analysis for an article."""

    article_id: int
    similar_articles: list[SimilarArticle]
    unique_sources: int
    analyzed_at: datetime


class StoryCorrelator:
    """Find related articles across sources using semantic similarity."""

    def __init__(
        self,
        session: AsyncSession,
        embedding_generator: Optional[EmbeddingGenerator] = None,
        similarity_threshold: Optional[float] = None,
    ):
        self.session = session
        self.embedding_generator = embedding_generator or EmbeddingGenerator()
        self.similarity_threshold = similarity_threshold or settings.similarity_threshold

    async def get_or_compute_embedding(
        self,
        article: Article,
    ) -> np.ndarray:
        """Get embedding for article, computing if necessary.

        Args:
            article: The article to embed

        Returns:
            Embedding vector
        """
        # Check if embedding exists in SuppressedNews
        stmt = select(SuppressedNews).where(SuppressedNews.article_id == article.id)
        result = await self.session.execute(stmt)
        record = result.scalar_one_or_none()

        if record and record.embedding:
            return EmbeddingGenerator.deserialize_embedding(record.embedding)

        # Compute embedding
        content = ""
        if article.snapshots:
            content = article.snapshots[0].content
        if not content:
            content = article.excerpt or ""

        embedding = self.embedding_generator.embed_article(
            title=article.title,
            content=content,
        )

        # Save embedding
        if record:
            record.embedding = EmbeddingGenerator.serialize_embedding(embedding)
        else:
            record = SuppressedNews(
                article_id=article.id,
                embedding=EmbeddingGenerator.serialize_embedding(embedding),
            )
            self.session.add(record)

        return embedding

    async def find_similar(
        self,
        article: Article,
        limit: int = 10,
        exclude_same_source: bool = True,
    ) -> CorrelationResult:
        """Find articles similar to the given article.

        Args:
            article: The article to find similar articles for
            limit: Maximum number of similar articles to return
            exclude_same_source: Whether to exclude articles from same source

        Returns:
            CorrelationResult with similar articles
        """
        from sqlalchemy.orm import selectinload

        # Get embedding for target article
        target_embedding = await self.get_or_compute_embedding(article)

        # Batch load all suppressed news with embeddings AND their articles in one query
        # This eliminates N+1 queries by eager loading relationships
        stmt = (
            select(SuppressedNews)
            .where(SuppressedNews.embedding.isnot(None))
            .options(selectinload(SuppressedNews.article).selectinload(Article.source))
        )
        result = await self.session.execute(stmt)
        all_records = result.scalars().all()

        # Pre-deserialize all embeddings at once for vectorized comparison
        candidates = []
        for record in all_records:
            # Skip self
            if record.article_id == article.id:
                continue

            other_article = record.article
            if not other_article:
                continue

            # Skip same source if requested
            if exclude_same_source and other_article.source_id == article.source_id:
                continue

            candidates.append((record, other_article))

        # Calculate similarities in batch
        similar_articles = []
        for record, other_article in candidates:
            other_embedding = EmbeddingGenerator.deserialize_embedding(record.embedding)
            similarity = EmbeddingGenerator.cosine_similarity(
                target_embedding, other_embedding
            )

            if similarity >= self.similarity_threshold:
                source_name = other_article.source.name if other_article.source else ""
                similar_articles.append(
                    SimilarArticle(
                        article_id=other_article.id,
                        title=other_article.title,
                        source_name=source_name,
                        similarity_score=similarity,
                        url=other_article.url,
                    )
                )

        # Sort by similarity and limit
        similar_articles.sort(key=lambda x: x.similarity_score, reverse=True)
        similar_articles = similar_articles[:limit]

        # Count unique sources
        unique_sources = len(set(a.source_name for a in similar_articles))

        return CorrelationResult(
            article_id=article.id,
            similar_articles=similar_articles,
            unique_sources=unique_sources,
            analyzed_at=datetime.now(timezone.utc),
        )

    async def save_correlation(self, result: CorrelationResult) -> SuppressedNews:
        """Save correlation result to database.

        Args:
            result: The correlation result to save

        Returns:
            Updated SuppressedNews record
        """
        stmt = select(SuppressedNews).where(
            SuppressedNews.article_id == result.article_id
        )
        existing = await self.session.execute(stmt)
        record = existing.scalar_one_or_none()

        similar_ids = [a.article_id for a in result.similar_articles]

        if record:
            record.similar_article_ids = similar_ids
        else:
            record = SuppressedNews(
                article_id=result.article_id,
                similar_article_ids=similar_ids,
            )
            self.session.add(record)

        return record

    async def compute_all_embeddings(
        self,
        articles: list[Article],
        batch_size: int = 32,
    ) -> int:
        """Compute embeddings for all articles in batches.

        Args:
            articles: List of articles to embed
            batch_size: Number of articles per batch

        Returns:
            Number of embeddings computed
        """
        count = 0

        for i in range(0, len(articles), batch_size):
            batch = articles[i : i + batch_size]
            batch_ids = [article.id for article in batch]

            # Batch load existing SuppressedNews records
            stmt = select(SuppressedNews).where(SuppressedNews.article_id.in_(batch_ids))
            result = await self.session.execute(stmt)
            existing_records = {r.article_id: r for r in result.scalars().all()}

            # Prepare texts
            texts = []
            for article in batch:
                content = ""
                if article.snapshots:
                    content = article.snapshots[0].content
                if not content:
                    content = article.excerpt or ""

                # Combine title and content
                combined = f"{article.title}. {content[:2000]}"
                texts.append(combined)

            # Batch embed
            embeddings = self.embedding_generator.embed(texts)

            # Save each embedding (using pre-loaded records)
            for j, article in enumerate(batch):
                embedding = embeddings[j]
                serialized = EmbeddingGenerator.serialize_embedding(embedding)

                record = existing_records.get(article.id)
                if record:
                    record.embedding = serialized
                else:
                    record = SuppressedNews(
                        article_id=article.id,
                        embedding=serialized,
                    )
                    self.session.add(record)

                count += 1

            await self.session.commit()

        return count

    async def cluster_articles(
        self,
        n_clusters: int = 10,
    ) -> dict[int, list[int]]:
        """Cluster articles by semantic similarity.

        Args:
            n_clusters: Number of clusters to create

        Returns:
            Dict mapping cluster_id to list of article_ids
        """
        from sklearn.cluster import KMeans

        # Get all embeddings
        stmt = select(SuppressedNews).where(SuppressedNews.embedding.isnot(None))
        result = await self.session.execute(stmt)
        records = result.scalars().all()

        if len(records) < n_clusters:
            n_clusters = max(1, len(records) // 2)

        if len(records) == 0:
            return {}

        # Build mapping from article_id to record for batch updates
        record_map = {record.article_id: record for record in records}

        # Extract embeddings and article IDs
        embeddings = []
        article_ids = []

        for record in records:
            embedding = EmbeddingGenerator.deserialize_embedding(record.embedding)
            embeddings.append(embedding)
            article_ids.append(record.article_id)

        embeddings_array = np.vstack(embeddings)

        # Cluster
        kmeans = KMeans(n_clusters=n_clusters, random_state=42, n_init=10)
        labels = kmeans.fit_predict(embeddings_array)

        # Build cluster mapping and batch update records (no N+1 queries)
        clusters: dict[int, list[int]] = {}
        for article_id, label in zip(article_ids, labels):
            label_int = int(label)
            if label_int not in clusters:
                clusters[label_int] = []
            clusters[label_int].append(article_id)

            # Update cluster_id directly on the already-loaded record
            record_map[article_id].cluster_id = label_int

        await self.session.commit()

        return clusters
