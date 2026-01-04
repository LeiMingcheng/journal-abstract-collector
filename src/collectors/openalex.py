from typing import Optional, Dict, Any

from .base import BaseCollector, create_retry_decorator, NotFoundError
from ..utils.logger import get_logger
from ..utils.text_utils import reconstruct_abstract_from_inverted_index

logger = get_logger("collectors.openalex")


class OpenAlexCollector(BaseCollector):
    """OpenAlex API collector for fetching abstracts and metadata."""

    BASE_URL = "https://api.openalex.org/works"

    def __init__(self, contact_email: str):
        super().__init__(contact_email)
        self.rate_limiter = None

    def set_rate_limiter(self, limiter):
        """Set rate limiter for this collector."""
        self.rate_limiter = limiter

    @create_retry_decorator()
    def get_abstract(self, doi: str) -> Optional[str]:
        """
        Get abstract for a DOI from OpenAlex.

        Args:
            doi: Article DOI

        Returns:
            Abstract text or None if not found
        """
        if self.rate_limiter:
            self.rate_limiter(lambda: None)()

        url = f"{self.BASE_URL}/https://doi.org/{doi}"
        params = {"mailto": self.contact_email}

        try:
            response = self._make_request(url, params=params, timeout=20)
            data = response.json()

            inverted_index = data.get("abstract_inverted_index")
            if not inverted_index:
                logger.debug(f"No abstract in OpenAlex for DOI: {doi}")
                return None

            abstract = reconstruct_abstract_from_inverted_index(inverted_index)
            if abstract:
                logger.debug(f"Got abstract from OpenAlex for DOI: {doi} ({len(abstract)} chars)")
            return abstract

        except NotFoundError:
            logger.debug(f"DOI not found in OpenAlex: {doi}")
            return None
        except Exception as e:
            logger.warning(f"Error fetching OpenAlex abstract for {doi}: {e}")
            return None

    @create_retry_decorator()
    def get_work_by_doi(self, doi: str) -> Optional[Dict[str, Any]]:
        """
        Get full work metadata by DOI.

        Args:
            doi: Article DOI

        Returns:
            Work metadata or None if not found
        """
        if self.rate_limiter:
            self.rate_limiter(lambda: None)()

        url = f"{self.BASE_URL}/https://doi.org/{doi}"
        params = {"mailto": self.contact_email}

        try:
            response = self._make_request(url, params=params, timeout=20)
            return response.json()
        except NotFoundError:
            return None
