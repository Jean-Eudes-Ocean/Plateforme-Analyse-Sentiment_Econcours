"""
scraper/page_comments_scraper.py
─────────────────────────────────
Collecte les commentaires sous les posts e-Concours des pages Facebook cibles
(FonctionPublique.bf, AgreBurkinaFaso) via les acteurs Apify.

Phase 1 (refonte v2) :
  - Schémas d'entrée valides uniquement :
    * apify/facebook-posts-scraper    : startUrls, resultsLimit (par page), onlyPostsNewerThan
    * apify/facebook-comments-scraper : startUrls, resultsLimit, includeNestedComments=False,
                                        viewOption="RECENT_ACTIVITY"
  - Suppression des paramètres ignorés (postUrls, maxComments, commentsPerPost, commentsSortType, since).
  - Plafonds de sécurité : max 5 posts les plus récents, resultsLimit <= 40/post (max_items=200),
    timeout_secs=600 et plafond de coût max_total_charge_usd=0.30.
  - Correction des bugs B1 (duplication x2), B2 (page="cache"), L540 (md5 texte seul), B3 (groupes).
"""

from __future__ import annotations

import hashlib
import inspect
import json
import logging
import os
import re as _re
import threading
import time
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Optional

from config import (
    FACEBOOK_PAGES,
    FACEBOOK_GROUPS,
    FACEBOOK_COOKIES_FILE,
    KEYWORDS_POST_FILTER,
    KEYWORDS_STRONG,
    EXCLUDE_POST_KEYWORDS,
    MAX_POSTS_PER_PAGE,
    MAX_COMMENTS_PER_POST,
    MIN_COMMENT_LENGTH,
)

# Filtres regex de bruit pour éliminer le spam et les commentaires sans valeur NLP
RE_PRAYER = _re.compile(
    r"^(amen|merci seigneur|que dieu vous benisse|dieu merci|gloire a dieu|inshallah|inchallah|amine|amen amen|alhamdoulilah|baraka allah)[.!\s]*$",
    _re.IGNORECASE,
)
RE_CONGRATS = _re.compile(
    r"^(f[ée]licitations|bravo|congratulations)[.!\s]*(mon fr[èe]re|ma soeur|mon ami|les gars|[àa] tous|aux admis|adjudant|capitaine|docteur)?[.!\s]*$",
    _re.IGNORECASE,
)
RE_SPAM_STRONG = _re.compile(
    r"\b(pr[êe]t d['’\s]argent|gagnez de l['’\s]argent|crypto|bitcoin|investissez|rejoignez le groupe|disponible [àa] ouaga|prix en pv|contactez[- ]moi au \d|contactez le \d{2})\b",
    _re.IGNORECASE,
)
RE_SPAM_SIGNALS = (
    _re.compile(r"\bwhatsapp\b", _re.IGNORECASE),
    _re.compile(r"\b(inbox|en pv|message priv[ée])\b", _re.IGNORECASE),
    _re.compile(r"\b(vente de|tarif|prix|promo|promotion|livraison|commander|boutique)\b", _re.IGNORECASE),
    _re.compile(r"(?:\+?226[\s.-]?\d{2}|\b\d{2}(?:[\s.-]?\d{2}){3}\b)"),
)


def _is_commercial_spam(text: str) -> bool:
    """Rejette le spam commercial explicite ou la co-occurrence de >= 2 signaux marchands."""
    if not text:
        return False
    if RE_SPAM_STRONG.search(text):
        return True
    matched_signals = sum(1 for pattern in RE_SPAM_SIGNALS if pattern.search(text))
    return matched_signals >= 2

try:
    from apify_client import ApifyClient
    HAS_APIFY = True
except ImportError:
    HAS_APIFY = False

log = logging.getLogger("page_comments_scraper")

# Type alias pour la callback de progression
ProgressCallback = Callable[[str, int, int, int], None]

# Plafonds provisoires Phase 1 (avant bascule complète sur les budgets en base Phase 3/4)
PHASE1_MAX_POSTS_DISCOVERY = 15
PHASE1_MAX_TARGET_POSTS = 5
PHASE1_MAX_COMMENTS_PER_POST = 40
PHASE1_MAX_ITEMS_COMMENTS = 200
PHASE1_TIMEOUT_SECS = 600
PHASE1_MAX_CHARGE_USD = 0.30


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _since_iso(since_days: int) -> Optional[str]:
    """Retourne une date ISO (UTC) correspondant à 'il y a since_days jours', ou None."""
    if since_days <= 0:
        return None
    cutoff = datetime.now(timezone.utc) - timedelta(days=since_days)
    return cutoff.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _parse_iso_dt(date_str: str | None) -> datetime:
    """Parse une date ISO-8601 en datetime UTC pour trier les posts de façon fiable."""
    if not date_str or not isinstance(date_str, str):
        return datetime.min.replace(tzinfo=timezone.utc)
    cleaned = date_str.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)


def _infer_page_from_url(url: str, fallback: str = "") -> str:
    """Déduit l'URL/nom canonique de la page source à partir d'une URL Facebook."""
    u_low = (url or "").lower()
    if "agreburkina" in u_low or "/agre" in u_low:
        return "https://www.facebook.com/AgreBurkinaFaso"
    if "fonctionpublique" in u_low:
        return "https://www.facebook.com/FonctionPublique.bf"
    if "groups/" in u_low:
        return "Facebook (Groupes)"
    if fallback and fallback != "cache":
        return fallback
    if url and "facebook.com/" in url:
        slug = url.split("facebook.com/")[1].split("/")[0]
        if slug and slug not in ("reel", "watch", "share", "photo", "story.php"):
            return f"https://www.facebook.com/{slug}"
    return fallback if fallback and fallback != "cache" else ""


def _compute_comment_uid(raw: dict, post_url: str, text: str) -> str:
    """
    Identifiant unique d'un commentaire : ID natif Facebook/Apify si présent,
    sinon hash SHA256 composite (post + auteur + date + début du texte).
    """
    raw_id = raw.get("id") or raw.get("commentId") or raw.get("legacyId")
    if raw_id:
        return str(raw_id).strip()
    date_part = raw.get("date") or raw.get("time") or raw.get("timestamp") or raw.get("createdAt") or ""
    author_part = raw.get("profileName") or raw.get("authorName") or raw.get("name") or ""
    key = f"{post_url}_{author_part}_{date_part}_{text[:60]}"
    return "fb_" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]


def _redact_run_input(run_input: dict) -> dict:
    """Retourne une copie sûre de run_input pour les logs (masque les cookies)."""
    safe = dict(run_input)
    if "cookies" in safe and isinstance(safe["cookies"], list):
        safe["cookies"] = f"<{len(safe['cookies'])} cookie(s) masqué(s)>"
    return safe


def _extract_run_field(run: Any, snake_name: str, camel_name: str, default: Any = None) -> Any:
    """Lit un champ depuis un dict ou un objet SDK Apify."""
    if isinstance(run, dict):
        return run.get(camel_name, run.get(snake_name, default))
    val = getattr(run, snake_name, None)
    if val is None:
        val = getattr(run, camel_name, default)
    return val if val is not None else default


class PageCommentsScraper:
    """
    Collecte les commentaires sous les posts e-Concours des pages Facebook cibles.

    Étape 1a : Apify facebook-posts-scraper    → posts récents des pages officielles
    Étape 1b : Apify facebook-groups-scraper   → désactivé par défaut (ENABLE_FACEBOOK_GROUPS=true requis)
    Étape 2  : Apify facebook-comments-scraper → commentaires récents des 5 posts les plus récents
    """

    ACTOR_POSTS    = "apify/facebook-posts-scraper"
    ACTOR_GROUPS   = "apify/facebook-groups-scraper"
    ACTOR_COMMENTS = "apify/facebook-comments-scraper"

    def __init__(self, api_token: str | None = None) -> None:
        if not HAS_APIFY:
            raise ImportError("apify-client n'est pas installé. Lancez : pip install apify-client")

        try:
            from dotenv import load_dotenv
            load_dotenv()
            load_dotenv(Path(__file__).resolve().parent.parent / ".env")
            load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")
        except Exception:
            pass

        self.token = api_token or os.environ.get("APIFY_API_TOKEN") or os.environ.get("APIFY_TOKEN")
        if not self.token:
            log.warning("Aucun TOKEN APIFY fourni. Le scraping échouera.")

        self.client = ApifyClient(self.token)
        log.info("PageCommentsScraper v2 (Phase 3 sans mémoire) initialisé.")

    # ──────────────────────────────────────────────────────────────────────────
    # Utilitaires
    # ──────────────────────────────────────────────────────────────────────────

    def _load_cookies(self) -> list[dict]:
        """Charge les cookies Facebook depuis le fichier JSON."""
        candidates = [
            Path(FACEBOOK_COOKIES_FILE),
            Path(__file__).resolve().parent.parent / FACEBOOK_COOKIES_FILE,
            Path("data") / FACEBOOK_COOKIES_FILE,
            Path("/app") / FACEBOOK_COOKIES_FILE,
        ]
        cookies_path = None
        for p in candidates:
            if p.exists() and p.stat().st_size > 10:
                cookies_path = p
                break

        if not cookies_path:
            log.info("Aucun fichier cookies.json valide (non vide) trouvé.")
            return []

        try:
            with cookies_path.open(encoding="utf-8") as f:
                raw_data = json.load(f)

            if isinstance(raw_data, dict):
                raw_cookies = [{"name": k, "value": v} for k, v in raw_data.items()]
            elif isinstance(raw_data, list):
                raw_cookies = raw_data
            else:
                raw_cookies = []

            apify_cookies = [
                {
                    "name"    : c.get("name", ""),
                    "value"   : c.get("value", ""),
                    "domain"  : c.get("domain", ".facebook.com"),
                    "path"    : c.get("path", "/"),
                    "httpOnly": c.get("httpOnly", False),
                    "secure"  : c.get("secure", False),
                }
                for c in raw_cookies if isinstance(c, dict) and c.get("name") and c.get("value")
            ]
            if apify_cookies:
                log.info(f"✓ Cookies Facebook chargés depuis {cookies_path} : {len(apify_cookies)} cookie(s).")
            return apify_cookies
        except Exception as e:
            log.error(f"Impossible de lire {cookies_path} : {e}")
            return []

    def _start_actor_run(
        self,
        actor_id: str,
        run_input: dict,
        timeout_secs: int,
        max_items: int | None,
        max_total_charge_usd: float | None,
    ) -> dict:
        """
        Démarre un acteur Apify avec timeout_secs, max_items et max_total_charge_usd.
        Si apify-client < 2.0 (ex. 1.6.2 avant rebuild Docker) ne supporte pas
        max_total_charge_usd, bascule sur l'API REST v2 via httpx afin de toujours
        garantir le plafond de coût.
        """
        actor_client = self.client.actor(actor_id)
        start_params = inspect.signature(actor_client.start).parameters

        if max_total_charge_usd is None or "max_total_charge_usd" in start_params:
            kwargs: dict[str, Any] = {
                "run_input": run_input,
                "timeout_secs": timeout_secs,
            }
            if max_items is not None:
                kwargs["max_items"] = max_items
            if max_total_charge_usd is not None:
                kwargs["max_total_charge_usd"] = Decimal(str(max_total_charge_usd))
            return actor_client.start(**kwargs)

        # Fallback pour apify-client 1.6.2 (avant reconstruction de l'image Docker)
        log.warning(
            "apify-client installé ne supporte pas max_total_charge_usd ; "
            "utilisation directe de l'API REST Apify v2 pour appliquer le plafond de coût "
            "(pensez à reconstruire le conteneur nlp-api avec apify-client==2.5.1)."
        )
        import httpx

        actor_slug = actor_id.replace("/", "~")
        params: dict[str, Any] = {"timeout": timeout_secs}
        if max_items is not None:
            params["maxItems"] = max_items
        if max_total_charge_usd is not None:
            params["maxTotalChargeUsd"] = f"{max_total_charge_usd:.2f}"

        resp = httpx.post(
            f"https://api.apify.com/v2/acts/{actor_slug}/runs",
            params=params,
            json=run_input,
            headers={"Authorization": f"Bearer {self.token}"},
            timeout=30.0,
        )
        if resp.status_code == 403:
            raise RuntimeError(
                f"Apify 403 Forbidden: {resp.text}"
            )
        resp.raise_for_status()
        return resp.json().get("data", {})

    def abort_run(self, run_id: str) -> bool:
        """
        Arrête réellement un run Apify en cours via POST /v2/actor-runs/{runId}/abort.
        """
        if not self.token or not run_id or run_id == "?":
            return False
        try:
            import httpx

            resp = httpx.post(
                f"https://api.apify.com/v2/actor-runs/{run_id}/abort",
                headers={"Authorization": f"Bearer {self.token}"},
                timeout=15.0,
            )
            if resp.status_code < 300:
                log.info(f"[Apify] Run {run_id} arrêté avec succès (HTTP {resp.status_code}).")
                return True
            log.warning(f"[Apify] Échec abort HTTP {resp.status_code} pour le run {run_id} : {resp.text}")
        except Exception as e:
            log.warning(f"[Apify] Erreur HTTP abort sur {run_id}, repli SDK : {e}")
        try:
            self.client.run(run_id).abort()
            return True
        except Exception as e2:
            log.error(f"[Apify] Impossible d'arrêter le run {run_id} : {e2}")
            return False

    def _run_actor_with_meta(
        self,
        actor_id: str,
        run_input: dict,
        label: str = "",
        progress_cb: ProgressCallback | None = None,
        progress_start: int = 0,
        progress_end: int = 40,
        timeout_secs: int = PHASE1_TIMEOUT_SECS,
        max_items: int | None = None,
        max_total_charge_usd: float | None = PHASE1_MAX_CHARGE_USD,
        cancel_event: threading.Event | None = None,
        on_run_started: Callable[[str], None] | None = None,
    ) -> tuple[list[dict], dict[str, Any]]:
        """
        Lance un acteur Apify avec suivi périodique, gestion réelle d'annulation (abort)
        et journalisation du run_input réel, du nombre d'items et de usageTotalUsd.
        Retourne (items, run_meta).
        """
        if not self.token:
            return [], {"run_id": None, "status": "NO_TOKEN", "aborted": False, "usage_total_usd": 0.0}

        log.info(f"[{label}] Lancement acteur {actor_id}...")
        log.info(
            f"[{label}] run_input envoyé : {json.dumps(_redact_run_input(run_input), ensure_ascii=False)} "
            f"| options={{timeout_secs={timeout_secs}, max_items={max_items}, max_total_charge_usd={max_total_charge_usd}}}"
        )

        run_id: str | None = None
        aborted = False
        try:
            run_info = self._start_actor_run(
                actor_id=actor_id,
                run_input=run_input,
                timeout_secs=timeout_secs,
                max_items=max_items,
                max_total_charge_usd=max_total_charge_usd,
            )
            run_id = _extract_run_field(run_info, "id", "id", "?")
            if on_run_started and run_id and run_id != "?":
                on_run_started(run_id)
            log.info(f"[{label}] Acteur démarré (ID: {run_id}). En attente des résultats...")

            elapsed = 0
            poll_interval = 3
            run = None
            status = "UNKNOWN"
            while True:
                if cancel_event and cancel_event.is_set():
                    log.info(f"[{label}] Annulation détectée, arrêt Apify du run {run_id}...")
                    self.abort_run(run_id)
                    aborted = True
                    status = "ABORTED"
                    run = self.client.run(run_id).get()
                    break

                run = self.client.run(run_id).get()
                if not run:
                    break
                status = _extract_run_field(run, "status", "status", "UNKNOWN")
                if status not in ["READY", "RUNNING", "STARTING"]:
                    break
                if elapsed >= timeout_secs:
                    log.warning(f"[{label}] Timeout local ({timeout_secs}s) atteint pour le run {run_id}.")
                    break

                if progress_cb and elapsed > 0:
                    ratio = min(elapsed / max(timeout_secs, 1), 0.95)
                    current_progress = int(progress_start + ratio * (progress_end - progress_start))
                    progress_cb(
                        f"[{label}] En cours... ({elapsed}s écoulées)",
                        0, 0, current_progress,
                    )

                time.sleep(poll_interval)
                elapsed += poll_interval
                if elapsed % 60 == 0:
                    log.info(f"[{label}] Apify travaille... ({elapsed}s écoulées)")

            dataset_id = _extract_run_field(run, "default_dataset_id", "defaultDatasetId", "") if run else ""
            items = list(self.client.dataset(dataset_id).iterate_items()) if dataset_id else []

            # Apify agrège parfois usageTotalUsd quelques secondes après SUCCEEDED ;
            # on relit une fois après 2s et on consolide avec pricingPerEvent * chargedEventCounts.
            if self.token and run_id and run_id != "?" and status in ("SUCCEEDED", "ABORTED") and len(items) > 0:
                time.sleep(2.0)
                try:
                    settled_run = self.client.run(run_id).get()
                    if settled_run:
                        run = settled_run
                except Exception:
                    pass

            usage_usd = _extract_run_field(run, "usage_total_usd", "usageTotalUsd", None) if run else None
            charged_events = _extract_run_field(run, "charged_event_counts", "chargedEventCounts", None) if run else None
            pricing_info = _extract_run_field(run, "pricing_info", "pricingInfo", None) if run else None
            cost_val = float(usage_usd) if usage_usd is not None else 0.0
            if isinstance(charged_events, dict) and isinstance(pricing_info, dict):
                ppe = pricing_info.get("pricingPerEvent") or pricing_info.get("pricing_per_event") or {}
                events_cfg = ppe.get("actorChargeEvents") or ppe.get("actor_charge_events") or {}
                if isinstance(events_cfg, dict):
                    computed_cost = 0.0
                    for ev_name, ev_count in charged_events.items():
                        ev_meta = events_cfg.get(ev_name)
                        if isinstance(ev_meta, dict) and isinstance(ev_count, (int, float)):
                            price = ev_meta.get("eventPriceUsd")
                            if price is None:
                                price = ev_meta.get("event_price_usd")
                            if isinstance(price, (int, float)):
                                computed_cost += float(ev_count) * float(price)
                    if computed_cost > cost_val:
                        cost_val = computed_cost
            cost_str = f"{cost_val:.4f} $" if usage_usd is not None else "N/A"
            log.info(
                f"[{label}] Run {run_id} terminé ({status}) : {len(items)} items reçus | "
                f"coût Apify = {cost_str} | événements = {charged_events}"
            )
            if status in ["FAILED", "ABORTED", "TIMED-OUT"]:
                log.warning(f"[{label}] Attention : le run {run_id} s'est achevé avec le statut {status}.")

            return items, {
                "run_id": run_id if run_id != "?" else None,
                "status": status,
                "aborted": aborted or status == "ABORTED",
                "usage_total_usd": round(cost_val, 4),
                "charged_events": charged_events,
            }

        except Exception as e:
            log.error(f"[{label}] Erreur Apify : {e}")
            err_str = str(e).lower()
            if "hard limit" in err_str or "monthly usage" in err_str or "403" in err_str:
                raise RuntimeError(
                    "Quota Apify mensuel épuisé (Monthly usage hard limit exceeded). "
                    "Veuillez renseigner un nouveau token gratuit dans le fichier .env."
                ) from e
            return [], {
                "run_id": run_id if run_id != "?" else None,
                "status": "ERROR",
                "aborted": aborted,
                "usage_total_usd": 0.0,
                "error": str(e),
            }

    def _run_actor(
        self,
        actor_id: str,
        run_input: dict,
        label: str = "",
        progress_cb: ProgressCallback | None = None,
        progress_start: int = 0,
        progress_end: int = 40,
        timeout_secs: int = PHASE1_TIMEOUT_SECS,
        max_items: int | None = None,
        max_total_charge_usd: float | None = PHASE1_MAX_CHARGE_USD,
    ) -> list[dict]:
        """Wrapper compatible retournant uniquement la liste des items."""
        items, _ = self._run_actor_with_meta(
            actor_id=actor_id,
            run_input=run_input,
            label=label,
            progress_cb=progress_cb,
            progress_start=progress_start,
            progress_end=progress_end,
            timeout_secs=timeout_secs,
            max_items=max_items,
            max_total_charge_usd=max_total_charge_usd,
        )
        return items

    # ──────────────────────────────────────────────────────────────────────────
    # API Phase 3 sans mémoire (pilotée par Spring Boot)
    # ──────────────────────────────────────────────────────────────────────────

    def collect_posts(
        self,
        sources: list[dict[str, Any] | str],
        since_iso: str | None = None,
        results_limit: int = PHASE1_MAX_POSTS_DISCOVERY,
        max_charge_usd: float = PHASE1_MAX_CHARGE_USD,
        progress_cb: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
        on_run_started: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        """
        Découvre les posts récents des sources actives sans filtrage par mots-clés ni cache disque.
        Retourne tous les posts normalisés (avec page d'origine et comments_count) ainsi que le coût Apify,
        afin que Spring Boot applique les règles de qualification et trace les rejets en base (T8).
        """
        groups_enabled = os.environ.get("ENABLE_FACEBOOK_GROUPS", "false").lower() == "true"
        page_urls: list[str] = []
        for src in sources:
            if isinstance(src, dict):
                url = (src.get("url") or "").strip()
                src_type = (src.get("type") or "PAGE").upper()
            else:
                url = str(src).strip()
                src_type = "GROUPE" if "groups/" in url.lower() else "PAGE"
            if not url:
                continue
            if (src_type == "GROUPE" or "groups/" in url.lower()) and not groups_enabled:
                log.info(f"[Découverte] Source groupe ignorée (ENABLE_FACEBOOK_GROUPS != true) : {url}")
                continue
            if url not in page_urls:
                page_urls.append(url)

        if not page_urls or not self.token:
            return {
                "run_id": None,
                "apify_status": "SKIPPED",
                "aborted": False,
                "usage_total_usd": 0.0,
                "raw_count": 0,
                "posts": [],
            }

        per_page_limit = max(1, int(results_limit))
        run_input: dict[str, Any] = {
            "startUrls": [{"url": u} for u in page_urls],
            "resultsLimit": per_page_limit,
        }
        if since_iso:
            run_input["onlyPostsNewerThan"] = since_iso[:10] if len(since_iso) >= 10 else since_iso

        items, meta = self._run_actor_with_meta(
            actor_id=self.ACTOR_POSTS,
            run_input=run_input,
            label=f"Découverte posts ({len(page_urls)} sources)",
            progress_cb=progress_cb,
            progress_start=5,
            progress_end=30,
            timeout_secs=PHASE1_TIMEOUT_SECS,
            max_items=per_page_limit * len(page_urls),
            max_total_charge_usd=max_charge_usd,
            cancel_event=cancel_event,
            on_run_started=on_run_started,
        )

        posts_by_url: dict[str, dict[str, Any]] = {}
        for item in items:
            post_url = (item.get("url") or item.get("postUrl") or "").strip()
            if not post_url or post_url in posts_by_url:
                continue
            text = (item.get("text") or item.get("body") or "").strip()
            raw_page = item.get("page") or item.get("facebookUrl") or item.get("inputUrl") or ""
            resolved_page = _infer_page_from_url(raw_page) or _infer_page_from_url(post_url)
            if not resolved_page:
                resolved_page = page_urls[0]

            comments_count = int(
                item.get("comments")
                or item.get("commentsCount")
                or item.get("comments_count")
                or 0
            )
            likes = int(item.get("likes") or item.get("likesCount") or 0)
            posts_by_url[post_url] = {
                "url": post_url,
                "external_post_id": str(item.get("postId") or item.get("id") or ""),
                "source_url": resolved_page,
                "page": resolved_page,
                "text": text,
                "publie_le": item.get("time") or item.get("date") or "",
                "comments_count": comments_count,
                "likes": likes,
            }

        posts = sorted(posts_by_url.values(), key=lambda p: _parse_iso_dt(p.get("publie_le")), reverse=True)
        return {
            "run_id": meta.get("run_id"),
            "apify_status": meta.get("status"),
            "aborted": bool(meta.get("aborted")),
            "usage_total_usd": float(meta.get("usage_total_usd") or 0.0),
            "raw_count": len(items),
            "posts": posts,
        }

    def collect_comments(
        self,
        post_urls: list[str],
        results_limit: int = PHASE1_MAX_COMMENTS_PER_POST,
        max_items: int = PHASE1_MAX_ITEMS_COMMENTS,
        max_charge_usd: float = PHASE1_MAX_CHARGE_USD,
        since_iso: str | None = None,
        use_date_addon: bool = False,
        post_meta: dict[str, dict] | None = None,
        progress_cb: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
        on_run_started: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        """
        Extrait en UN seul run Apify les commentaires des posts sélectionnés par Spring Boot.
        Sans filtrage métier destructif : normalise et déduplique au niveau du lot par UID composite.
        """
        clean_urls = [u.strip() for u in post_urls if u and str(u).strip()]
        if not clean_urls or not self.token:
            return {
                "run_id": None,
                "apify_status": "SKIPPED",
                "aborted": False,
                "usage_total_usd": 0.0,
                "raw_count": 0,
                "comments": [],
            }

        effective_limit = max(1, int(results_limit))
        effective_max_items = max(1, int(max_items))
        run_input: dict[str, Any] = {
            "startUrls": [{"url": u} for u in clean_urls],
            "resultsLimit": effective_limit,
            "includeNestedComments": False,
            "viewOption": "RECENT_ACTIVITY",
        }
        if use_date_addon and since_iso:
            run_input["onlyCommentsNewerThan"] = since_iso

        items, meta = self._run_actor_with_meta(
            actor_id=self.ACTOR_COMMENTS,
            run_input=run_input,
            label=f"Commentaires ({len(clean_urls)} posts, resultsLimit={effective_limit}, max_items={effective_max_items})",
            progress_cb=progress_cb,
            progress_start=40,
            progress_end=80,
            timeout_secs=PHASE1_TIMEOUT_SECS,
            max_items=effective_max_items,
            max_total_charge_usd=max_charge_usd,
            cancel_event=cancel_event,
            on_run_started=on_run_started,
        )

        normalized: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for item in items:
            text = (
                item.get("text", "")
                or item.get("comment", "")
                or item.get("body", "")
                or ""
            ).strip()
            if not text:
                continue

            post_url = item.get("facebookUrl") or item.get("inputUrl") or item.get("postUrl") or item.get("url") or ""
            uid = _compute_comment_uid(item, post_url, text)
            if uid in seen_ids:
                continue
            seen_ids.add(uid)

            meta_entry: dict[str, Any] = {}
            if post_meta and post_url:
                for known_url, m in post_meta.items():
                    if known_url in post_url or post_url in known_url:
                        meta_entry = dict(m)
                        break

            inferred_page = _infer_page_from_url(post_url, fallback=meta_entry.get("page", ""))
            if inferred_page:
                meta_entry["page"] = inferred_page
            meta_entry["post_url"] = post_url
            normalized.append(self._normalize_comment(item, meta_entry))

        return {
            "run_id": meta.get("run_id"),
            "apify_status": meta.get("status"),
            "aborted": bool(meta.get("aborted")),
            "usage_total_usd": float(meta.get("usage_total_usd") or 0.0),
            "raw_count": len(items),
            "comments": normalized,
        }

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
        Collecte les posts récents des PAGES Facebook publiques qui mentionnent e-Concours.
        Utilise onlyPostsNewerThan et resultsLimit par page (schéma officiel).
        """
        if not pages or not self.token:
            return []

        per_page_limit = min(max(1, max_posts), PHASE1_MAX_POSTS_DISCOVERY)

        log.info(f"[Étape 1a] Lancement groupé pour {len(pages)} page(s) officielle(s) (max {per_page_limit}/page)...")
        run_input: dict = {
            "startUrls"   : [{"url": page_url} for page_url in pages],
            "resultsLimit": per_page_limit,
        }
        if since_iso:
            run_input["onlyPostsNewerThan"] = since_iso

        label = f"Étape 1a — Pages officielles ({len(pages)} pages)"
        items = self._run_actor(
            actor_id=self.ACTOR_POSTS,
            run_input=run_input,
            label=label,
            progress_cb=progress_cb,
            progress_start=5,
            progress_end=25,
            timeout_secs=PHASE1_TIMEOUT_SECS,
            max_items=per_page_limit * len(pages),
            max_total_charge_usd=PHASE1_MAX_CHARGE_USD,
        )

        # Fallback page par page uniquement si l'appel groupé n'a retourné aucun item brut
        if not items and len(pages) > 1:
            log.info("[Étape 1a] Fallback : aucun item brut reçu en mode groupé, essai page par page...")
            for i, page_url in enumerate(pages):
                single_input: dict = {
                    "startUrls"   : [{"url": page_url}],
                    "resultsLimit": per_page_limit,
                }
                if since_iso:
                    single_input["onlyPostsNewerThan"] = since_iso
                page_items = self._run_actor(
                    actor_id=self.ACTOR_POSTS,
                    run_input=single_input,
                    label=f"Étape 1a — Fallback {i+1}/{len(pages)}",
                    progress_cb=progress_cb,
                    progress_start=15,
                    progress_end=25,
                    timeout_secs=PHASE1_TIMEOUT_SECS,
                    max_items=per_page_limit,
                    max_total_charge_usd=PHASE1_MAX_CHARGE_USD,
                )
                for it in page_items:
                    it.setdefault("inputUrl", page_url)
                items.extend(page_items)

        # Filtrage unique sans duplication ×2 (Bug B1 corrigé)
        matched = self._filter_econcours_posts(items)
        for page_url in pages:
            page_norm = _infer_page_from_url(page_url, page_url)
            cnt = sum(1 for p in matched if p.get("page") == page_norm)
            log.info(f"[Étape 1a] Page {page_url} : {cnt} posts e-Concours trouvés.")

        return matched

    # ──────────────────────────────────────────────────────────────────────────
    # ÉTAPE 1b : Posts des GROUPES (désactivé par défaut — B3 / R1)
    # ──────────────────────────────────────────────────────────────────────────

    def _fetch_group_posts(
        self,
        groups: list[str],
        max_posts: int,
        since_iso: str | None,
        progress_cb: ProgressCallback | None = None,
    ) -> list[dict]:
        """
        Collecte les posts des GROUPES Facebook (désactivée par défaut : B3/R1).
        Pour l'activer explicitement, définir ENABLE_FACEBOOK_GROUPS=true.
        """
        if not groups or not self.token:
            return []

        if os.environ.get("ENABLE_FACEBOOK_GROUPS", "false").lower() != "true":
            log.info(
                "ℹ️ [Étape 1b] Groupes Facebook désactivés par défaut (ENABLE_FACEBOOK_GROUPS != true) "
                "afin de préserver le budget Apify et éviter l'exposition de cookies personnels."
            )
            return []

        cookies = self._load_cookies()
        if not cookies:
            log.warning(
                "⚠️ [Étape 1b] Pas de fichier cookies.json trouvé. "
                "Les groupes Facebook sont ignorés pour préserver vos crédits Apify."
            )
            if progress_cb:
                progress_cb("Étape 1b : Groupes Facebook ignorés (absence de cookies.json)", 0, 0, 30)
            return []

        all_posts: list[dict] = []
        per_group_limit = min(max(1, max_posts), 15)
        total_groups = len(groups)

        for i, group_url in enumerate(groups):
            run_input: dict = {
                "startUrls"   : [{"url": group_url}],
                "resultsLimit": per_group_limit,
                "cookies"     : cookies,
            }
            if since_iso:
                run_input["onlyPostsNewerThan"] = since_iso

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
                timeout_secs=PHASE1_TIMEOUT_SECS,
                max_items=per_group_limit,
                max_total_charge_usd=0.20,
            )

            matched = self._filter_econcours_posts(items, source_url=group_url)
            all_posts.extend(matched)
            log.info(f"[Étape 1b] Groupe {i+1}/{total_groups} : {len(matched)} posts econcours trouvés.")

        return all_posts

    # ──────────────────────────────────────────────────────────────────────────
    # Filtrage des posts econcours
    # ──────────────────────────────────────────────────────────────────────────

    def _filter_econcours_posts(self, items: list[dict], source_url: str = "") -> list[dict]:
        """
        Filtre les posts Facebook pour ne retenir que ceux liés à la plateforme
        numérique e-Concours, tout en préservant le champ 'page' réel et 'comments_count'.
        """
        matched: list[dict] = []
        for item in items:
            text = (item.get("text", "") or item.get("body", "") or "").strip()
            post_url = item.get("url") or item.get("postUrl") or ""

            if not text or not post_url:
                continue

            text_lower = _re.sub(r"\s+", " ", _re.sub(r"[#_]", " ", text.lower()))

            # 1. Vérification de mention explicite de la plateforme
            has_domain = any(d in text_lower for d in ["econcours.gov.bf", "www.econcours.gov.bf", "econcours.bf", "e-concours", "econcours"])

            # 2. Rejet des posts administratifs / épreuves physiques / cérémonies (sauf si mention explicite du domaine)
            is_excluded = any(ex.lower() in text_lower for ex in EXCLUDE_POST_KEYWORDS)
            if is_excluded and not has_domain:
                continue

            # 3. Rejet des listes de résultats purs (d'épreuves sur table / orales) sans lien avec la plateforme
            if ("admissibilité" in text_lower or "admissibilite" in text_lower or "admission" in text_lower) and not has_domain:
                continue

            # 4. Doit correspondre aux mots-clés e-Concours
            has_post_keyword = any(kw.lower() in text_lower for kw in KEYWORDS_POST_FILTER)
            has_strong_keyword = any(kw.lower() in text_lower for kw in KEYWORDS_STRONG)
            if not (has_domain or has_post_keyword or has_strong_keyword):
                continue

            raw_page = item.get("page") or item.get("facebookUrl") or item.get("inputUrl") or ""
            resolved_page = _infer_page_from_url(raw_page) or _infer_page_from_url(post_url, fallback=source_url)
            if not resolved_page:
                resolved_page = "https://www.facebook.com/FonctionPublique.bf"

            comments_count = int(
                item.get("comments")
                or item.get("commentsCount")
                or item.get("comments_count")
                or 0
            )
            matched.append({
                "url"           : post_url,
                "text"          : text[:200],
                "page"          : resolved_page,
                "comments_count": comments_count,
                "date"          : item.get("time") or item.get("date") or "",
                "likes"         : int(item.get("likes") or item.get("likesCount") or 0),
            })

        matched.sort(key=lambda p: _parse_iso_dt(p.get("date")), reverse=True)
        return matched

    @staticmethod
    def _is_valuable_comment(text: str) -> bool:
        """
        Vérifie si un commentaire apporte une réelle valeur pour l'analyse des sentiments e-Concours.
        Élimine les tags seuls, emojis purs, prières isolées et spam commercial.
        """
        if not text or len(text.strip()) < MIN_COMMENT_LENGTH:
            return False

        # Retirer les tags d'utilisateurs (@[Nom])
        cleaned = _re.sub(r"@\[?\w+[\s\w]*\]?", "", text).strip()
        alnum = _re.sub(r"[^\w\s]", "", cleaned).strip()
        if len(alnum) < 6:
            return False

        # Prières isolées sans contexte e-Concours
        if RE_PRAYER.match(alnum):
            return False

        # Félicitations génériques isolées
        if RE_CONGRATS.match(alnum):
            return False

        # Spam commercial / démarchage
        if _is_commercial_spam(text):
            return False

        return True

    # ──────────────────────────────────────────────────────────────────────────
    # ÉTAPE 2 : Commentaires
    # ──────────────────────────────────────────────────────────────────────────

    def _fetch_all_comments(
        self,
        post_urls: list[str],
        max_comments_per_post: int,
        target_total: int,
        post_meta: dict[str, dict] | None,
        since_iso: str | None = None,
        progress_cb: ProgressCallback | None = None,
    ) -> list[dict]:
        """
        Récupère les commentaires récents des posts sélectionnés via facebook-comments-scraper
        avec le schéma officiel strict et un plafond de coût (0,30 $).
        """
        if not self.token or not post_urls:
            return []

        # Plafond Phase 1 : max 40 commentaires/post (car resultsLimit est appliqué par URL par Apify)
        # et max_items = min(40 * nb_posts, 200) + max_total_charge_usd = 0.30 sur le run.
        per_post_limit = min(max(1, max_comments_per_post), PHASE1_MAX_COMMENTS_PER_POST)
        run_max_items = min(PHASE1_MAX_COMMENTS_PER_POST * len(post_urls), PHASE1_MAX_ITEMS_COMMENTS)

        run_input: dict = {
            "startUrls"            : [{"url": url} for url in post_urls],
            "resultsLimit"         : per_post_limit,
            "includeNestedComments": False,
            "viewOption"           : "RECENT_ACTIVITY",
        }

        label = (
            f"Étape 2 — Commentaires ({len(post_urls)} posts cibles, "
            f"resultsLimit={per_post_limit}/post, max_items={run_max_items})"
        )
        items = self._run_actor(
            actor_id=self.ACTOR_COMMENTS,
            run_input=run_input,
            label=label,
            progress_cb=progress_cb,
            progress_start=40,
            progress_end=78,
            timeout_secs=PHASE1_TIMEOUT_SECS,
            max_items=run_max_items,
            max_total_charge_usd=PHASE1_MAX_CHARGE_USD,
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

            if not self._is_valuable_comment(text):
                continue

            post_url = item.get("facebookUrl") or item.get("inputUrl") or item.get("postUrl") or item.get("url") or ""
            uid = _compute_comment_uid(item, post_url, text)
            if uid in seen_ids:
                continue
            seen_ids.add(uid)

            meta = {}
            if post_meta and post_url:
                for known_url, m in post_meta.items():
                    if known_url in post_url or post_url in known_url:
                        meta = m.copy()
                        break

            inferred_page = _infer_page_from_url(post_url, fallback=meta.get("page", ""))
            if inferred_page:
                meta["page"] = inferred_page
            meta["post_url"] = post_url

            all_comments.append(self._normalize_comment(item, meta))

        log.info(f"[Étape 2] {len(all_comments)} commentaires qualifiés collectés au total.")
        return all_comments

    @staticmethod
    def _normalize_comment(raw: dict, meta: dict) -> dict:
        """Normalise un commentaire en structure CSV/JSON standard."""
        text = (
            raw.get("text", "")
            or raw.get("comment", "")
            or raw.get("body", "")
            or ""
        ).strip()

        post_url = meta.get("post_url") or raw.get("facebookUrl") or raw.get("inputUrl") or raw.get("postUrl") or raw.get("url") or ""
        uid = _compute_comment_uid(raw, post_url, text)

        page = _infer_page_from_url(meta.get("page", "")) or _infer_page_from_url(post_url)
        if not page:
            page = "https://www.facebook.com/FonctionPublique.bf"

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
        incremental: bool = False,
        progress_cb: ProgressCallback | None = None,
    ) -> list[dict]:
        """
        Point d'entrée CLI autonome sans mémoire (sans discovered_posts.json ni scraper_state.json).
        En production, Spring Boot appelle directement /collect/posts et /collect/comments.
        """
        log.info("=" * 60)
        log.info("COLLECTE CLI SANS MÉMOIRE ECONCOURS v2")
        since_iso = _since_iso(since_days if since_days > 0 else (14 if incremental else 0))

        def _cb(msg: str, collected: int = 0, target: int = 0, pct: int = 0) -> None:
            log.info(msg)
            if progress_cb:
                progress_cb(msg, collected, target, pct)

        _cb("Étape 1 : Découverte des posts récents...", 0, target_total, 5)
        discovery = self.collect_posts(
            pages=pages,
            since_iso=since_iso,
            results_limit=min(max(1, max_posts), PHASE1_MAX_POSTS_DISCOVERY),
            max_charge_usd=PHASE1_MAX_CHARGE_USD,
            progress_cb=_cb,
        )
        matched_posts = self._filter_econcours_posts(discovery.get("posts", []))
        if not matched_posts:
            log.warning("Aucun post e-Concours qualifié trouvé.")
            return []

        target_posts = matched_posts[:PHASE1_MAX_TARGET_POSTS]
        post_meta = {
            p["url"]: {"page": p.get("page", ""), "date": p.get("date", "")}
            for p in target_posts
        }
        comments_resp = self.collect_comments(
            post_urls=[p["url"] for p in target_posts],
            results_limit=min(max(1, max_comments_per_post), PHASE1_MAX_COMMENTS_PER_POST),
            max_items=min(PHASE1_MAX_COMMENTS_PER_POST * len(target_posts), PHASE1_MAX_ITEMS_COMMENTS),
            max_charge_usd=PHASE1_MAX_CHARGE_USD,
            post_meta=post_meta,
            progress_cb=_cb,
        )
        qualified_comments = [
            c for c in comments_resp.get("comments", [])
            if self._is_valuable_comment(c.get("text", ""))
        ]
        _cb(f"Collecte terminée : {len(qualified_comments)} commentaires qualifiés.", len(qualified_comments), target_total, 80)
        return qualified_comments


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
    incremental: bool = False,
    progress_cb: ProgressCallback | None = None,
) -> list[dict]:
    """
    Lance la collecte des commentaires e-Concours (Phase 1 plafonnée).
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
        incremental=incremental,
        progress_cb=progress_cb,
    )


if __name__ == "__main__":
    import io
    import sys

    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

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
        results = run_page_comments_scraping(target_total=200)
        print(f"\n✅ {len(results)} commentaires collectés.")
        for c in results[:5]:
            print(f"\n  [{c['date']}] {c['author']} (page: {c['page']})")
            print(f"  ❤️ {c['likes']}  |  {c['text'][:100]}...")
