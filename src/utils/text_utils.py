import re
from typing import Dict, List, Optional


def reconstruct_abstract_from_inverted_index(inverted_index: Dict[str, List[int]]) -> Optional[str]:
    """
    Reconstruct abstract text from OpenAlex inverted index format.

    OpenAlex stores abstracts as {word: [positions]} to save space.
    This function reconstructs the original text.

    Args:
        inverted_index: Dictionary mapping words to position lists

    Returns:
        Reconstructed abstract text, or None if empty

    Example:
        Input: {"Hello": [0], "world": [1]}
        Output: "Hello world"
    """
    if not inverted_index:
        return None

    try:
        max_position = max(pos for positions in inverted_index.values() for pos in positions)
        words = [""] * (max_position + 1)

        for word, positions in inverted_index.items():
            for pos in positions:
                if 0 <= pos < len(words):
                    words[pos] = word

        text = " ".join(words).strip()
        return text if text else None

    except (ValueError, TypeError):
        return None


def clean_abstract(text: Optional[str]) -> Optional[str]:
    """
    Clean and normalize abstract text.

    - Remove HTML tags
    - Normalize whitespace
    - Remove very short texts (< 50 chars)

    Args:
        text: Raw abstract text

    Returns:
        Cleaned text or None if invalid
    """
    if not text or not isinstance(text, str):
        return None

    text = re.sub(r'<[^>]+>', '', text)
    text = re.sub(r'\s+', ' ', text)
    text = text.strip()

    if len(text) < 50:
        return None

    return text


def validate_doi(doi: Optional[str]) -> bool:
    """
    Validate DOI format.

    Args:
        doi: DOI string to validate

    Returns:
        True if valid DOI format
    """
    if not doi or not isinstance(doi, str):
        return False

    doi_pattern = r'^10\.\d{4,}/\S+$'
    return bool(re.match(doi_pattern, doi))


def normalize_title(title: Optional[str]) -> Optional[str]:
    """
    Normalize title for deduplication.

    Args:
        title: Raw title text

    Returns:
        Normalized title (lowercase, no punctuation)
    """
    if not title or not isinstance(title, str):
        return None

    title = title.lower()
    title = re.sub(r'[^\w\s]', '', title)
    title = re.sub(r'\s+', ' ', title)

    return title.strip()
