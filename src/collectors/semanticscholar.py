from typing import Optional, Dict, Any

from .base import BaseCollector, create_retry_decorator, NotFoundError
from ..utils.logger import get_logger

logger = get_logger("collectors.semanticscholar")


class SemanticScholarCollector(BaseCollector):
    """Semantic Scholar API collector for fetching abstracts and metadata."""

    BASE_URL = "https://api.semanticscholar.org/graph/v1/paper"

    def __init__(self, contact_email: str):
        super().__init__(contact_email)
        self.rate_limiter = None

    def set_rate_limiter(self, limiter):
        """Set rate limiter for this collector."""
        self.rate_limiter = limiter

    @create_retry_decorator()
    def get_abstract(self, doi: str) -> Optional[str]:
        """
        Get abstract for a DOI from Semantic Scholar.

        Args:
            doi: Article DOI

        Returns:
            Abstract text or None if not found
        """
        if self.rate_limiter:
            self.rate_limiter(lambda: None)()

        url = f"{self.BASE_URL}/DOI:{doi}"
        params = {
            "fields": "title,abstract,year,authors,journal,externalIds,isOpenAccess,openAccessPdf"
        }

        try:
            response = self._make_request(url, params=params, timeout=20)
            data = response.json()

            abstract = data.get("abstract")
            if abstract and isinstance(abstract, str) and len(abstract) > 50:
                logger.debug(f"Got abstract from Semantic Scholar for DOI: {doi} ({len(abstract)} chars)")
                return abstract

            logger.debug(f"No abstract in Semantic Scholar for DOI: {doi}")
            return None

        except NotFoundError:
            logger.debug(f"DOI not found in Semantic Scholar: {doi}")
            return None
        except Exception as e:
            logger.warning(f"Error fetching Semantic Scholar abstract for {doi}: {e}")
            return None

    @create_retry_decorator()
    def get_paper_by_doi(self, doi: str) -> Optional[Dict[str, Any]]:
        """
        Get full paper metadata by DOI.

        Args:
            doi: Article DOI

        Returns:
            Paper metadata or None if not found
        """
        if self.rate_limiter:
            self.rate_limiter(lambda: None)()

        url = f"{self.BASE_URL}/DOI:{doi}"
        params = {
            "fields": "title,abstract,year,authors,journal,externalIds,isOpenAccess,openAccessPdf,venue,citations,references"
        }

        try:
            response = self._make_request(url, params=params, timeout=20)
            return response.json()
        except NotFoundError:
            return None
