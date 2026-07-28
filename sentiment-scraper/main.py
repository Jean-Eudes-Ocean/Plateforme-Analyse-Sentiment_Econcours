"""
main.py — Point d'entrée principal du scraper de commentaires econcours.

Usage :
  python main.py                                       # collecte standard (1000+ commentaires)
  python main.py --max 300 --max-comments 200          # augmenter les limites
  python main.py --target 2000                         # viser 2000 commentaires
  python main.py --since-days 30                       # uniquement les 30 derniers jours
  python main.py --verbose                             # logs détaillés
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

# ─── Fix encodage UTF-8 pour terminal Windows (PowerShell / cmd) ─────────────
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

# ─── Logging ──────────────────────────────────────────────────────────────────
Path("data/logs").mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("data/logs/scraper.log", encoding="utf-8"),
    ],
)
log = logging.getLogger("main")

# ─── Gestion de la progression ────────────────────────────────────────────────

PROGRESS_FILE = Path("data/logs/progress.json")

# État partagé pour la progression (thread-safe)
_progress_lock = threading.Lock()
_current_progress = {
    "step"     : "Initialisation...",
    "collected": 0,
    "target"   : 0,
    "progress" : 0,
}


def write_progress(step: str, collected: int = 0, target: int = 0, progress: int = 0) -> None:
    """
    Écrit l'avancement dans progress.json (lu par le backend Spring Boot).
    Thread-safe.
    Tranches définies :
      0–5%   : initialisation
      5–40%  : étape 1 — posts (pages + groupes)
      40–80% : étape 2 — commentaires
      80–95% : analyse NLP + import en base
      95–100%: sauvegarde + fin
    """
    data = {
        "step"     : step,
        "collected": collected,
        "target"   : target,
        "progress" : max(0, min(100, progress)),
    }
    with _progress_lock:
        _current_progress.update(data)
    try:
        PROGRESS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception:
        pass


def _scraper_progress_callback(step: str, collected: int, target: int, progress: int) -> None:
    """Callback appelé par le scraper à chaque mise à jour de progression."""
    write_progress(step=step, collected=collected, target=target, progress=progress)


# ─── Imports ──────────────────────────────────────────────────────────────────
from config import FACEBOOK_PAGES, FACEBOOK_GROUPS, MAX_COMMENTS_PER_POST, MAX_POSTS_PER_PAGE
from scraper.page_comments_scraper import run_page_comments_scraping
from scraper.twitter_scraper import run_twitter_scraping


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Scraper de commentaires econcours — collecte TOUS les commentaires "
            "sous les posts econcours des pages et groupes Facebook cibles."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Exemples :
  python main.py
  python main.py --max 300 --max-comments 200 --target 2000
  python main.py --since-days 30
  python main.py --verbose
        """,
    )

    parser.add_argument(
        "--max", type=int, default=MAX_POSTS_PER_PAGE,
        metavar="N",
        help=f"Nombre max de posts à analyser par page/groupe (défaut: {MAX_POSTS_PER_PAGE}).",
    )
    parser.add_argument(
        "--max-comments", type=int, default=MAX_COMMENTS_PER_POST,
        metavar="N",
        help=f"Nombre max de commentaires par post (défaut: {MAX_COMMENTS_PER_POST}).",
    )
    parser.add_argument(
        "--target", type=int, default=1000,
        metavar="N",
        help="Objectif minimum de commentaires à collecter (défaut: 1000).",
    )
    parser.add_argument(
        "--since-days", type=int, default=0,
        metavar="N",
        help=(
            "Ne collecter que les posts/commentaires des N derniers jours "
            "(0 = pas de limite, filtre envoyé nativement à Apify)."
        ),
    )
    parser.add_argument(
        "--output-dir", default="data",
        metavar="DIR",
        help="Répertoire de sortie (défaut: data/).",
    )
    parser.add_argument(
        "--source", type=str, default="facebook",
        choices=["facebook", "twitter", "all"],
        help="Source de collecte (facebook, twitter, all). Défaut: facebook.",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true",
        help="Afficher les logs de débogage.",
    )

    return parser.parse_args()


# ─────────────────────────────────────────────────────────────────────────────
# Collecte et sauvegarde
# ─────────────────────────────────────────────────────────────────────────────

def run(args: argparse.Namespace) -> None:
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    target = args.target

    # ── Dossier de session horodaté ───────────────────────────────────────────
    base_out    = Path(args.output_dir)
    session_ts  = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    session_dir = base_out / "sessions" / session_ts
    (session_dir / "raw").mkdir(parents=True, exist_ok=True)

    csv_path  = session_dir / "raw" / "page_comments.csv"
    json_path = session_dir / "raw" / "page_comments.json"

    log.info(f"📁 Session : {session_dir.resolve()}")
    log.info(f"📄 Pages cibles  : {FACEBOOK_PAGES}")
    log.info(f"📄 Groupes cibles: {FACEBOOK_GROUPS}")
    log.info(f"🎯 Objectif      : {target}+ commentaires")
    if args.since_days > 0:
        log.info(f"⏳ Filtre date   : {args.since_days} derniers jours (filtre natif Apify)")

    # Étape 0 : Initialisation (0–5%)
    write_progress(step="Initialisation...", collected=0, target=target, progress=2)

    # ── Collecte ──────────────────────────────────────────────────────────────
    all_comments = []

    if args.source in ["facebook", "all"]:
        log.info("Démarrage de la collecte Facebook (pages + groupes)...")

        # La progression de 5% à 80% est gérée par la callback dans le scraper.
        # On écrit 5% juste avant de lancer le scraper.
        write_progress(
            step="Étape 1/2 : Recherche des posts econcours (pages officielles + groupes)...",
            collected=0, target=target, progress=5
        )

        try:
            fb_comments = run_page_comments_scraping(
                pages=FACEBOOK_PAGES,
                groups=FACEBOOK_GROUPS,
                max_posts=args.max,
                max_comments_per_post=args.max_comments,
                target_total=target,
                since_days=args.since_days,
                progress_cb=_scraper_progress_callback,  # ← callback temps réel
            )
            all_comments.extend(fb_comments)
            log.info(f"Collecte Facebook terminée : {len(all_comments)} commentaires.")
        except Exception as e:
            log.error(f"Erreur lors de la collecte Facebook : {e}", exc_info=args.verbose)

    if args.source in ["twitter", "all"]:
        log.info("Démarrage de la collecte Twitter...")
        try:
            tw_comments = run_twitter_scraping(
                accounts=["MinFonPub_BF"],
                max_tweets=args.max
            )
            all_comments.extend(tw_comments)
        except Exception as e:
            log.error(f"Erreur lors de la collecte Twitter : {e}", exc_info=args.verbose)

    log.info(f"Total des commentaires collectés (toutes sources) : {len(all_comments)}")

    if not all_comments:
        log.warning("Aucun commentaire collecté.")
        print("\n⚠️  Aucun commentaire collecté. Vérifiez les cookies et la config.")
        write_progress(step="Aucun commentaire collecté.", collected=0, target=target, progress=0)
        return

    # Étape sauvegarde (80–95%)
    write_progress(
        step=f"Étape 2/2 : Sauvegarde de {len(all_comments)} commentaires...",
        collected=len(all_comments), target=target, progress=85
    )

    # ── Sauvegarde CSV ────────────────────────────────────────────────────────
    fieldnames = [
        "id", "source", "page", "post_url", "post_date",
        "keyword", "author", "date", "text",
        "likes", "replies_count", "is_reply", "scraped_at",
    ]
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(all_comments)

    # Copier vers un emplacement prédictible pour le backend
    import shutil
    latest_csv_path = Path("data/processed/latest_scrape.csv")
    latest_csv_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(csv_path, latest_csv_path)

    # ── Sauvegarde JSON ───────────────────────────────────────────────────────
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(all_comments, f, ensure_ascii=False, indent=2)

    total = len(all_comments)
    log.info(f"✓ {total} commentaires sauvegardés.")

    # Fin (95–100%)
    write_progress(
        step=f"✅ Terminé ! {total} commentaires collectés et sauvegardés.",
        collected=total, target=target, progress=100
    )

    print(f"\n✅  {total} commentaires collectés et sauvegardés.")
    print(f"   📁 Session : {session_dir}")
    print(f"   📄 CSV     : {csv_path}")
    print(f"   📄 JSON    : {json_path}")

    if total < target:
        print(f"\n   ⚠️  Objectif non atteint ({total} < {target}).")
        print(f"   → Essayez : python main.py --max {args.max * 2} --max-comments {args.max_comments}")
    else:
        print(f"\n   🎯 Objectif atteint ! ({total} >= {target} commentaires)")


# ─────────────────────────────────────────────────────────────────────────────
# Entrée principale
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    args = parse_args()
    run(args)
