# scraper/__init__.py
"""
Package scraper — Module de collecte de données pour la plateforme
d'analyse de sentiment sur les e-services du ministère.

Composants :
  - page_comments_scraper : Collecte TOUS les commentaires sous les posts econcours
                            des pages Facebook cibles (FonctionPublique.bf + AgreBurkinaFaso).
  - data_cleaner          : Nettoyage et déduplication.
  - storage               : Persistance CSV + JSON.
"""

from scraper.page_comments_scraper import run_page_comments_scraping, PageCommentsScraper
from scraper.data_cleaner          import process_posts, clean_text
from scraper.storage               import save_all, save_to_csv, save_to_json

__all__ = [
    "run_page_comments_scraping",
    "PageCommentsScraper",
    "process_posts",
    "clean_text",
    "save_all",
    "save_to_csv",
    "save_to_json",
]
