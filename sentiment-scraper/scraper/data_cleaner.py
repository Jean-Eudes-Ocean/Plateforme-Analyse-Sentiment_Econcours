"""
scraper/data_cleaner.py
────────────────────────
Nettoyage, normalisation et déduplication des données brutes collectées
par les scrapers Twitter et Facebook.

Étapes de nettoyage appliquées :
  1. Suppression des doublons (sur l'ID ou le texte normalisé).
  2. Nettoyage du texte : URLs, mentions, hashtags, emojis, espaces.
  3. Filtrage des posts vides ou trop courts.
  4. Détection de langue (optionnelle via langdetect).
  5. Ajout d'un champ 'text_clean' (texte prêt pour le NLP).
"""

from __future__ import annotations

import hashlib
import logging
import re
import unicodedata
from typing import Any

log = logging.getLogger("data_cleaner")

# ── Détection de langue (optionnelle) ─────────────────────────────────────────
try:
    from langdetect import detect as _detect_lang
    HAS_LANGDETECT = True
except ImportError:
    HAS_LANGDETECT = False
    log.debug("langdetect non disponible — détection de langue désactivée.")

# ── Longueur minimale d'un texte exploitable ──────────────────────────────────
MIN_TEXT_LENGTH = 15


# ─────────────────────────────────────────────────────────────────────────────
# Fonctions de nettoyage texte
# ─────────────────────────────────────────────────────────────────────────────

def remove_urls(text: str) -> str:
    """Supprime les URLs (http, https, www, t.co, fb.me…)."""
    pattern = r"http\S+|www\.\S+|t\.co/\S+|fb\.me/\S+"
    return re.sub(pattern, "", text, flags=re.IGNORECASE)


def remove_mentions(text: str) -> str:
    """Supprime les mentions @utilisateur."""
    return re.sub(r"@\w+", "", text)


def remove_hashtags(text: str, keep_word: bool = True) -> str:
    """
    Supprime le # mais conserve le mot (keep_word=True).
    Ex: '#eConcours' → 'eConcours'
    """
    if keep_word:
        return re.sub(r"#(\w+)", r"\1", text)
    return re.sub(r"#\w+", "", text)


def remove_emojis(text: str) -> str:
    """Supprime les emojis et caractères non-imprimables."""
    # Plage Unicode des emojis courants
    emoji_pattern = re.compile(
        "["
        "\U0001F600-\U0001F64F"   # Emoticons
        "\U0001F300-\U0001F5FF"   # Symboles & pictogrammes
        "\U0001F680-\U0001F6FF"   # Transports & cartes
        "\U0001F1E0-\U0001F1FF"   # Drapeaux
        "\U00002702-\U000027B0"
        "\U000024C2-\U0001F251"
        "]+",
        flags=re.UNICODE,
    )
    return emoji_pattern.sub(" ", text)


def normalize_whitespace(text: str) -> str:
    """Remplace les espaces multiples/sauts de ligne par un seul espace."""
    text = re.sub(r"[\r\n\t]+", " ", text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip()


def normalize_arabic(text: str) -> str:
    """
    Normalisation de base pour l'arabe :
    - Suppression du Tatweel (ـ)
    - Normalisation des Alef (أ آ إ → ا)
    - Suppression des diacritiques (Tachkîl)
    """
    # Tatweel
    text = re.sub(r"\u0640", "", text)
    # Alef avec hamza → Alef simple
    text = re.sub(r"[\u0622\u0623\u0625]", "\u0627", text)
    # Diacritiques (Fatha, Damma, Kasra, Shadda, Sukun…)
    diacritics = re.compile(r"[\u064B-\u065F\u0670]")
    text = diacritics.sub("", text)
    return text


def clean_text(text: str) -> str:
    """
    Pipeline complet de nettoyage :
    URL → mentions → hashtags → emojis → arabe → espaces.
    """
    if not isinstance(text, str):
        return ""
    text = remove_urls(text)
    text = remove_mentions(text)
    text = remove_hashtags(text, keep_word=True)
    text = remove_emojis(text)
    text = normalize_arabic(text)
    text = normalize_whitespace(text)
    return text


# ─────────────────────────────────────────────────────────────────────────────
# Déduplication
# ─────────────────────────────────────────────────────────────────────────────

def _text_fingerprint(text: str) -> str:
    """
    Génère une empreinte normalisée du texte pour la déduplication.
    Insensible à la casse et aux espaces supplémentaires.
    """
    normalized = re.sub(r"\s+", " ", text.lower().strip())
    return hashlib.md5(normalized.encode("utf-8")).hexdigest()


def deduplicate(posts: list[dict]) -> list[dict]:
    """
    Supprime les doublons dans une liste de posts.
    Priorité : ID unique, puis empreinte du texte nettoyé.

    Args:
        posts : Liste de posts (dicts avec champs 'id' et 'text').

    Returns:
        Liste sans doublons.
    """
    seen_ids: set[str] = set()
    seen_fingerprints: set[str] = set()
    unique: list[dict] = []

    for post in posts:
        pid = post.get("id", "")
        text = post.get("text_clean", post.get("text", ""))
        fp = _text_fingerprint(text)

        if pid and pid in seen_ids:
            continue
        if fp in seen_fingerprints:
            continue

        if pid:
            seen_ids.add(pid)
        seen_fingerprints.add(fp)
        unique.append(post)

    removed = len(posts) - len(unique)
    if removed > 0:
        log.info(f"Déduplication : {removed} doublons supprimés ({len(unique)} conservés).")
    return unique


# ─────────────────────────────────────────────────────────────────────────────
# Détection de langue
# ─────────────────────────────────────────────────────────────────────────────

def detect_language(text: str) -> str:
    """
    Détecte la langue du texte. Retourne 'fr', 'ar', 'en', etc.
    Retourne '' si la détection échoue ou si langdetect n'est pas installé.
    """
    if not HAS_LANGDETECT or len(text) < 10:
        return ""
    try:
        return _detect_lang(text)
    except Exception:
        return ""


# ─────────────────────────────────────────────────────────────────────────────
# Pipeline principal
# ─────────────────────────────────────────────────────────────────────────────

def process_posts(
    posts: list[dict],
    min_length: int = MIN_TEXT_LENGTH,
    detect_lang: bool = True,
) -> list[dict]:
    """
    Applique le pipeline complet de nettoyage sur une liste de posts.

    Étapes :
      1. Nettoyage du texte → champ 'text_clean'.
      2. Filtrage des textes trop courts.
      3. Déduplication.
      4. Détection de langue (si activée et langdetect disponible).

    Args:
        posts       : Liste brute de posts (Twitter + Facebook).
        min_length  : Longueur minimale du texte nettoyé.
        detect_lang : Si True, détecte la langue de chaque post.

    Returns:
        Liste de posts nettoyés et enrichis.
    """
    log.info(f"Nettoyage de {len(posts)} posts bruts…")

    cleaned = []
    skipped_short = 0

    for post in posts:
        raw_text = post.get("text", "")
        text_clean = clean_text(raw_text)

        if len(text_clean) < min_length:
            skipped_short += 1
            continue

        enriched = {**post, "text_clean": text_clean}

        # Détection de langue si absente
        if detect_lang and not enriched.get("language"):
            enriched["language"] = detect_language(text_clean)

        cleaned.append(enriched)

    log.info(
        f"  → {skipped_short} posts ignorés (texte trop court), "
        f"{len(cleaned)} retenus avant déduplication."
    )

    unique = deduplicate(cleaned)
    log.info(f"Nettoyage terminé — {len(unique)} posts exploitables.")
    return unique


# ─────────────────────────────────────────────────────────────────────────────
# Test rapide
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    samples = [
        {
            "id": "1",
            "source": "twitter",
            "text": "Je viens de m'inscrire sur #eConcours 🎉 super service ! http://t.co/abc",
            "language": "",
        },
        {
            "id": "2",
            "source": "facebook",
            "text": "مشكلة في التسجيل في المنصة الإلكترونية e-Concours ما عرفت ندخل للحساب",
            "language": "",
        },
        {
            "id": "1",  # doublon
            "source": "twitter",
            "text": "Je viens de m'inscrire sur #eConcours 🎉 super service ! http://t.co/abc",
            "language": "",
        },
        {
            "id": "3",
            "source": "twitter",
            "text": "OK",  # trop court → sera filtré
            "language": "",
        },
    ]

    result = process_posts(samples)
    print(f"\n{len(result)} posts après nettoyage :")
    for p in result:
        print(f"  [{p['language']}] {p['text_clean'][:80]}")
