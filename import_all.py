"""
Script d'import direct CSV -> PostgreSQL.
Importe TOUS les CSV du scraper en base de donnees.
  - latest_scrape.csv       : donnees collectees (non annotees, sentiment via NLP)
  - Corpus_note_final.csv   : corpus annote (sentiment deja connu)

Usage:
    python import_all.py
"""

import csv
import os
import sys
import requests
import psycopg2
from datetime import datetime, timezone

try:
    import dateutil.parser
    HAS_DATEUTIL = True
except ImportError:
    HAS_DATEUTIL = False

# ── Configuration base de donnees ─────────────────────────
DB_CONFIG = {
    "host":     "localhost",
    "port":     5432,
    "dbname":   "sentiment_db",
    "user":     "postgres",
    "password": "Jean5555",
}

NLP_URL        = "http://localhost:5000/predict/batch"
ESERVICE_NAME  = "e-Concours"   # Nom exact dans la table eservice
BATCH_SIZE     = 50

# Chemins des CSV (relatifs a ce script)
ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "sentiment-scraper", "data", "processed")

# (chemin, separateur, col_texte, col_plateforme, col_date_pub, col_sentiment_annote_ou_None, encodage)
CSV_FILES = [
    (os.path.join(DATA, "latest_scrape.csv"),     ",", "text", "page",   "date",      None,        "utf-8"),
    (os.path.join(DATA, "Corpus_note_final.csv"),  ";", "text", "source", "date",      "sentiment", "cp1252"),
]

# ─────────────────────────────────────────────────────────

def parse_date(s):
    if not s or s.strip() == "":
        return None
    s = s.strip().strip('"')
    try:
        if HAS_DATEUTIL:
            dt = dateutil.parser.parse(s)
        else:
            # Parsing manuel simple ISO 8601
            s2 = s[:19].replace(" ", "T")
            dt = datetime.fromisoformat(s2)
        if hasattr(dt, 'tzinfo') and dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except Exception:
        return None


def predict_batch(texts):
    try:
        resp = requests.post(NLP_URL, json={"texts": texts}, timeout=60)
        if resp.status_code == 200:
            results = resp.json().get("results", [])
            out = []
            for r in results:
                out.append((
                    r.get("sentiment", "NEUTRE"),
                    float(r.get("confidence", 0.5)),
                    r.get("sujet", "GENERAL")
                ))
            return out
    except Exception as e:
        print(f"\n  [WARN] Erreur NLP batch: {e} => NEUTRE par defaut")
    return [("NEUTRE", 0.5, "GENERAL")] * len(texts)


SENTIMENT_MAP = {
    "positif": "POSITIF", "positive": "POSITIF", "pos": "POSITIF", "1": "POSITIF",
    "negatif": "NEGATIF", "négatif": "NEGATIF",  "negative": "NEGATIF", "neg": "NEGATIF", "-1": "NEGATIF",
    "neutre":  "NEUTRE",  "neutral": "NEUTRE",   "0": "NEUTRE",
    "info":    "INFOS",   "infos":   "INFOS",
}

def normalize_sentiment(raw):
    if not raw:
        return None
    return SENTIMENT_MAP.get(raw.strip().lower(), None)


def process_batch(cur, conn, texts, platforms, dates, sentiments, eservice_id, external_ids, authors, likes_list, urls):
    nlp_results = predict_batch(texts)
    now = datetime.now()
    saved = 0
    for i, text in enumerate(texts):
        polarite   = sentiments[i] if sentiments[i] else nlp_results[i][0]
        confidence = nlp_results[i][1] if not sentiments[i] else 0.95
        sujet      = nlp_results[i][2] if len(nlp_results[i]) > 2 else "GENERAL"
        pub_date   = dates[i] if dates[i] else now
        ext_id     = external_ids[i]
        author     = authors[i]
        likes      = likes_list[i]
        url        = urls[i]

        cur.execute(
            """
            INSERT INTO publication (external_id, contenu_brut, plateforme, auteur, likes, url_origine, date_publication, date_collecte, eservice_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (external_id) DO UPDATE SET likes = EXCLUDED.likes
            RETURNING id
            """,
            (ext_id, text, platforms[i], author, likes, url, pub_date, now, eservice_id)
        )
        row = cur.fetchone()
        if row:
            pub_id = row[0]
            cur.execute(
                """
                INSERT INTO analyse_sentiment (publication_id, polarite, score_confiance, sujet)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (publication_id) DO UPDATE SET sujet = EXCLUDED.sujet, polarite = EXCLUDED.polarite
                """,
                (pub_id, polarite, confidence, sujet)
            )
            saved += 1

    conn.commit()
    return saved


def main():
    print("=" * 58)
    print("  IMPORT CSV -> PostgreSQL")
    print("=" * 58)

    # Connexion
    print(f"\nConnexion a la base de donnees '{DB_CONFIG['dbname']}'...")
    conn = psycopg2.connect(**DB_CONFIG)
    conn.autocommit = False
    cur = conn.cursor()
    print("  OK\n")

    # Recuperer l'e-service
    cur.execute("SELECT id, nom_service FROM eservice WHERE nom_service = %s LIMIT 1", (ESERVICE_NAME,))
    row = cur.fetchone()
    if not row:
        cur.execute("SELECT id, nom_service FROM eservice LIMIT 1")
        row = cur.fetchone()
    if not row:
        print("ERREUR: Aucun e-service dans la base. Lancez d'abord le backend.")
        conn.close()
        sys.exit(1)
    eservice_id, eservice_name = row
    print(f"E-service utilise: [{eservice_id}] {eservice_name}\n")

    # Option : supprimer les donnees corrompues avant de reimporter
    RESET = "--reset" in sys.argv
    if RESET:
        print("[RESET] Suppression de toutes les publications existantes...")
        cur.execute("DELETE FROM analyse_sentiment")
        cur.execute("DELETE FROM publication")
        conn.commit()
        existing = set()
        print("  OK - Base videe.\n")
    else:
        # Charger les IDs et textes existants pour la deduplication
        print("Chargement des donnees existantes (deduplication)...")
        cur.execute("SELECT external_id FROM publication WHERE external_id IS NOT NULL")
        existing_ids = set(r[0] for r in cur.fetchall())
        cur.execute("SELECT contenu_brut FROM publication")
        existing = set(r[0] for r in cur.fetchall())
        print(f"  {len(existing)} publication(s) ({len(existing_ids)} avec ID unique) deja en base.\n")

    total_imported = 0

    for (csv_path, sep, col_text, col_platform, col_date, col_sent, encoding) in CSV_FILES:
        fname = os.path.basename(csv_path)
        if not os.path.exists(csv_path):
            print(f"[SKIP] Fichier non trouve: {csv_path}\n")
            continue

        print(f"[Fichier] {fname}")
        texts, platforms, dates, sentiments = [], [], [], []
        ext_ids, authors, likes_list, urls = [], [], [], []
        skipped = 0
        file_total = 0

        with open(csv_path, encoding=encoding, errors="replace") as f:
            reader = csv.DictReader(f, delimiter=sep)
            for row in reader:
                text = (row.get(col_text) or "").strip().strip('"')
                if not text or len(text) < 5:
                    skipped += 1
                    continue

                uid = (row.get("id") or row.get("external_id") or "").strip().strip('"')
                if not uid:
                    import hashlib
                    uid = hashlib.md5(text.encode("utf-8")).hexdigest()

                if uid in existing_ids or text in existing:
                    skipped += 1
                    continue

                platform = (row.get(col_platform) or "facebook").strip().strip('"')
                if not platform or "facebook" in platform.lower():
                    platform = "facebook"

                pub_date = parse_date(row.get(col_date, ""))
                author = (row.get("author") or row.get("auteur") or "Anonyme").strip().strip('"')
                url = (row.get("post_url") or row.get("url") or "").strip().strip('"')
                likes = 0
                try:
                    likes = int(row.get("likes") or row.get("likes_count") or 0)
                except Exception:
                    pass

                annotated = None
                if col_sent:
                    annotated = normalize_sentiment(row.get(col_sent, ""))

                texts.append(text)
                platforms.append(platform)
                dates.append(pub_date)
                sentiments.append(annotated)
                ext_ids.append(uid)
                authors.append(author)
                likes_list.append(likes)
                urls.append(url)
                existing_ids.add(uid)
                existing.add(text)

                if len(texts) >= BATCH_SIZE:
                    n = process_batch(cur, conn, texts, platforms, dates, sentiments, eservice_id, ext_ids, authors, likes_list, urls)
                    file_total += n
                    total_imported += n
                    print(f"  ... {total_imported} inseres au total", end="\r")
                    texts, platforms, dates, sentiments = [], [], [], []
                    ext_ids, authors, likes_list, urls = [], [], [], []

        if texts:
            n = process_batch(cur, conn, texts, platforms, dates, sentiments, eservice_id, ext_ids, authors, likes_list, urls)
            file_total += n
            total_imported += n

        print(f"\n  => {file_total} inseres | {skipped} ignores (doublons ou trop courts)")
        print("-" * 47 + "\n")

    conn.close()
    print("=" * 58)
    print(f"  TOTAL IMPORTE : {total_imported} publications")
    print("=" * 58)


if __name__ == "__main__":
    main()
