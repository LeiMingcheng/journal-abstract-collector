import os
from pathlib import Path
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, field

from pydantic_settings import BaseSettings
from pydantic import Field
import yaml


@dataclass
class CrossrefConfig:
    """Crossref API filter configuration."""
    member_id: Optional[int] = None
    issn: Optional[List[str]] = None
    publisher_name: Optional[str] = None
    type: str = "journal-article"

    def build_filter(self) -> str:
        """Build Crossref filter string."""
        filters = []
        if self.member_id:
            filters.append(f"member:{self.member_id}")
        if self.issn:
            for issn in self.issn:
                filters.append(f"issn:{issn}")
        if self.type:
            filters.append(f"type:{self.type}")
        return ",".join(filters)

    def build_filter_with_dates(self, from_date: str, until_date: str) -> str:
        """Build filter string with date range."""
        base_filter = self.build_filter()
        return f"{base_filter},from-pub-date:{from_date},until-pub-date:{until_date}"


@dataclass
class JournalConfig:
    """Journal configuration."""
    key: str
    name: str
    short_name: str
    description: str = ""
    crossref: CrossrefConfig = field(default_factory=CrossrefConfig)
    date_ranges: Optional[List[tuple]] = None


# Cache for loaded journal configurations
_journals_cache: Dict[str, JournalConfig] = {}
_default_journal: Optional[str] = None
_journals_yaml_path: Optional[str] = None


def _load_journals_yaml(config_path: str = "config/journals.yaml") -> dict:
    """Load and parse journals.yaml file."""
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Journal config not found: {config_path}")

    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _ensure_journals_loaded(config_path: str = "config/journals.yaml"):
    """Ensure journal configurations are loaded into cache."""
    global _journals_cache, _default_journal, _journals_yaml_path

    # Reload if path changed or cache empty
    if _journals_yaml_path != config_path or not _journals_cache:
        _journals_cache.clear()
        _journals_yaml_path = config_path

        data = _load_journals_yaml(config_path)
        _default_journal = data.get("default_journal", "aiaa")

        for key, journal_data in data.get("journals", {}).items():
            crossref_data = journal_data.get("crossref", {})
            crossref_config = CrossrefConfig(
                member_id=crossref_data.get("member_id"),
                issn=crossref_data.get("issn"),
                publisher_name=crossref_data.get("publisher_name"),
                type=crossref_data.get("type", "journal-article")
            )

            date_ranges = journal_data.get("date_ranges")
            if date_ranges:
                date_ranges = [tuple(dr) for dr in date_ranges]

            _journals_cache[key] = JournalConfig(
                key=key,
                name=journal_data.get("name", key),
                short_name=journal_data.get("short_name", key.upper()),
                description=journal_data.get("description", ""),
                crossref=crossref_config,
                date_ranges=date_ranges
            )


def load_journal_config(
    journal_key: Optional[str] = None,
    config_path: str = "config/journals.yaml"
) -> JournalConfig:
    """
    Load configuration for a specific journal.

    Args:
        journal_key: Journal identifier (e.g., 'aiaa').
                     If None, uses default_journal from config.
        config_path: Path to journals.yaml

    Returns:
        JournalConfig object

    Raises:
        ValueError: If journal_key not found in config
    """
    _ensure_journals_loaded(config_path)

    # Use default if not specified
    if journal_key is None:
        journal_key = _default_journal

    if journal_key not in _journals_cache:
        available = ", ".join(_journals_cache.keys())
        raise ValueError(
            f"Unknown journal: '{journal_key}'. "
            f"Available journals: {available}"
        )

    return _journals_cache[journal_key]


def list_available_journals(config_path: str = "config/journals.yaml") -> List[JournalConfig]:
    """List all available journal configurations."""
    _ensure_journals_loaded(config_path)
    return list(_journals_cache.values())


def get_default_journal_key(config_path: str = "config/journals.yaml") -> str:
    """Get the default journal key from configuration."""
    _ensure_journals_loaded(config_path)
    return _default_journal


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    contact_email: str = Field(default="", env="CONTACT_EMAIL")
    db_path: str = Field(default="data/kb.db", env="DB_PATH")
    log_level: str = Field(default="INFO", env="LOG_LEVEL")

    crossref_rate: float = Field(default=1.0, env="CROSSREF_RATE")
    openalex_rate: float = Field(default=1.5, env="OPENALEX_RATE")
    semanticscholar_rate: float = Field(default=10.0, env="SEMANTICSCHOLAR_RATE")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


# Global settings instance
settings: Optional[Settings] = None


def get_settings() -> Settings:
    """Get or create settings instance."""
    global settings
    if settings is None:
        settings = Settings()
    return settings


def init_settings():
    """Initialize settings and validate required fields."""
    global settings
    settings = Settings()

    if not settings.contact_email:
        raise ValueError(
            "CONTACT_EMAIL is required. Please set it in .env file.\n"
            "Example: CONTACT_EMAIL=your@example.com"
        )

    return settings
