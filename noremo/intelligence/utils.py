"""Utility functions for the intelligence module."""

from typing import Optional


def check_dependency(module_name: str, package_name: Optional[str] = None) -> bool:
    """Check if a Python module is available.

    Args:
        module_name: The module to import
        package_name: The pip package name (if different from module)

    Returns:
        True if module is available, False otherwise
    """
    try:
        __import__(module_name)
        return True
    except ImportError:
        return False


def require_dependency(module_name: str, feature: str, package_name: Optional[str] = None) -> None:
    """Raise a helpful error if a dependency is missing.

    Args:
        module_name: The module to check
        feature: Description of what feature needs this
        package_name: The pip package name (if different)

    Raises:
        ImportError with helpful message
    """
    if not check_dependency(module_name):
        pkg = package_name or module_name
        raise ImportError(
            f"{feature} requires '{pkg}' which is not installed.\n"
            f"Install with: pip install {pkg}\n"
            f"Or install all intelligence dependencies: pip install noremo[intelligence]"
        )


# Check which optional dependencies are available
HAS_SPACY = check_dependency("spacy")
HAS_TEXTBLOB = check_dependency("textblob")
HAS_SENTENCE_TRANSFORMERS = check_dependency("sentence_transformers")
HAS_NUMPY = check_dependency("numpy")
HAS_SKLEARN = check_dependency("sklearn", "scikit-learn")


def get_missing_dependencies() -> list[str]:
    """Get list of missing optional dependencies."""
    missing = []
    if not HAS_SPACY:
        missing.append("spacy")
    if not HAS_TEXTBLOB:
        missing.append("textblob")
    if not HAS_SENTENCE_TRANSFORMERS:
        missing.append("sentence-transformers")
    if not HAS_NUMPY:
        missing.append("numpy")
    if not HAS_SKLEARN:
        missing.append("scikit-learn")
    return missing
