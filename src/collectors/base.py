from typing import Optional, Dict, Any
from functools import wraps

import requests
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from ..utils.logger import get_logger

logger = get_logger("collectors")


class APIError(Exception):
    """Base exception for API errors."""
    pass


class RateLimitError(APIError):
    """Rate limit exceeded."""
    pass


class NotFoundError(APIError):
    """Resource not found."""
    pass


class CursorExpiredError(APIError):
    """Crossref cursor has expired."""
    pass


def create_retry_decorator():
    """Create a retry decorator with exponential backoff."""
    return retry(
        stop=stop_after_attempt(5),
        wait=wait_exponential(multiplier=0.5, max=32),
        retry=retry_if_exception_type((requests.exceptions.RequestException, RateLimitError)),
        reraise=True
    )


class BaseCollector:
    """Base class for API collectors."""

    def __init__(self, contact_email: str):
        """
        Initialize collector.

        Args:
            contact_email: Contact email for API requests
        """
        self.contact_email = contact_email
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": f"AcademicKB/1.0 (mailto:{contact_email})"
        })

    def _make_request(self, url: str, params: Optional[Dict[str, Any]] = None, timeout: int = 30) -> requests.Response:
        """
        Make HTTP GET request with error handling.

        Args:
            url: Request URL
            params: Query parameters
            timeout: Request timeout in seconds

        Returns:
            Response object

        Raises:
            APIError: On API errors
        """
        try:
            response = self.session.get(url, params=params, timeout=timeout)

            if response.status_code == 429:
                raise RateLimitError(f"Rate limit exceeded for {url}")

            if response.status_code == 404:
                raise NotFoundError(f"Resource not found: {url}")

            response.raise_for_status()
            return response

        except requests.exceptions.Timeout:
            logger.warning(f"Request timeout: {url}")
            raise

        except requests.exceptions.RequestException as e:
            logger.error(f"Request error: {url} - {e}")
            raise

    def close(self):
        """Close HTTP session."""
        self.session.close()
