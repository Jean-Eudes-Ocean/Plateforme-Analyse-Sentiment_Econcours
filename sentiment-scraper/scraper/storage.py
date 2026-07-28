"""
scraper/storage.py
───────────────────
Sauvegarde des posts collectés en CSV et JSON.
Gère l'incrémentation (ajout aux fichiers existants sans écraser).

Formats :
  - CSV  : compatible Excel, pandas, et le back-end Spring Boot.
  - JSON : format intermédiaire pour l'API FastAPI du modèle NLP.
"""

from __future__ import annotations

import csv
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

log = logging.getLogger("storage")

# Champs communs aux deux sources (Twitter + Facebook)
COMMON_FIELDS = [
    "id",
    "source",
    "keyword",
    "author",
    "date",
    "text",
    "text_clean",
    "likes",
    "retweets",
    "replies",
    "comments",
    "shares",
    "url",
    "language",
    "scraped_at",
    "sentiment",          # sera rempli après analyse NLP
    "sentiment_score",    # score de confiance
]


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _ensure_dir(path: str | Path) -> Path:
    """Crée le répertoire parent si nécessaire."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _normalize_post(post: dict) -> dict:
    """
    Garantit que tous les champs COMMON_FIELDS existent dans le dict.
    Les champs manquants sont mis à une valeur par défaut.
    """
    defaults: dict[str, Any] = {
        "id"              : "",
        "source"          : "",
        "keyword"         : "",
        "author"          : "",
        "date"            : "",
        "text"            : "",
        "text_clean"      : "",
        "likes"           : 0,
        "retweets"        : 0,
        "replies"         : 0,
        "comments"        : 0,
        "shares"          : 0,
        "url"             : "",
        "language"        : "",
        "scraped_at"      : "",
        "sentiment"       : "",
        "sentiment_score" : None,
    }
    return {**defaults, **post}


# ─────────────────────────────────────────────────────────────────────────────
# Sauvegarde CSV
# ─────────────────────────────────────────────────────────────────────────────

def save_to_csv(
    posts: list[dict],
    filepath: str | Path,
    append: bool = True,
) -> Path:
    """
    Sauvegarde les posts dans un fichier CSV.

    Args:
        posts    : Liste de posts (dicts).
        filepath : Chemin du fichier CSV de destination.
        append   : Si True, ajoute aux données existantes (sans dupliquer).
                   Si False, écrase le fichier.

    Returns:
        Chemin absolu du fichier écrit.
    """
    path = _ensure_dir(filepath)
    normalized = [_normalize_post(p) for p in posts]

    # Lecture des IDs déjà présents pour éviter les doublons en mode append
    existing_ids: set[str] = set()
    if append and path.exists():
        try:
            with path.open("r", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    if row.get("id"):
                        existing_ids.add(row["id"])
        except Exception as e:
            log.warning(f"Lecture CSV existant échouée : {e}")

    # Filtrage des doublons
    new_posts = [p for p in normalized if p["id"] not in existing_ids]

    if not new_posts:
        log.info(f"CSV — aucun nouveau post à écrire dans {path}.")
        return path

    mode = "a" if (append and path.exists()) else "w"
    write_header = not path.exists() or not append

    with path.open(mode, newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=COMMON_FIELDS,
            extrasaction="ignore",  # ignore les champs inattendus
        )
        if write_header:
            writer.writeheader()
        writer.writerows(new_posts)

    log.info(
        f"CSV — {len(new_posts)} posts écrits dans {path} "
        f"({'ajout' if append else 'écrasement'})."
    )
    return path


# ─────────────────────────────────────────────────────────────────────────────
# Sauvegarde JSON
# ─────────────────────────────────────────────────────────────────────────────

def save_to_json(
    posts: list[dict],
    filepath: str | Path,
    append: bool = True,
    indent: int = 2,
) -> Path:
    """
    Sauvegarde les posts dans un fichier JSON (liste de dicts).

    Args:
        posts    : Liste de posts.
        filepath : Chemin du fichier JSON.
        append   : Si True, fusionne avec les données existantes.
        indent   : Indentation JSON (2 pour lisibilité).

    Returns:
        Chemin absolu du fichier écrit.
    """
    path = _ensure_dir(filepath)
    normalized = [_normalize_post(p) for p in posts]

    existing: list[dict] = []
    existing_ids: set[str] = set()

    if append and path.exists():
        try:
            with path.open("r", encoding="utf-8") as f:
                existing = json.load(f)
                existing_ids = {p.get("id", "") for p in existing}
        except Exception as e:
            log.warning(f"Lecture JSON existant échouée : {e}")

    new_posts = [p for p in normalized if p.get("id", "") not in existing_ids]
    merged = existing + new_posts

    with path.open("w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=indent)

    log.info(
        f"JSON — {len(new_posts)} nouveaux posts, "
        f"{len(merged)} au total dans {path}."
    )
    return path


# ─────────────────────────────────────────────────────────────────────────────
# Sauvegarde combinée (CSV + JSON)
# ─────────────────────────────────────────────────────────────────────────────

def save_all(
    twitter_posts: list[dict],
    facebook_posts: list[dict],
    csv_twitter: str = "data/raw/twitter_posts.csv",
    csv_facebook: str = "data/raw/facebook_posts.csv",
    csv_combined: str = "data/processed/combined_posts.csv",
    json_twitter: str = "data/raw/twitter_posts.json",
    json_facebook: str = "data/raw/facebook_posts.json",
    json_combined: str = "data/processed/combined_posts.json",
    append: bool = True,
) -> dict[str, Path]:
    """
    Sauvegarde l'ensemble des données collectées.

    Returns:
        Dictionnaire des chemins écrits.
    """
    paths: dict[str, Path] = {}

    if twitter_posts:
        paths["csv_twitter"]  = save_to_csv(twitter_posts,  csv_twitter,  append)
        paths["json_twitter"] = save_to_json(twitter_posts, json_twitter, append)

    if facebook_posts:
        paths["csv_facebook"]  = save_to_csv(facebook_posts,  csv_facebook,  append)
        paths["json_facebook"] = save_to_json(facebook_posts, json_facebook, append)

    combined = twitter_posts + facebook_posts
    if combined:
        paths["csv_combined"]  = save_to_csv(combined,  csv_combined,  append)
        paths["json_combined"] = save_to_json(combined, json_combined, append)

    return paths


# ─────────────────────────────────────────────────────────────────────────────
# Rapport de collecte
# ─────────────────────────────────────────────────────────────────────────────

def generate_report(
    twitter_posts: list[dict],
    facebook_posts: list[dict],
    output_path: str = "data/reports/scraping_report.json",
) -> Path:
    """
    Génère un rapport JSON résumant la session de collecte.

    Contenu :
      - Date/heure de la session.
      - Nombre de posts par source et par mot-clé.
      - Langues détectées.
    """
    from collections import Counter

    all_posts = twitter_posts + facebook_posts

    kw_counts = Counter(p.get("keyword", "") for p in all_posts)
    lang_counts = Counter(p.get("language", "unknown") for p in all_posts)
    source_counts = Counter(p.get("source", "") for p in all_posts)

    report = {
        "generated_at"   : datetime.now(timezone.utc).isoformat(),
        "total_posts"    : len(all_posts),
        "by_source"      : dict(source_counts),
        "by_keyword"     : dict(kw_counts),
        "by_language"    : dict(lang_counts),
        "twitter_count"  : len(twitter_posts),
        "facebook_count" : len(facebook_posts),
    }

    path = _ensure_dir(output_path)
    with path.open("w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    log.info(f"Rapport de scraping généré : {path}")
    return path


# ─────────────────────────────────────────────────────────────────────────────
# Test rapide
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    dummy = [
        {
            "id"       : "t001",
            "source"   : "twitter",
            "keyword"  : "e-Concours",
            "author"   : "user123",
            "date"     : "2024-03-15T10:30:00Z",
            "text"     : "Super plateforme e-Concours, inscription facile !",
            "text_clean": "Super plateforme eConcours inscription facile",
            "likes"    : 12,
            "language" : "fr",
            "scraped_at": datetime.now(timezone.utc).isoformat(),
        }
    ]

    save_all(
        twitter_posts=dummy,
        facebook_posts=[],
        append=False,
    )
    print("Test de sauvegarde réussi.")
