"""Semantic embeddings using sentence-transformers."""

import io
from typing import Optional, Union

import numpy as np

from noremo.config import settings


class EmbeddingGenerator:
    """Generate semantic embeddings for text using sentence-transformers."""

    def __init__(self, model_name: Optional[str] = None):
        self.model_name = model_name or settings.embedding_model
        self._model = None

    def _load_model(self):
        """Lazy load the sentence-transformers model."""
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name)
        return self._model

    def embed(self, text: Union[str, list[str]]) -> np.ndarray:
        """Generate embedding(s) for text.

        Args:
            text: Single string or list of strings

        Returns:
            numpy array of shape (embedding_dim,) for single text
            or (n_texts, embedding_dim) for list
        """
        model = self._load_model()
        return model.encode(text, convert_to_numpy=True)

    def embed_article(
        self,
        title: str,
        content: str,
        title_weight: float = 0.4,
        max_content_length: int = 5000,
    ) -> np.ndarray:
        """Generate embedding for an article.

        Combines title and content embeddings with weighting.

        Args:
            title: Article title
            content: Article content
            title_weight: Weight for title embedding (0-1)
            max_content_length: Maximum content length to embed

        Returns:
            Combined embedding vector
        """
        # Truncate content if needed
        if len(content) > max_content_length:
            content = content[:max_content_length]

        # Generate separate embeddings
        title_emb = self.embed(title)
        content_emb = self.embed(content) if content else title_emb

        # Weighted combination
        content_weight = 1 - title_weight
        combined = title_emb * title_weight + content_emb * content_weight

        # Normalize
        combined = combined / np.linalg.norm(combined)

        return combined

    @staticmethod
    def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
        """Calculate cosine similarity between two vectors."""
        return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))

    @staticmethod
    def serialize_embedding(embedding: np.ndarray) -> bytes:
        """Serialize embedding to bytes for database storage."""
        buffer = io.BytesIO()
        np.save(buffer, embedding)
        return buffer.getvalue()

    @staticmethod
    def deserialize_embedding(data: bytes) -> np.ndarray:
        """Deserialize embedding from bytes."""
        buffer = io.BytesIO(data)
        return np.load(buffer)

    def get_embedding_dim(self) -> int:
        """Get the dimension of embeddings from this model."""
        model = self._load_model()
        return model.get_sentence_embedding_dimension()
