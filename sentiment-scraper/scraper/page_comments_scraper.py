"""
scraper/page_comments_scraper.py
─────────────────────────────────
Collecte TOUS les commentaires sous les posts econcours des pages et groupes
Facebook cibles (FonctionPublique.bf, AgreBurkinaFaso + groupes dédiés concours).

Stratégie en 2 étapes :
  1. Scraper les posts des PAGES (facebook-posts-scraper) ET les posts des GROUPES
     (facebook-groups-scraper) qui mentionnent econcours / www.econcours.gov.bf.
     → Filtre de date envoyé directement à Apify (pas filtré après coup en Python).
  2. Collecter TOUS les commentaires sous ces posts (facebook-comments-scraper).

Améliorations v2 :
  - actor.call() au lieu de start() + boucle sleep(15) → plus rapide
  - Acteur dédié pour les groupes (facebook-groups-scraper)
  - Filtre de date natif Apify (paramètre 'since' dans run_input)
  - Callback de progression → progress.json mis à jour en continu
  - Un appel Apify par source (pas tout en une seule requête)
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re as _re
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Callable, Optional

from config import (
    FACEBOOK_PAGES,
    FACEBOOK_GROUPS,
    FACEBOOK_COOKIES_FILE,
    KEYWORDS_POST_FILTER,
    MAX_POSTS_PER_PAGE,
    MAX_COMMENTS_PER_POST,
    MIN_COMMENT_LENGTH,
    APIFY_TIMEOUT_SECS,
)

try:
    from apify_client import ApifyClient
    HAS_APIFY = True
except ImportError:
    HAS_APIFY = False

log = logging.getLogger("page_comments_scraper")

# Type alias pour la callback de progression
ProgressCallback = Callable[[str, int, int, int], None]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _since_iso(since_days: int) -> Optional[str]:
    """Retourne une date ISO (UTC) correspondant à 'il y a since_days jours', ou None."""
    if since_days <= 0:
        return None
    cutoff = datetime.now(timezone.utc) - timedelta(days=since_days)
    return cutoff.strftime("%Y-%m-%dT%H:%M:%S.000Z")


class PageCommentsScraper:
    """
    Collecte TOUS les commentaires sous les posts econcours des pages/groupes Facebook.

    Étape 1a : Apify facebook-posts-scraper  → posts des pages officielles
    Étape 1b : Apify facebook-groups-scraper → posts des groupes
    Étape 2  : Apify facebook-comments-scraper → tous les commentaires
    """

    ACTOR_POSTS    = "apify/facebook-posts-scraper"
    ACTOR_GROUPS   = "apify/facebook-groups-scraper"
    ACTOR_COMMENTS = "apify/facebook-comments-scraper"

    def __init__(self, api_token: str | None = None) -> None:
        if not HAS_APIFY:
            raise ImportError("apify-client n'est pas installé. Lancez : pip install apify-client")

        self.token = api_token or os.environ.get("APIFY_API_TOKEN")
        if not self.token:
            log.warning("Aucun TOKEN APIFY fourni. Le scraping échouera.")

        self.client = ApifyClient(self.token)
        log.info("PageCommentsScraper v2 initialisé.")

    # ──────────────────────────────────────────────────────────────────────────
    # Utilitaires
    # ──────────────────────────────────────────────────────────────────────────

    def _load_cookies(self) -> list[dict]:
        """Charge les cookies Facebook depuis le fichier JSON."""
        cookies_path = Path(FACEBOOK_COOKIES_FILE)
        if not cookies_path.exists():
            log.warning(f"Fichier cookies introuvable : {cookies_path.resolve()}.")
            return []
        try:
            with cookies_path.open(encoding="utf-8") as f:
                raw_cookies: list[dict] = json.load(f)
            apify_cookies = [
                {
                    "name"    : c.get("name", ""),
                    "value"   : c.get("value", ""),
                    "domain"  : c.get("domain", ".facebook.com"),
                    "path"    : c.get("path", "/"),
                    "httpOnly": c.get("httpOnly", False),
                    "secure"  : c.get("secure", False),
                }
                for c in raw_cookies if c.get("name")
            ]
            log.info(f"Cookies Facebook chargés : {len(apify_cookies)} cookie(s).")
            return apify_cookies
        except Exception as e:
            log.error(f"Impossible de lire {cookies_path} : {e}")
            return []

    def _run_actor(
        self,
        actor_id: str,
        run_input: dict,
        label: str = "",
        progress_cb: ProgressCallback | None = None,
        progress_start: int = 0,
        progress_end: int = 40,
    ) -> list[dict]:
        """
        Lance un acteur Apify avec actor.call() et retourne les items du dataset.
        Utilise actor.call() qui est synchrone et bloquant côté client
        (pas besoin de boucle sleep manuelle).
        Met à jour la progression toutes les 30s via progress_cb.
        """
        if not self.token:
            return []

        import time
        log.info(f"[{label}] Lancement acteur {actor_id}...")

        try:
            # Lancer l'acteur de façon asynchrone pour pouvoir mettre à jour la progression
            run_info = self.client.actor(actor_id).start(run_input=run_input)
            run_id = run_info.get("id", "?") if isinstance(run_info, dict) else getattr(run_info, "id", "?")
            log.info(f"[{label}] Acteur démarré (ID: {run_id}). En attente des résultats...")

            elapsed = 0
            while True:
                run = self.client.run(run_id).get()
                if not run:
                    break
                status = run.get("status") if isinstance(run, dict) else getattr(run, "status", "UNKNOWN")
                if status not in ["READY", "RUNNING", "STARTING"]:
                    break

                # Interpolation de la progression pendant l'attente
                if progress_cb and elapsed > 0:
                    # Progression linéaire entre progress_start et progress_end
                    # basée sur le temps écoulé (max estimé = APIFY_TIMEOUT_SECS)
                    ratio = min(elapsed / APIFY_TIMEOUT_SECS, 0.95)
                    current_progress = int(progress_start + ratio * (progress_end - progress_start))
                    progress_cb(
                        f"[{label}] En cours... ({elapsed}s écoulées)",
                        0, 0, current_progress
                    )

                time.sleep(15)
                elapsed += 15
                if elapsed % 60 == 0:
                    log.info(f"[{label}] Apify travaille... ({elapsed}s écoulées)")

            # Récupérer l'ID du dataset
            if isinstance(run, dict):
                dataset_id = run.get("defaultDatasetId", "")
            else:
                dataset_id = (
                    getattr(run, "default_dataset_id", None)
                    or getattr(run, "defaultDatasetId", "")
                )

            log.info(f"[{label}] Acteur terminé. Récupération des items...")
            items = list(self.client.dataset(dataset_id).iterate_items())
            log.info(f"[{label}] {len(items)} items récupérés depuis Apify.")
            return items

        except Exception as e:
            log.error(f"[{label}] Erreur Apify : {e}")
            return []

    # ──────────────────────────────────────────────────────────────────────────
    # ÉTAPE 1a : Posts des PAGES officielles
    # ──────────────────────────────────────────────────────────────────────────

    def _fetch_page_posts(
        self,
        pages: list[str],
        max_posts: int,
        since_iso: str | None,
        progress_cb: ProgressCallback | None = None,
    ) -> list[dict]:
        """
        Collecte les posts des PAGES Facebook qui mentionnent econcours.
        Passe 'since' directement à Apify pour filtrer côté serveur.
        Lance un appel Apify par page pour garantir un quota équitable.
        """
        if not pages or not self.token:
            return []

        all_posts: list[dict] = []
        total_pages = len(pages)

        for i, page_url in enumerate(pages):
            cookies = self._load_cookies()
            run_input: dict = {
                "startUrls"   : [{"url": page_url}],
                "resultsLimit": max_posts,
            }
            if cookies:
                run_input["cookies"] = cookies
            if since_iso:
                run_input["since"] = since_iso

            # Progression : 5% → 25% répartis sur toutes les pages
            p_start = 5 + int(i / total_pages * 20)
            p_end   = 5 + int((i + 1) / total_pages * 20)

            label = f"Étape 1a — Page {i+1}/{total_pages}"
            items = self._run_actor(
                actor_id=self.ACTOR_POSTS,
                run_input=run_input,
                label=label,
                progress_cb=progress_cb,
                progress_start=p_start,
                progress_end=p_end,
            )

            matched = self._filter_econcours_posts(items, page_url)
            all_posts.extend(matched)
            log.info(f"[Étape 1a] Page {i+1}/{total_pages} : {len(matched)} posts econcours trouvés.")

        return all_posts

    # ──────────────────────────────────────────────────────────────────────────
    # ÉTAPE 1b : Posts des GROUPES
    # ──────────────────────────────────────────────────────────────────────────

    def _fetch_group_posts(
        self,
        groups: list[str],
        max_posts: int,
        since_iso: str | None,
        progress_cb: ProgressCallback | None = None,
    ) -> list[dict]:
        """
        Collecte les posts des GROUPES Facebook (acteur dédié).
        Lance un appel Apify par groupe.
        """
        if not groups or not self.token:
            return []

        all_posts: list[dict] = []
        total_groups = len(groups)

        for i, group_url in enumerate(groups):
            cookies = self._load_cookies()
            run_input: dict = {
                "startUrls"   : [{"url": group_url}],
                "resultsLimit": max_posts,
            }
            if cookies:
                run_input["cookies"] = cookies
            if since_iso:
                run_input["since"] = since_iso

            # Progression : 25% → 40%
            p_start = 25 + int(i / total_groups * 15)
            p_end   = 25 + int((i + 1) / total_groups * 15)

            label = f"Étape 1b — Groupe {i+1}/{total_groups}"
            items = self._run_actor(
                actor_id=self.ACTOR_GROUPS,
                run_input=run_input,
                label=label,
                progress_cb=progress_cb,
                progress_start=p_start,
                progress_end=p_end,
            )

            matched = self._filter_econcours_posts(items, group_url)
            all_posts.extend(matched)
            log.info(f"[Étape 1b] Groupe {i+1}/{total_groups} : {len(matched)} posts econcours trouvés.")

        return all_posts

    # ──────────────────────────────────────────────────────────────────────────
    # Filtrage des posts econcours
    # ──────────────────────────────────────────────────────────────────────────

    def _filter_econcours_posts(self, items: list[dict], source_url: str) -> list[dict]:
        """Filtre les items Apify pour ne garder que les posts mentionnant econcours."""
        matched: list[dict] = []
        for item in items:
            text = item.get("text", "") or item.get("body", "") or ""
            post_url = item.get("url") or item.get("postUrl") or ""

            if not text or not post_url:
                continue

            text_lower = text.lower()
            is_econcours = any(kw.lower() in text_lower for kw in KEYWORDS_POST_FILTER)

            if is_econcours:
                comments_count = int(item.get("comments") or item.get("commentsCount") or 0)
                matched.append({
                    "url"           : post_url,
                    "text"          : text.strip()[:200],
                    "page"          : source_url,
                    "comments_count": comments_count,
                    "date"          : item.get("time") or item.get("date") or "",
                    "likes"         : int(item.get("likes") or item.get("likesCount") or 0),
                })

        # Trier par nombre de commentaires (les plus commentés en premier)
        matched.sort(key=lambda p: p.get("comments_count", 0), reverse=True)
        return matched

    # ──────────────────────────────────────────────────────────────────────────
    # ÉTAPE 2 : Commentaires
    # ──────────────────────────────────────────────────────────────────────────

    def _fetch_all_comments(
        self,
        post_urls: list[str],
        max_comments_per_post: int,
        post_meta: dict[str, dict] | None,
        since_iso: str | None,
        progress_cb: ProgressCallback | None = None,
    ) -> list[dict]:
        """
        Récupère TOUS les commentaires des posts donnés via facebook-comments-scraper.
        Le filtre de date (since_iso) est passé à Apify nativement.
        """
        if not self.token or not post_urls:
            return []

        run_input: dict = {
            "startUrls"            : [{"url": url} for url in post_urls],
            "resultsLimit"         : max_comments_per_post,
            "includeNestedComments": True,
        }
        if since_iso:
            run_input["since"] = since_iso

        label = f"Étape 2 — Commentaires ({len(post_urls)} posts)"
        items = self._run_actor(
            actor_id=self.ACTOR_COMMENTS,
            run_input=run_input,
            label=label,
            progress_cb=progress_cb,
            progress_start=40,
            progress_end=78,
        )

        all_comments: list[dict] = []
        seen_ids: set[str] = set()

        for item in items:
            text = (
                item.get("text", "")
                or item.get("comment", "")
                or item.get("body", "")
                or ""
            ).strip()

            if not text or len(text) < MIN_COMMENT_LENGTH:
                continue

            uid = item.get("id") or hashlib.md5(text.encode("utf-8")).hexdigest()
            if uid in seen_ids:
                continue
            seen_ids.add(uid)

            post_url = item.get("postUrl") or item.get("url") or ""
            meta = {}
            if post_meta:
                for known_url, m in post_meta.items():
                    if known_url in post_url or post_url in known_url:
                        meta = m
                        break

            all_comments.append(self._normalize_comment(item, meta))

        log.info(f"[Étape 2] {len(all_comments)} commentaires collectés au total.")
        return all_comments

    @staticmethod
    def _normalize_comment(raw: dict, meta: dict) -> dict:
        """Normalise un commentaire en structure CSV standard."""
        text = (
            raw.get("text", "")
            or raw.get("comment", "")
            or raw.get("body", "")
            or ""
        ).strip()
        uid = raw.get("id") or hashlib.md5(text.encode("utf-8")).hexdigest()

        post_url = raw.get("postUrl") or raw.get("url") or ""
        page = meta.get("page", "")
        if not page and "facebook.com" in post_url:
            parts = post_url.split("facebook.com/")
            if len(parts) > 1:
                page = parts[1].split("/")[0]

        return {
            "id"           : uid,
            "source"       : "facebook_page_comment",
            "page"         : page,
            "post_url"     : post_url,
            "post_date"    : meta.get("date", ""),
            "keyword"      : "econcours",
            "author"       : (
                raw.get("profileName")
                or raw.get("authorName")
                or raw.get("name")
                or "Anonyme"
            ),
            "date"         : (
                raw.get("date")
                or raw.get("time")
                or raw.get("timestamp")
                or raw.get("createdAt")
                or ""
            ),
            "text"         : text,
            "likes"        : int(raw.get("likesCount") or raw.get("likes") or 0),
            "replies_count": int(raw.get("repliesCount") or raw.get("replies") or 0),
            "is_reply"     : bool(raw.get("parentCommentId") or raw.get("isReply") or False),
            "scraped_at"   : _now_iso(),
        }

    # ──────────────────────────────────────────────────────────────────────────
    # Point d'entrée principal
    # ──────────────────────────────────────────────────────────────────────────

    def run(
        self,
        pages: list[str] = FACEBOOK_PAGES,
        groups: list[str] = FACEBOOK_GROUPS,
        max_posts: int = MAX_POSTS_PER_PAGE,
        max_comments_per_post: int = MAX_COMMENTS_PER_POST,
        target_total: int = 1000,
        since_days: int = 0,
        progress_cb: ProgressCallback | None = None,
    ) -> list[dict]:
        """
        Lance le scraping en 2 étapes :
          1a. Posts des pages officielles (facebook-posts-scraper)
          1b. Posts des groupes Facebook (facebook-groups-scraper)
          2.  Commentaires de tous ces posts (facebook-comments-scraper)

        since_days : 0 = toute la période. >0 = X derniers jours.
                     Le filtre est passé NATIVEMENT à Apify (plus efficace).
        progress_cb: callback(step_msg, collected, target, progress_pct)
        """
        log.info("=" * 60)
        log.info("COLLECTE DES COMMENTAIRES ECONCOURS v2")
        log.info(f"Pages cibles  : {pages}")
        log.info(f"Groupes cibles: {groups}")
        log.info(f"Objectif      : {target_total}+ commentaires")
        if since_days > 0:
            log.info(f"Filtre date   : Posts des {since_days} derniers jours (filtre natif Apify)")
        log.info("=" * 60)

        # Calculer la date de coupure pour Apify
        since_iso = _since_iso(since_days)

        def _cb(msg: str, collected: int = 0, target: int = 0, pct: int = 0) -> None:
            log.info(msg)
            if progress_cb:
                progress_cb(msg, collected, target, pct)

        _cb("Étape 1 : Recherche des posts econcours...", 0, target_total, 5)

        # ── Étape 1a : Pages officielles ─────────────────────────────────────
        page_posts = self._fetch_page_posts(
            pages=pages,
            max_posts=max_posts,
            since_iso=since_iso,
            progress_cb=lambda m, c, t, p: _cb(m, c, t, p),
        )
        log.info(f"Posts econcours (pages) : {len(page_posts)}")

        # ── Étape 1b : Groupes ────────────────────────────────────────────────
        group_posts = self._fetch_group_posts(
            groups=groups,
            max_posts=max_posts,
            since_iso=since_iso,
            progress_cb=lambda m, c, t, p: _cb(m, c, t, p),
        )
        log.info(f"Posts econcours (groupes) : {len(group_posts)}")

        # Fusionner et dédupliquer
        all_posts = page_posts + group_posts
        seen_urls: set[str] = set()
        unique_posts: list[dict] = []
        for p in all_posts:
            if p["url"] not in seen_urls:
                seen_urls.add(p["url"])
                unique_posts.append(p)

        if not unique_posts:
            log.error("Aucun post econcours trouvé. Vérifiez les cookies et les sources cibles.")
            _cb("Aucun post trouvé.", 0, target_total, 5)
            return []

        log.info(f"Total posts uniques : {len(unique_posts)}")
        for i, p in enumerate(unique_posts[:5], 1):
            log.info(
                f"  {i}. [{p.get('comments_count', 0)} cmts] "
                f"{p['url'][:80]} — {p['text'][:60]}..."
            )

        _cb(
            f"Étape 2 : Collecte des commentaires ({len(unique_posts)} posts)...",
            0, target_total, 40
        )

        # Mapping url → meta
        post_meta = {
            p["url"]: {"page": p.get("page", ""), "date": p.get("date", "")}
            for p in unique_posts
        }
        post_urls = [p["url"] for p in unique_posts]

        # ── Étape 2 : Commentaires ────────────────────────────────────────────
        comments = self._fetch_all_comments(
            post_urls=post_urls,
            max_comments_per_post=max_comments_per_post,
            post_meta=post_meta,
            since_iso=since_iso,
            progress_cb=lambda m, c, t, p: _cb(m, c, t, p),
        )

        _cb(
            f"Collecte terminée : {len(comments)} commentaires.",
            len(comments), target_total, 80
        )

        log.info(f"✓ Total commentaires collectés : {len(comments)}")
        if len(comments) < target_total:
            log.warning(
                f"⚠️  Objectif non atteint ({len(comments)} < {target_total}). "
                "Augmentez MAX_POSTS_PER_PAGE ou MAX_COMMENTS_PER_POST dans config.py."
            )
        else:
            log.info(f"✅ Objectif atteint : {len(comments)} >= {target_total} commentaires !")

        return comments


# ─────────────────────────────────────────────────────────────────────────────
# Fonction publique
# ─────────────────────────────────────────────────────────────────────────────

def run_page_comments_scraping(
    pages: list[str] = FACEBOOK_PAGES,
    groups: list[str] = FACEBOOK_GROUPS,
    max_posts: int = MAX_POSTS_PER_PAGE,
    max_comments_per_post: int = MAX_COMMENTS_PER_POST,
    target_total: int = 1000,
    since_days: int = 0,
    progress_cb: ProgressCallback | None = None,
) -> list[dict]:
    """
    Lance la collecte complète des commentaires econcours.

    Paramètres :
      pages                : URLs des pages Facebook officielles
      groups               : URLs des groupes Facebook
      max_posts            : nombre max de posts par page/groupe
      max_comments_per_post: nombre max de commentaires par post
      target_total         : objectif minimum de commentaires
      since_days           : 0 = tout, >0 = X derniers jours (filtre natif Apify)
      progress_cb          : callback(step_msg, collected, target, progress_pct)
    """
    from dotenv import load_dotenv
    load_dotenv()

    scraper = PageCommentsScraper()
    return scraper.run(
        pages=pages,
        groups=groups,
        max_posts=max_posts,
        max_comments_per_post=max_comments_per_post,
        target_total=target_total,
        since_days=since_days,
        progress_cb=progress_cb,
    )


if __name__ == "__main__":
    import sys
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

    import logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[logging.StreamHandler(sys.stdout)],
    )

    from dotenv import load_dotenv
    load_dotenv()

    if not os.environ.get("APIFY_API_TOKEN"):
        print("⚠️ Créez un fichier .env contenant APIFY_API_TOKEN=votre_cle pour tester.")
    else:
        results = run_page_comments_scraping(target_total=1000)
        print(f"\n✅ {len(results)} commentaires collectés.")
        for c in results[:5]:
            print(f"\n  [{c['date']}] {c['author']} (page: {c['page']})")
            print(f"  ❤️ {c['likes']}  |  {c['text'][:100]}...")
