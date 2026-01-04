from datetime import datetime
from typing import Optional

from sqlalchemy import String, Text, Boolean, Integer, DateTime, JSON
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base class for all database models."""
    pass


class Paper(Base):
    """
    Paper/article model storing metadata and abstracts.

    Primary key is DOI (Digital Object Identifier).
    """
    __tablename__ = "papers"

    doi: Mapped[str] = mapped_column(String(255), primary_key=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    abstract: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    abstract_source: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    journal_title: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    issn: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    volume: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    issue: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    pages: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    authors: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    publisher: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    url_landing: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    url_pdf: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    is_open_access: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True, default=False)
    license: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    oa_source: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __repr__(self) -> str:
        return f"<Paper(doi='{self.doi}', title='{self.title[:50]}...')>"


class RawData(Base):
    """
    Raw JSON data from various APIs for audit and debugging.

    Stores the original API responses for traceability.
    """
    __tablename__ = "raw_data"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    doi: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    source_name: Mapped[str] = mapped_column(String(50), nullable=False)
    raw_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    http_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    def __repr__(self) -> str:
        return f"<RawData(doi='{self.doi}', source='{self.source_name}')>"


class Checkpoint(Base):
    """
    Processing checkpoint for resumable operations.

    Stores cursor positions and processing state for long-running operations.
    """
    __tablename__ = "checkpoints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cursor: Mapped[str] = mapped_column(String(255), nullable=False)
    processed_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    def __repr__(self) -> str:
        return f"<Checkpoint(cursor='{self.cursor}', processed={self.processed_count})>"


class BatchTask(Base):
    """
    Batch task for time-segmented collection.

    Stores date range and progress for each batch to avoid cursor expiration.
    """
    __tablename__ = "batch_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    start_date: Mapped[str] = mapped_column(String(10), nullable=False)  # YYYY-MM-DD
    end_date: Mapped[str] = mapped_column(String(10), nullable=False)  # YYYY-MM-DD
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending, running, completed, failed
    processed_count: Mapped[int] = mapped_column(Integer, default=0)
    total_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __repr__(self) -> str:
        return f"<BatchTask({self.start_date} to {self.end_date}, status={self.status})>"
