"""Content hashing for change detection."""

import hashlib
import re
import unicodedata


def normalize_content(content: str) -> str:
    """Normalize content for consistent hashing.

    Normalization includes:
    - Unicode normalization (NFC)
    - Lowercasing
    - Collapsing whitespace
    - Removing common dynamic elements (timestamps, view counts, etc.)

    Args:
        content: Raw content string

    Returns:
        Normalized content string
    """
    if not content:
        return ""

    # Unicode normalization
    text = unicodedata.normalize("NFC", content)

    # Lowercase
    text = text.lower()

    # Remove common dynamic patterns
    dynamic_patterns = [
        r"\d+ (views?|comments?|shares?|likes?|reactions?)",
        r"(posted|updated|published) (\d+|a|an) (seconds?|minutes?|hours?|days?|weeks?|months?) ago",
        r"\d{1,2}:\d{2}(:\d{2})?\s*(am|pm)?",  # Times
        r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\s+\d{1,2},?\s+\d{4}",  # Dates
        r"\d{1,2}/\d{1,2}/\d{2,4}",  # Date formats
        r"advertisement",
        r"sponsored content",
        r"read more\.{0,3}$",
        r"subscribe to .+",
        r"sign up for .+",
        r"follow us on .+",
    ]

    for pattern in dynamic_patterns:
        text = re.sub(pattern, "", text, flags=re.IGNORECASE)

    # Collapse whitespace
    text = re.sub(r"\s+", " ", text)

    # Strip
    text = text.strip()

    return text


def compute_content_hash(content: str, normalize: bool = True) -> str:
    """Compute SHA256 hash of content.

    Args:
        content: Content to hash
        normalize: Whether to normalize content before hashing

    Returns:
        64-character hex digest
    """
    if normalize:
        content = normalize_content(content)

    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def compute_title_hash(title: str) -> str:
    """Compute hash of a title for quick comparison.

    Args:
        title: Article title

    Returns:
        64-character hex digest
    """
    normalized = normalize_content(title)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def content_similarity(hash1: str, content1: str, hash2: str, content2: str) -> float:
    """Estimate similarity between two pieces of content.

    Args:
        hash1: Hash of first content
        content1: First content string
        hash2: Hash of second content
        content2: Second content string

    Returns:
        Similarity score between 0.0 and 1.0
    """
    # If hashes match, content is identical
    if hash1 == hash2:
        return 1.0

    # Normalize both
    norm1 = normalize_content(content1)
    norm2 = normalize_content(content2)

    if not norm1 or not norm2:
        return 0.0

    # Use word-based Jaccard similarity for quick estimate
    words1 = set(norm1.split())
    words2 = set(norm2.split())

    if not words1 or not words2:
        return 0.0

    intersection = len(words1 & words2)
    union = len(words1 | words2)

    return intersection / union if union > 0 else 0.0
