#!/usr/bin/env python3
"""
Export papers from SQLite database to JSON files.

Usage:
    python scripts/export_to_json.py data/aiaa_papers.db --output data/export/aiaa
    python scripts/export_to_json.py data/aiaa_papers.db --output data/export/aiaa --by-decade
"""

import argparse
import json
import sqlite3
from pathlib import Path
from collections import defaultdict


def export_papers(db_path: str, output_dir: str, by_decade: bool = False, by_year: bool = False):
    """
    Export papers from database to JSON files.

    Args:
        db_path: Path to SQLite database
        output_dir: Output directory for JSON files
        by_decade: Split output by decade (1960s, 1970s, etc.)
        by_year: Split output by individual year
    """
    if not Path(db_path).exists():
        print(f"Error: Database not found: {db_path}")
        return 1

    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # Get all papers
    cursor.execute('''
        SELECT doi, title, abstract, abstract_source, journal_title, issn,
               year, volume, issue, pages, authors, publisher, url_landing,
               is_open_access, created_at, updated_at
        FROM papers
        ORDER BY year, doi
    ''')

    papers_by_group = defaultdict(list)
    total_count = 0

    for row in cursor:
        paper = dict(row)
        # Parse authors JSON
        if paper['authors']:
            try:
                paper['authors'] = json.loads(paper['authors'])
            except:
                pass

        year = paper['year']
        total_count += 1

        if by_year and year:
            group_key = str(year)
        elif by_decade and year:
            decade_start = (year // 10) * 10
            group_key = f"{decade_start}s"
        else:
            group_key = "all"

        papers_by_group[group_key].append(paper)

    conn.close()

    # Write JSON files
    for group_key, papers in sorted(papers_by_group.items()):
        if group_key == "all":
            filename = "papers_all.json"
        elif group_key.endswith("s"):
            filename = f"papers_{group_key}.json"
        else:
            filename = f"papers_{group_key}.json"

        filepath = output_path / filename
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(papers, f, ensure_ascii=False, indent=2, default=str)

        print(f"  {filename}: {len(papers)} papers")

    print(f"\nTotal: {total_count} papers exported to {output_dir}")
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="Export papers from SQLite database to JSON files"
    )
    parser.add_argument(
        "database",
        type=str,
        help="Path to SQLite database (e.g., data/aiaa_papers.db)"
    )
    parser.add_argument(
        "--output", "-o",
        type=str,
        default="data/export",
        help="Output directory for JSON files (default: data/export)"
    )
    parser.add_argument(
        "--by-decade",
        action="store_true",
        help="Split output by decade (1960s, 1970s, etc.)"
    )
    parser.add_argument(
        "--by-year",
        action="store_true",
        help="Split output by individual year"
    )

    args = parser.parse_args()

    return export_papers(
        args.database,
        args.output,
        by_decade=args.by_decade,
        by_year=args.by_year
    )


if __name__ == "__main__":
    exit(main())
