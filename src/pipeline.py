from typing import Optional, Dict, Any
import json
import threading
from pathlib import Path
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn, TimeRemainingColumn
from rich.console import Console

from .collectors.crossref import CrossrefCollector
from .collectors.openalex import OpenAlexCollector
from .collectors.semanticscholar import SemanticScholarCollector
from .storage.database import Database
from .utils.logger import get_logger
from .utils.text_utils import clean_abstract, validate_doi
from .utils.config import JournalConfig, get_settings
from .utils import rate_limiter

logger = get_logger("pipeline")
console = Console()


class JournalPipeline:
    """Pipeline for collecting journal articles with configurable source."""

    def __init__(self, contact_email: str, db: Database, journal_config: JournalConfig):
        """
        Initialize pipeline.

        Args:
            contact_email: Contact email for API requests
            db: Database instance
            journal_config: Journal configuration object
        """
        self.contact_email = contact_email
        self.db = db
        self.journal_config = journal_config
        self.filter_string = journal_config.crossref.build_filter()
        self.journal_name = journal_config.short_name

        # Initialize rate limiters from settings
        settings = get_settings()
        rate_limiter.init_rate_limiters(
            crossref_rate=settings.crossref_rate,
            openalex_rate=settings.openalex_rate,
            semanticscholar_rate=settings.semanticscholar_rate
        )

        self.crossref = CrossrefCollector(contact_email)
        self.crossref.set_rate_limiter(rate_limiter.crossref_limiter)

        self.openalex = OpenAlexCollector(contact_email)
        self.openalex.set_rate_limiter(rate_limiter.openalex_limiter)

        self.semanticscholar = SemanticScholarCollector(contact_email)
        self.semanticscholar.set_rate_limiter(rate_limiter.semanticscholar_limiter)

        self.stats = {
            "total_processed": 0,
            "successful": 0,
            "skipped": 0,
            "failed": 0,
            "abstracts_found": 0,
            "abstract_sources": {
                "openalex": 0,
                "semanticscholar": 0,
                "crossref": 0,
                "none": 0
            }
        }
        self.stats_lock = threading.Lock()

        self.existing_dois_cache = None  # Lazy load for performance

    def _ensure_dois_loaded(self):
        """Ensure DOI cache is loaded."""
        if self.existing_dois_cache is None:
            logger.info("Loading existing DOIs into memory cache...")
            self.existing_dois_cache = self.db.get_all_dois()
            logger.info(f"Loaded {len(self.existing_dois_cache)} existing DOIs")

    def fetch_abstract(self, doi: str) -> tuple[Optional[str], Optional[str]]:
        """
        Fetch abstract from multiple sources with fallback.

        Priority: OpenAlex > Semantic Scholar > Crossref

        Args:
            doi: Article DOI

        Returns:
            Tuple of (abstract_text, source_name)
        """
        logger.debug(f"Fetching abstract for DOI: {doi}")

        abstract = self.openalex.get_abstract(doi)
        if abstract:
            logger.info(f"Abstract found in OpenAlex for {doi}")
            return clean_abstract(abstract), "openalex"

        logger.debug(f"OpenAlex failed, trying Semantic Scholar for {doi}")
        abstract = self.semanticscholar.get_abstract(doi)
        if abstract:
            logger.info(f"Abstract found in Semantic Scholar for {doi}")
            return clean_abstract(abstract), "semanticscholar"

        logger.warning(f"No abstract found for {doi} from any source")
        return None, None

    def normalize_paper_data(self, crossref_item: Dict[str, Any], abstract: Optional[str], abstract_source: Optional[str]) -> Dict[str, Any]:
        """
        Normalize paper data from Crossref format to database schema.

        Args:
            crossref_item: Raw Crossref item
            abstract: Abstract text
            abstract_source: Source of abstract

        Returns:
            Normalized paper data dictionary
        """
        doi = crossref_item.get("DOI", "").strip()

        title_list = crossref_item.get("title", [])
        title = title_list[0] if title_list else ""

        authors = []
        for author in crossref_item.get("author", []):
            given = author.get("given", "")
            family = author.get("family", "")
            if family:
                name = f"{given} {family}".strip() if given else family
                authors.append(name)

        authors_str = json.dumps(authors, ensure_ascii=False) if authors else None

        journal_list = crossref_item.get("container-title", [])
        journal_title = journal_list[0] if journal_list else None

        issn_list = crossref_item.get("ISSN", [])
        issn = issn_list[0] if issn_list else None

        issued = crossref_item.get("issued", {})
        date_parts = issued.get("date-parts", [[]])[0]
        year = date_parts[0] if date_parts else None

        return {
            "doi": doi,
            "title": title,
            "abstract": abstract,
            "abstract_source": abstract_source,
            "journal_title": journal_title,
            "issn": issn,
            "year": year,
            "volume": crossref_item.get("volume"),
            "issue": crossref_item.get("issue"),
            "pages": crossref_item.get("page"),
            "authors": authors_str,
            "publisher": crossref_item.get("publisher"),
            "url_landing": crossref_item.get("URL"),
            "is_open_access": False
        }

    def process_article(self, item: Dict[str, Any]) -> bool:
        """
        Process a single article: fetch abstract and save to database.

        Args:
            item: Crossref article item

        Returns:
            True if successful, False otherwise
        """
        doi = item.get("DOI", "").strip()

        if not doi or not validate_doi(doi):
            logger.warning(f"Invalid DOI: {doi}")
            with self.stats_lock:
                self.stats["failed"] += 1
            return False

        # Use memory cache for faster duplicate checking (cache is loaded at start)
        if self.existing_dois_cache is not None and doi in self.existing_dois_cache:
            logger.debug(f"Paper already exists (cache hit): {doi}")
            with self.stats_lock:
                self.stats["skipped"] += 1
            return True

        self.db.save_raw_data(doi, "crossref", item, http_status=200)

        abstract, abstract_source = self.fetch_abstract(doi)

        with self.stats_lock:
            if abstract:
                self.stats["abstracts_found"] += 1
                self.stats["abstract_sources"][abstract_source] += 1
            else:
                self.stats["abstract_sources"]["none"] += 1

        paper_data = self.normalize_paper_data(item, abstract, abstract_source)

        self.db.save_paper(paper_data)

        # Update cache if it exists
        if self.existing_dois_cache is not None:
            self.existing_dois_cache.add(doi)

        with self.stats_lock:
            self.stats["successful"] += 1

        return True

    def run(self, limit: Optional[int] = None, start_cursor: str = "*", parallel: bool = False, max_workers: int = 10, batch_size: int = 50):
        """
        Run the journal collection pipeline.

        Args:
            limit: Maximum number of articles to collect (None for all)
            start_cursor: Starting cursor for pagination
            parallel: Enable parallel processing
            max_workers: Number of parallel workers
            batch_size: Number of articles per batch
        """
        console.print(f"[bold green]Starting {self.journal_name} article collection[/bold green]")
        console.print(f"Journal: {self.journal_config.name}")
        console.print(f"Filter: {self.filter_string}")
        console.print(f"Contact email: {self.contact_email}")
        console.print(f"Database: {self.db.db_path}")
        console.print(f"Parallel mode: {parallel} (workers: {max_workers})" if parallel else "Serial mode")
        if limit:
            console.print(f"Limit: {limit} articles")
        console.print()

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            TimeRemainingColumn(),
            console=console
        ) as progress:

            task = progress.add_task(
                "[cyan]Collecting articles...",
                total=limit if limit else None
            )

            try:
                if parallel:
                    self._run_parallel(start_cursor, limit, max_workers, batch_size, progress, task)
                else:
                    self._run_serial(start_cursor, limit, progress, task)

            except KeyboardInterrupt:
                console.print("\n[yellow]Collection interrupted by user[/yellow]")
            except Exception as e:
                console.print(f"\n[red]Error during collection: {e}[/red]")
                logger.exception("Pipeline error")
            finally:
                if self.db.enable_write_queue:
                    console.print("[yellow]Waiting for write queue to finish...[/yellow]")
                    self.db.stop_write_queue()
                self._print_summary()

    def _run_serial(self, start_cursor: str, limit: Optional[int], progress, task):
        """Run pipeline in serial mode."""
        for item, cursor in self.crossref.fetch_articles(
            filter_string=self.filter_string,
            cursor=start_cursor,
            max_items=limit,
            journal_name=self.journal_name
        ):
            with self.stats_lock:
                self.stats["total_processed"] += 1

            self.process_article(item)

            if limit:
                progress.update(task, advance=1)

            if self.stats["total_processed"] % 100 == 0:
                self._log_progress()

    def _run_parallel(self, start_cursor: str, limit: Optional[int], max_workers: int, batch_size: int, progress, task):
        """Run pipeline in parallel mode with batching."""
        # Load DOI cache ONCE before parallel processing starts
        self._ensure_dois_loaded()

        batch = []

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            articles_generator = self.crossref.fetch_articles(
                filter_string=self.filter_string,
                cursor=start_cursor,
                max_items=limit,
                journal_name=self.journal_name
            )

            for item, cursor in articles_generator:
                batch.append(item)

                if len(batch) >= batch_size:
                    self._process_batch(batch, executor, progress, task, limit)
                    batch = []

            if batch:
                self._process_batch(batch, executor, progress, task, limit)

    def _process_batch(self, batch, executor, progress, task, limit):
        """Process a batch of articles in parallel."""
        futures = [executor.submit(self.process_article, item) for item in batch]

        for future in as_completed(futures):
            with self.stats_lock:
                self.stats["total_processed"] += 1

            if limit:
                progress.update(task, advance=1)

            if self.stats["total_processed"] % 100 == 0:
                self._log_progress()

    def _log_progress(self):
        """Log current progress."""
        logger.info(
            f"Progress: {self.stats['total_processed']} processed, "
            f"{self.stats['successful']} saved, "
            f"{self.stats['abstracts_found']} with abstracts "
            f"({self.stats['abstracts_found']/max(self.stats['successful'], 1)*100:.1f}%)"
        )

    def _print_summary(self):
        """Print collection summary."""
        console.print("\n[bold]Collection Summary[/bold]")
        console.print(f"Total processed: {self.stats['total_processed']}")
        console.print(f"Successfully saved: {self.stats['successful']}")
        console.print(f"Skipped (existing): {self.stats['skipped']}")
        console.print(f"Failed: {self.stats['failed']}")
        console.print(f"\nAbstracts found: {self.stats['abstracts_found']}/{self.stats['successful']}")

        if self.stats['successful'] > 0:
            coverage = self.stats['abstracts_found'] / self.stats['successful'] * 100
            console.print(f"Abstract coverage: {coverage:.1f}%")

        console.print("\nAbstract sources:")
        for source, count in self.stats['abstract_sources'].items():
            console.print(f"  {source}: {count}")

    def run_batch_mode(self, parallel: bool = False, max_workers: int = 10, batch_size: int = 50, date_ranges: list = None):
        """
        Run collection in batch mode with time segmentation.

        Args:
            parallel: Enable parallel processing
            max_workers: Number of parallel workers
            batch_size: Articles per batch
            date_ranges: List of (start_date, end_date) tuples. If None, use from journal config.
        """
        console.print(f"[bold green]Starting {self.journal_name} batch collection[/bold green]")
        console.print(f"Journal: {self.journal_config.name}")
        console.print(f"Filter: {self.filter_string}")
        console.print(f"Contact email: {self.contact_email}")
        console.print(f"Database: {self.db.db_path}")
        console.print(f"Parallel mode: {parallel} (workers: {max_workers})" if parallel else "Serial mode")
        console.print()

        # Use date ranges from config if not provided
        if date_ranges is None:
            date_ranges = self.journal_config.date_ranges
            if date_ranges is None:
                # Default date range if not configured
                date_ranges = [
                    ("2000-01-01", "2025-12-31"),
                ]

        # Create batch tasks
        for start_date, end_date in date_ranges:
            task = self.db.create_batch_task(start_date, end_date)
            logger.info(f"Created batch task: {task.id} ({start_date} to {end_date})")

        console.print(f"[yellow]Created {len(date_ranges)} batch tasks[/yellow]\n")

        # Process each batch task
        while True:
            pending_tasks = self.db.get_pending_batch_tasks()
            if not pending_tasks:
                console.print("[green]All batch tasks completed![/green]")
                break

            for task in pending_tasks:
                console.print(f"[cyan]Processing batch: {task.start_date} to {task.end_date}[/cyan]")
                self.db.update_batch_task(task.id, "running")

                try:
                    self._run_batch_task(task, parallel, max_workers, batch_size)
                    self.db.update_batch_task(task.id, "completed", processed_count=self.stats["successful"])
                    console.print(f"[green]✓ Completed batch: {task.start_date} to {task.end_date}[/green]\n")

                except Exception as e:
                    error_msg = str(e)
                    self.db.update_batch_task(task.id, "failed", error_message=error_msg)
                    console.print(f"[red]✗ Failed batch: {task.start_date} to {task.end_date}[/red]")
                    logger.exception(f"Batch task {task.id} failed")

        # Print final statistics
        stats = self.db.get_batch_task_stats()
        console.print("\n[bold]Batch Collection Summary[/bold]")
        console.print(f"Total batches: {stats['total']}")
        console.print(f"Completed: {stats['completed']}")
        console.print(f"Failed: {stats['failed']}")

    def _run_batch_task(self, task, parallel: bool, max_workers: int, batch_size: int):
        """Process a single batch task for a date range."""
        # Reset stats for this batch
        self.stats = {
            "total_processed": 0,
            "successful": 0,
            "skipped": 0,
            "failed": 0,
            "abstracts_found": 0,
            "abstract_sources": {
                "openalex": 0,
                "semanticscholar": 0,
                "crossref": 0,
                "none": 0
            }
        }

        # Load DOI cache ONCE before processing this batch
        self._ensure_dois_loaded()

        batch = []
        if parallel:
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                for item, cursor in self.crossref.fetch_articles_by_date_range(
                    filter_string=self.filter_string,
                    from_date=task.start_date,
                    until_date=task.end_date,
                    journal_name=self.journal_name
                ):
                    batch.append(item)

                    if len(batch) >= batch_size:
                        self._process_batch(batch, executor, None, None, None)
                        batch = []

                if batch:
                    self._process_batch(batch, executor, None, None, None)
        else:
            for item, cursor in self.crossref.fetch_articles_by_date_range(
                filter_string=self.filter_string,
                from_date=task.start_date,
                until_date=task.end_date,
                journal_name=self.journal_name
            ):
                self.stats["total_processed"] += 1
                self.process_article(item)

                if self.stats["total_processed"] % 100 == 0:
                    self._log_progress()

        logger.info(f"Batch task completed: {task.start_date} to {task.end_date}, processed {self.stats['total_processed']}")
