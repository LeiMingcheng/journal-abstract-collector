import os
import queue
import threading
from pathlib import Path
from typing import Optional, Callable

from sqlalchemy import create_engine, select, Index, text
from sqlalchemy.orm import sessionmaker, Session

from .models import Base, Paper, RawData, Checkpoint, BatchTask
from ..utils.logger import get_logger

logger = get_logger("database")


class Database:
    """Database manager for SQLite operations with thread-safe write queue."""

    def __init__(self, db_path: str = "data/kb.db", enable_write_queue: bool = False):
        """
        Initialize database connection.

        Args:
            db_path: Path to SQLite database file
            enable_write_queue: Enable thread-safe write queue for parallel operations
        """
        self.db_path = db_path
        db_dir = Path(db_path).parent
        db_dir.mkdir(parents=True, exist_ok=True)

        self.engine = create_engine(
            f"sqlite:///{db_path}",
            echo=False,
            pool_size=20 if enable_write_queue else 5,
            max_overflow=10 if enable_write_queue else 0,
            connect_args={
                "timeout": 30,
                "check_same_thread": False
            }
        )

        # Enable WAL mode for concurrent access
        with self.engine.connect() as conn:
            conn.execute(text("PRAGMA journal_mode=WAL"))
            conn.execute(text("PRAGMA busy_timeout=30000"))
            conn.commit()
        self.SessionLocal = sessionmaker(bind=self.engine, expire_on_commit=False)

        self.enable_write_queue = enable_write_queue
        self.write_queue = queue.Queue() if enable_write_queue else None
        self.write_thread = None
        self._stop_event = threading.Event()

        if enable_write_queue:
            self._start_write_thread()

    def _start_write_thread(self):
        """Start background thread for processing write operations."""
        self.write_thread = threading.Thread(target=self._write_worker, daemon=True)
        self.write_thread.start()
        logger.info("Write queue thread started")

    def _write_worker(self):
        """Background worker that processes write operations from queue."""
        while not self._stop_event.is_set():
            try:
                task = self.write_queue.get(timeout=1.0)
                if task is None:
                    break

                operation, args, kwargs = task
                operation(*args, **kwargs)
                self.write_queue.task_done()
            except queue.Empty:
                continue
            except Exception as e:
                logger.error(f"Error in write worker: {e}", exc_info=True)

    def stop_write_queue(self):
        """Stop the write queue and wait for pending operations."""
        if self.enable_write_queue and self.write_thread:
            logger.info("Stopping write queue...")
            self.write_queue.join()
            self._stop_event.set()
            self.write_queue.put(None)
            self.write_thread.join(timeout=10)
            logger.info("Write queue stopped")

    def create_tables(self):
        """Create all tables if they don't exist."""
        Base.metadata.create_all(self.engine)
        logger.info(f"Database tables created/verified at: {self.db_path}")

    def create_indexes(self):
        """Create indexes for optimized queries."""
        with self.engine.connect() as conn:
            Index('idx_papers_abstract_source', Paper.abstract_source).create(conn, checkfirst=True)
            Index('idx_papers_year', Paper.year).create(conn, checkfirst=True)
            Index('idx_papers_journal', Paper.journal_title).create(conn, checkfirst=True)
            logger.info("Database indexes created/verified")

    def get_session(self) -> Session:
        """Get a new database session."""
        return self.SessionLocal()

    def _save_paper_direct(self, paper_data: dict) -> Paper:
        """
        Internal method to save paper directly.

        IMPORTANT: This assumes duplicate checking is done at a higher level
        (e.g., in memory cache). This method will insert new papers without checking
        if they already exist, to avoid database locks during parallel writes.
        """
        with self.get_session() as session:
            doi = paper_data.get("doi")
            if not doi:
                raise ValueError("DOI is required")

            # Direct insert without checking existence (duplicate check done in memory)
            paper = Paper(**paper_data)
            session.add(paper)
            logger.debug(f"Created paper: {doi}")

            session.commit()
            session.refresh(paper)
            return paper

    def save_paper(self, paper_data: dict) -> Optional[Paper]:
        """
        Save or update a paper record (queue-aware).

        Args:
            paper_data: Dictionary containing paper fields

        Returns:
            Saved Paper instance (None if queued)
        """
        if self.enable_write_queue:
            self.write_queue.put((self._save_paper_direct, (paper_data,), {}))
            return None
        else:
            return self._save_paper_direct(paper_data)

    def save_raw_data(self, doi: str, source_name: str, raw_json: dict, http_status: Optional[int] = None):
        """
        Save raw API response data.

        Args:
            doi: Paper DOI
            source_name: API source name (crossref, openalex, etc.)
            raw_json: Raw API response
            http_status: HTTP status code
        """
        with self.get_session() as session:
            raw = RawData(
                doi=doi,
                source_name=source_name,
                raw_json=raw_json,
                http_status=http_status
            )
            session.add(raw)
            session.commit()
            logger.debug(f"Saved raw data: {doi} from {source_name}")

    def get_paper(self, doi: str) -> Optional[Paper]:
        """Get paper by DOI."""
        with self.get_session() as session:
            return session.get(Paper, doi)

    def paper_exists(self, doi: str) -> bool:
        """Check if paper exists in database."""
        with self.get_session() as session:
            return session.get(Paper, doi) is not None

    def get_statistics(self) -> dict:
        """
        Get database statistics.

        Returns:
            Dictionary with various statistics
        """
        with self.get_session() as session:
            total_papers = session.query(Paper).count()

            papers_with_abstract = session.query(Paper).filter(
                Paper.abstract.isnot(None),
                Paper.abstract != ""
            ).count()

            abstract_sources = session.execute(
                select(Paper.abstract_source, Paper)
            ).all()

            source_counts = {}
            for row in abstract_sources:
                source = row[0] if row[0] else "none"
                source_counts[source] = source_counts.get(source, 0) + 1

            coverage_rate = (papers_with_abstract / total_papers * 100) if total_papers > 0 else 0

            return {
                "total_papers": total_papers,
                "papers_with_abstract": papers_with_abstract,
                "coverage_rate": coverage_rate,
                "source_distribution": source_counts
            }

    def save_checkpoint(self, cursor: str, processed_count: int):
        """Save processing checkpoint."""
        with self.get_session() as session:
            checkpoint = Checkpoint(cursor=cursor, processed_count=processed_count)
            session.add(checkpoint)
            session.commit()
            logger.debug(f"Checkpoint saved: cursor={cursor}, processed={processed_count}")

    def get_last_checkpoint(self) -> Optional[tuple[str, int]]:
        """Get the last saved checkpoint."""
        with self.get_session() as session:
            checkpoint = session.query(Checkpoint).order_by(Checkpoint.id.desc()).first()
            if checkpoint:
                return checkpoint.cursor, checkpoint.processed_count
            return None

    def get_all_dois(self) -> set[str]:
        """Get all existing DOIs for caching."""
        with self.get_session() as session:
            result = session.execute(select(Paper.doi)).all()
            return {row[0] for row in result}

    def create_batch_task(self, start_date: str, end_date: str) -> BatchTask:
        """Create a new batch task."""
        with self.get_session() as session:
            task = BatchTask(start_date=start_date, end_date=end_date, status="pending")
            session.add(task)
            session.commit()
            session.refresh(task)
            return task

    def get_pending_batch_tasks(self) -> list[BatchTask]:
        """Get all pending batch tasks."""
        with self.get_session() as session:
            tasks = session.query(BatchTask).filter(BatchTask.status == "pending").all()
            return [task for task in tasks]

    def update_batch_task(self, task_id: int, status: str, processed_count: int = None,
                         total_count: int = None, error_message: str = None):
        """Update batch task status and progress."""
        with self.get_session() as session:
            task = session.get(BatchTask, task_id)
            if task:
                task.status = status
                if processed_count is not None:
                    task.processed_count = processed_count
                if total_count is not None:
                    task.total_count = total_count
                if error_message is not None:
                    task.error_message = error_message
                session.commit()

    def get_batch_task_stats(self) -> dict:
        """Get batch task statistics."""
        with self.get_session() as session:
            total = session.query(BatchTask).count()
            pending = session.query(BatchTask).filter(BatchTask.status == "pending").count()
            running = session.query(BatchTask).filter(BatchTask.status == "running").count()
            completed = session.query(BatchTask).filter(BatchTask.status == "completed").count()
            failed = session.query(BatchTask).filter(BatchTask.status == "failed").count()

            return {
                "total": total,
                "pending": pending,
                "running": running,
                "completed": completed,
                "failed": failed
            }


_db_instance: Optional[Database] = None


def get_database(db_path: str = "data/kb.db") -> Database:
    """Get or create database instance."""
    global _db_instance
    if _db_instance is None:
        _db_instance = Database(db_path)
    return _db_instance
