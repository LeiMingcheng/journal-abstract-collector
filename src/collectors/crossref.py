from typing import Iterator, Dict, Any, Optional

from .base import BaseCollector, create_retry_decorator, NotFoundError
from ..utils.logger import get_logger
from ..utils import rate_limiter

logger = get_logger("collectors.crossref")


class CrossrefCollector(BaseCollector):
    """Crossref API collector for fetching article metadata."""

    BASE_URL = "https://api.crossref.org/works"

    def __init__(self, contact_email: str):
        super().__init__(contact_email)
        self.rate_limiter = None

    def set_rate_limiter(self, limiter):
        """Set rate limiter for this collector."""
        self.rate_limiter = limiter

    @create_retry_decorator()
    def fetch_articles(
        self,
        filter_string: str,
        cursor: str = "*",
        rows: int = 1000,
        max_items: Optional[int] = None,
        journal_name: str = "articles"
    ) -> Iterator[tuple[Dict[str, Any], str]]:
        """
        Fetch articles using cursor pagination.

        Args:
            filter_string: Crossref filter string (e.g., "member:1387,type:journal-article")
            cursor: Pagination cursor (use "*" for first page)
            rows: Number of items per page (max 1000)
            max_items: Maximum number of items to fetch (None for all)
            journal_name: Display name for logging

        Yields:
            Tuple of (article metadata, current_cursor)
        """
        total_fetched = 0
        current_cursor = cursor

        while True:
            if self.rate_limiter:
                self.rate_limiter(lambda: None)()

            params = {
                "filter": filter_string,
                "select": "DOI,title,author,issued,container-title,volume,issue,page,URL,ISSN,subject,publisher",
                "rows": rows,
                "cursor": current_cursor,
                "mailto": self.contact_email
            }

            logger.info(f"Fetching {journal_name} articles (cursor={current_cursor[:20]}...)")

            response = self._make_request(self.BASE_URL, params=params)
            data = response.json()["message"]

            items = data.get("items", [])
            if not items:
                logger.info("No more items to fetch")
                break

            next_cursor = data.get("next-cursor")
            if not next_cursor:
                logger.info("No next-cursor in response, reached end")
                for item in items:
                    yield item, current_cursor
                    total_fetched += 1
                    if max_items and total_fetched >= max_items:
                        logger.info(f"Reached max_items limit: {max_items}")
                        return
                break

            for item in items:
                yield item, next_cursor
                total_fetched += 1

                if max_items and total_fetched >= max_items:
                    logger.info(f"Reached max_items limit: {max_items}")
                    return

            current_cursor = next_cursor

        logger.info(f"Total {journal_name} articles fetched: {total_fetched}")

    @create_retry_decorator()
    def fetch_articles_by_date_range(
        self,
        filter_string: str,
        from_date: str,
        until_date: str,
        cursor: str = "*",
        rows: int = 1000,
        max_items: Optional[int] = None,
        journal_name: str = "articles"
    ) -> Iterator[tuple[Dict[str, Any], str]]:
        """
        Fetch articles within a date range using cursor pagination.

        Args:
            filter_string: Crossref filter string (e.g., "member:1387,type:journal-article")
            from_date: Start date (YYYY-MM-DD format)
            until_date: End date (YYYY-MM-DD format)
            cursor: Pagination cursor (use "*" for first page)
            rows: Number of items per page (max 1000)
            max_items: Maximum number of items to fetch (None for all)
            journal_name: Display name for logging

        Yields:
            Tuple of (article metadata, current_cursor)
        """
        total_fetched = 0
        current_cursor = cursor

        # Build filter with date range
        date_filter = f"{filter_string},from-pub-date:{from_date},until-pub-date:{until_date}"

        while True:
            if self.rate_limiter:
                self.rate_limiter(lambda: None)()

            params = {
                "filter": date_filter,
                "select": "DOI,title,author,issued,container-title,volume,issue,page,URL,ISSN,subject,publisher",
                "rows": rows,
                "cursor": current_cursor,
                "mailto": self.contact_email
            }

            logger.info(f"Fetching {journal_name} articles ({from_date} to {until_date}, cursor={current_cursor[:20]}...)")

            response = self._make_request(self.BASE_URL, params=params)
            data = response.json()["message"]

            items = data.get("items", [])
            if not items:
                logger.info(f"No more items for date range {from_date} to {until_date}")
                break

            next_cursor = data.get("next-cursor")
            if not next_cursor:
                logger.info(f"No next-cursor in response for date range {from_date} to {until_date}, reached end")
                for item in items:
                    yield item, current_cursor
                    total_fetched += 1
                    if max_items and total_fetched >= max_items:
                        logger.info(f"Reached max_items limit: {max_items}")
                        return
                break

            for item in items:
                yield item, next_cursor
                total_fetched += 1

                if max_items and total_fetched >= max_items:
                    logger.info(f"Reached max_items limit: {max_items}")
                    return

            current_cursor = next_cursor

        logger.info(f"Total {journal_name} articles fetched for {from_date} to {until_date}: {total_fetched}")

    @create_retry_decorator()
    def fetch_by_doi(self, doi: str) -> Optional[Dict[str, Any]]:
        """
        Fetch single article by DOI.

        Args:
            doi: Article DOI

        Returns:
            Article metadata or None if not found
        """
        if self.rate_limiter:
            self.rate_limiter(lambda: None)()

        url = f"{self.BASE_URL}/{doi}"
        params = {"mailto": self.contact_email}

        try:
            response = self._make_request(url, params=params)
            return response.json()["message"]
        except NotFoundError:
            logger.warning(f"DOI not found: {doi}")
            return None

    @staticmethod
    def extract_abstract(item: Dict[str, Any]) -> Optional[str]:
        """
        Extract abstract from Crossref response.

        Note: Crossref abstracts are not always available and may contain HTML.

        Args:
            item: Crossref item

        Returns:
            Abstract text or None
        """
        abstract = item.get("abstract")
        if abstract and isinstance(abstract, str) and len(abstract) > 50:
            return abstract
        return None
