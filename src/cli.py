#!/usr/bin/env python3
"""
Command-line interface for the Journal Abstract Collector.
"""

import sys
import argparse
import json
from pathlib import Path

from rich.console import Console
from rich.table import Table

from .utils.config import init_settings, get_settings, load_journal_config, list_available_journals
from .utils.logger import setup_logger, get_logger
from .storage.database import Database, get_database
from .pipeline import JournalPipeline

console = Console()


def cmd_init_db(args):
    """Initialize database tables."""
    try:
        settings = get_settings()

        # Determine database path based on journal
        if args.journal:
            journal_config = load_journal_config(args.journal)
            db_path = f"data/{args.journal}_papers.db"
        else:
            db_path = settings.db_path

        db = get_database(db_path)
        db.create_tables()
        db.create_indexes()

        console.print(f"[green]✓[/green] Database initialized: {db_path}")
        console.print(f"[green]✓[/green] Tables created: papers, raw_data, checkpoints, batch_tasks")
        console.print(f"[green]✓[/green] Indexes created for optimized queries")

    except Exception as e:
        console.print(f"[red]✗[/red] Error initializing database: {e}")
        return 1

    return 0


def cmd_collect(args):
    """Collect journal articles."""
    try:
        settings = get_settings()
        logger = get_logger("cli")

        # Load journal configuration
        journal_config = load_journal_config(args.journal)
        console.print(f"[cyan]Loaded configuration for: {journal_config.name}[/cyan]")

        # Determine database path
        db_path = f"data/{journal_config.key}_papers.db"

        db = Database(db_path, enable_write_queue=args.parallel)

        pipeline = JournalPipeline(
            contact_email=settings.contact_email,
            db=db,
            journal_config=journal_config
        )

        if args.batch_mode:
            # Batch mode: time-segmented collection
            pipeline.run_batch_mode(
                parallel=args.parallel,
                max_workers=args.workers,
                batch_size=args.batch_size
            )
        else:
            # Normal mode
            pipeline.run(
                limit=args.limit,
                start_cursor=args.cursor,
                parallel=args.parallel,
                max_workers=args.workers,
                batch_size=args.batch_size
            )

    except Exception as e:
        console.print(f"[red]✗[/red] Error during collection: {e}")
        logger = get_logger("cli")
        logger.exception("Collection error")
        return 1

    return 0


def cmd_list_journals(args):
    """List all available journal configurations."""
    try:
        journals = list_available_journals()

        table = Table(title="Available Journal Configurations", show_header=True)
        table.add_column("Key", style="cyan")
        table.add_column("Short Name", style="green")
        table.add_column("Full Name")
        table.add_column("Member ID", style="yellow")

        for j in journals:
            member_id = str(j.crossref.member_id) if j.crossref.member_id else "-"
            table.add_row(j.key, j.short_name, j.name, member_id)

        console.print(table)
        console.print("\n[dim]Use --journal <key> with the collect command[/dim]")

    except Exception as e:
        console.print(f"[red]✗[/red] Error listing journals: {e}")
        return 1

    return 0


def cmd_export_json(args):
    """Export database to JSON files."""
    try:
        settings = get_settings()

        # Determine database path
        if args.journal:
            journal_config = load_journal_config(args.journal)
            db_path = f"data/{args.journal}_papers.db"
            export_dir = Path(f"data/export/{args.journal}")
        else:
            db_path = settings.db_path
            export_dir = Path("data/export")

        if not Path(db_path).exists():
            console.print(f"[red]✗[/red] Database not found: {db_path}")
            return 1

        export_dir.mkdir(parents=True, exist_ok=True)

        import sqlite3
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Get date ranges from journal config or use defaults
        if args.journal:
            journal_config = load_journal_config(args.journal)
            date_ranges = journal_config.date_ranges
        else:
            date_ranges = None

        if date_ranges:
            # Export by configured date ranges
            for start_date, end_date in date_ranges:
                start_year = start_date.split("-")[0]
                end_year = end_date.split("-")[0]

                cursor.execute('''
                    SELECT * FROM papers
                    WHERE year >= ? AND year <= ?
                    ORDER BY year, doi
                ''', (int(start_year), int(end_year)))

                papers = []
                for row in cursor:
                    paper = dict(row)
                    if paper['authors']:
                        try:
                            paper['authors'] = json.loads(paper['authors'])
                        except:
                            pass
                    papers.append(paper)

                if papers:
                    filename = f"papers_{start_year}-{end_year}.json"
                    filepath = export_dir / filename
                    with open(filepath, 'w', encoding='utf-8') as f:
                        json.dump(papers, f, ensure_ascii=False, indent=2, default=str)
                    console.print(f"  {filename}: {len(papers)} papers")
        else:
            # Export all papers
            cursor.execute('SELECT * FROM papers ORDER BY year, doi')
            papers = []
            for row in cursor:
                paper = dict(row)
                if paper['authors']:
                    try:
                        paper['authors'] = json.loads(paper['authors'])
                    except:
                        pass
                papers.append(paper)

            filepath = export_dir / "papers_all.json"
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(papers, f, ensure_ascii=False, indent=2, default=str)
            console.print(f"  papers_all.json: {len(papers)} papers")

        conn.close()
        console.print(f"\n[green]✓[/green] Exported to: {export_dir}")

    except Exception as e:
        console.print(f"[red]✗[/red] Error exporting: {e}")
        return 1

    return 0


def cmd_stats(args):
    """Display database statistics."""
    try:
        settings = get_settings()

        # Determine database path
        if args.journal:
            db_path = f"data/{args.journal}_papers.db"
        else:
            db_path = settings.db_path

        if not Path(db_path).exists():
            console.print(f"[red]✗[/red] Database not found: {db_path}")
            return 1

        db = get_database(db_path)
        stats = db.get_statistics()

        table = Table(title=f"Database Statistics: {db_path}", show_header=True)
        table.add_column("Metric", style="cyan")
        table.add_column("Value", style="green")

        table.add_row("Total Papers", str(stats["total_papers"]))
        table.add_row("Papers with Abstract", str(stats["papers_with_abstract"]))
        table.add_row("Abstract Coverage", f"{stats['coverage_rate']:.1f}%")

        console.print(table)

        if stats["source_distribution"]:
            console.print("\n[bold]Abstract Source Distribution:[/bold]")
            for source, count in stats["source_distribution"].items():
                console.print(f"  {source}: {count}")

    except Exception as e:
        console.print(f"[red]✗[/red] Error getting statistics: {e}")
        return 1

    return 0


def main():
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Journal Abstract Collector - 学术期刊摘要采集工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # List available journal configurations
  python -m src.cli list-journals

  # Initialize database for AIAA
  python -m src.cli init-db --journal aiaa

  # Collect 100 articles (test run)
  python -m src.cli collect --journal aiaa --limit 100

  # Collect with parallel processing
  python -m src.cli collect --journal aiaa --limit 1000 --parallel --workers 10

  # Export to JSON
  python -m src.cli export-json --journal aiaa

  # View statistics
  python -m src.cli stats --journal aiaa
        """
    )

    subparsers = parser.add_subparsers(dest="command", help="Command to execute")

    # init-db command
    parser_init = subparsers.add_parser("init-db", help="Initialize database tables")
    parser_init.add_argument(
        "--journal", "-j",
        type=str,
        default=None,
        help="Journal key (e.g., aiaa). Database will be named {journal}_papers.db"
    )

    # list-journals command
    parser_list = subparsers.add_parser("list-journals", help="List available journal configurations")

    # collect command
    parser_collect = subparsers.add_parser("collect", help="Collect journal articles")
    parser_collect.add_argument(
        "--journal", "-j",
        type=str,
        default=None,
        help="Journal key (e.g., aiaa, nature). Use 'list-journals' to see options."
    )
    parser_collect.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of articles to collect (default: all)"
    )
    parser_collect.add_argument(
        "--cursor",
        type=str,
        default="*",
        help="Starting cursor for pagination (default: *)"
    )
    parser_collect.add_argument(
        "--parallel",
        action="store_true",
        help="Enable parallel processing mode"
    )
    parser_collect.add_argument(
        "--workers",
        type=int,
        default=10,
        help="Number of parallel workers (default: 10)"
    )
    parser_collect.add_argument(
        "--batch-size",
        type=int,
        default=50,
        help="Batch size for parallel processing (default: 50)"
    )
    parser_collect.add_argument(
        "--batch-mode",
        action="store_true",
        help="Enable batch mode with time segmentation (solves cursor expiration)"
    )

    # export-json command
    parser_export = subparsers.add_parser("export-json", help="Export database to JSON files")
    parser_export.add_argument(
        "--journal", "-j",
        type=str,
        default=None,
        help="Journal key (e.g., aiaa)"
    )

    # stats command
    parser_stats = subparsers.add_parser("stats", help="Display database statistics")
    parser_stats.add_argument(
        "--journal", "-j",
        type=str,
        default=None,
        help="Journal key (e.g., aiaa)"
    )

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 1

    # Commands that don't need settings initialization
    if args.command == "list-journals":
        return cmd_list_journals(args)

    try:
        settings = init_settings()
        setup_logger(level=settings.log_level)

    except ValueError as e:
        console.print(f"[red]✗[/red] Configuration error: {e}")
        console.print("\n[yellow]Please create a .env file with CONTACT_EMAIL set.[/yellow]")
        console.print("[yellow]Example: cp .env.example .env[/yellow]")
        return 1
    except Exception as e:
        console.print(f"[red]✗[/red] Initialization error: {e}")
        return 1

    commands = {
        "init-db": cmd_init_db,
        "collect": cmd_collect,
        "export-json": cmd_export_json,
        "stats": cmd_stats,
    }

    handler = commands.get(args.command)
    if handler:
        return handler(args)
    else:
        parser.print_help()
        return 1


if __name__ == "__main__":
    sys.exit(main())
