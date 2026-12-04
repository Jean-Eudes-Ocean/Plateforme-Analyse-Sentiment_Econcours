"""
main.py — Point d'entrée CLI léger pour exécutions manuelles hors API.
Les orchestrations de production passent par l'API sans mémoire (/collect/posts et /collect/comments)
pilotée par le backend Spring Boot.
"""

from __future__ import annotations

import argparse
import csv
import logging
import sys
from pathlib import Path

if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("main")

from config import FACEBOOK_PAGES, FACEBOOK_GROUPS, MAX_COMMENTS_PER_POST, MAX_POSTS_PER_PAGE
from scraper.page_comments_scraper import run_page_comments_scraping


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Collecteur CLI e-Concours (mode autonome sans mémoire).")
    parser.add_argument("--max", type=int, default=MAX_POSTS_PER_PAGE)
    parser.add_argument("--max-comments", type=int, default=MAX_COMMENTS_PER_POST)
    parser.add_argument("--target", type=int, default=200)
    parser.add_argument("--since-days", type=int, default=0)
    parser.add_argument("--incremental", action="store_true", default=False)
    parser.add_argument("--output-csv", default="", help="Chemin CSV optionnel d'export local.")
    parser.add_argument("--verbose", "-v", action="store_true")
    return parser.parse_args()


def run(args: argparse.Namespace) -> list[dict]:
    if getattr(args, "verbose", False):
        logging.getLogger().setLevel(logging.DEBUG)

    comments = run_page_comments_scraping(
        pages=FACEBOOK_PAGES,
        groups=FACEBOOK_GROUPS,
        max_posts=args.max,
        max_comments_per_post=args.max_comments,
        target_total=args.target,
        since_days=args.since_days,
        incremental=getattr(args, "incremental", False),
    )

    output_csv = getattr(args, "output_csv", "")
    if output_csv and comments:
        out_path = Path(output_csv)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = [
            "id", "source", "page", "post_url", "post_date",
            "keyword", "author", "date", "text",
            "likes", "replies_count", "is_reply", "scraped_at",
        ]
        with out_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(comments)
        log.info(f"Export CLI écrit : {out_path} ({len(comments)} lignes)")

    return comments


if __name__ == "__main__":
    run(parse_args())
