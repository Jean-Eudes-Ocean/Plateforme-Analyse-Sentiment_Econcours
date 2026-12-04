# scraper/__init__.py
"""
Package scraper — Collecteur sans mémoire pour la plateforme
d'analyse de sentiment sur les e-services du ministère.
"""

from scraper.page_comments_scraper import run_page_comments_scraping, PageCommentsScraper

__all__ = [
    "run_page_comments_scraping",
    "PageCommentsScraper",
]
