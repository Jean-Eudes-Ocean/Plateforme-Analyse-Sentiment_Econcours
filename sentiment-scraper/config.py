"""
config.py — Configuration centrale du module de scraping.
Mots-clés relatifs aux e-services du ministère : e-Concours.

Stratégie de collecte :
  - KEYWORDS_STRONG  : suffisants seuls — identifient l'e-service sans ambiguïté.
  - KEYWORDS_CONTEXT : trop génériques seuls ; exigent un KEYWORDS_STRONG dans le même texte.
  - KEYWORDS_POST_FILTER : mots-clés pour repérer les posts qui contiennent des liens econcours
                           (utilisés pour cibler les posts dont on veut les commentaires).
  - KEYWORDS         : union des deux (utilisé par les scrapers pour une première passe rapide).
"""

# ── Niveau 1 : mots-clés FORTS (suffisants seuls) ─────────────────────────────
# Ces termes désignent la plateforme numérique e-Concours sans ambiguïté dans le contexte BF.
KEYWORDS_STRONG = [
    # Noms exacts du domaine et de la plateforme e-Concours
    "e-concours",
    "econcours",
    "econcours.bf",
    "econcours.gov.bf",
    "www.econcours.gov.bf",
    # Éléments exclusifs au parcours e-Concours
    "792 fcfa",
    "792f",
    "792 f",
    "paiement de 792",
    "frais de 792",
    "quittance de 792",
    "récépissé",
    "récipissé",
    "recipisse",
    "mon récépissé",
    "numéro de récépissé",
    "télécharger le récépissé",
    "téléchargement du récépissé",
    "code de validation orange",
    "compte econcours",
    "mes inscriptions aucun concours",
]

# ── Mots-clés pour repérer les posts relatifs à la plateforme numérique ────────
# Un post DOIT contenir au moins un de ces termes pour être considéré comme post e-Concours.
# Les termes génériques ("concours", "fonction publique") sont SUPPRIMÉS pour éviter
# d'aspirer les posts de cérémonies, décorations ou conseils des ministres.
KEYWORDS_POST_FILTER = [
    "econcours",
    "econcours.gov.bf",
    "www.econcours.gov.bf",
    "e-concours",
    "econcours.bf",
    "inscription en ligne",
    "inscriptions en ligne",
    "dépôt des dossiers en ligne",
    "candidature en ligne",
    "candidatures en ligne",
    "plateforme econcours",
    "plateforme e-concours",
    "récépissé",
    "récipissé",
    "recipisse",
    "792",
    "postuler en ligne",
]

# ── Mots-clés EXCLUS (disqualification automatique des posts hors-sujet) ────────
# Si un post contient ces termes et ne mentionne pas explicitement econcours.gov.bf,
# il est rejeté car il s'agit d'épreuves physiques, orales ou de communication institutionnelle.
EXCLUDE_POST_KEYWORDS = [
    "épreuves physiques",
    "epreuves physiques",
    "épreuve physique",
    "epreuve physique",
    "épreuves orales",
    "epreuves orales",
    "décoration",
    "décorés",
    "decorations",
    "conseil de cabinet",
    "conseil des ministres",
    "arriérés de salaire",
    "visite de courtoisie",
    "arbre de noël",
    "arbre de noel",
    "match de gala",
    "levée des couleurs",
    "levee des couleurs",
    "montée des couleurs",
    "programme de répartition",
    "programme de repartition",
    "résultats de présélection",
    "resultats de preselection",
    "résultats de préselection",
    "résultats d'admissibilité",
    "resultats d'admissibilite",
]

# ── Niveau 2 : mots-clés CONTEXTUELS (exigent un mot fort dans le même texte) ─
KEYWORDS_CONTEXT = [
    "inscription en ligne",
    "plateforme",
    "paiement",
    "compte",
    "démarche en ligne",
]

# Union des deux listes
KEYWORDS = KEYWORDS_STRONG + KEYWORDS_CONTEXT

# Langues ciblées
LANGUAGES = ["fr", "en"]

# ─── Paramètres de collecte ───────────────────────────────────────────────────
MAX_TWEETS_PER_KEYWORD  = 200   # Limite par mot-clé pour Twitter/X
MAX_POSTS_PER_PAGE      = 150   # Limite de posts à scanner par page Facebook
MAX_COMMENTS_PER_POST   = 150   # Limite de commentaires par post
MIN_COMMENT_LENGTH      = 8     # Longueur minimale (élimine "ok", "merci", etc.)
APIFY_TIMEOUT_SECS      = 2700  # Timeout max pour un acteur Apify (45 minutes)

# ─── Pages Facebook PUBLIQUES (pages officielles) ─────────────────────────────
# Ces pages publient des infos/listes de concours avec des liens econcours.gov.bf.
# Utilisées avec l'acteur Apify : apify/facebook-posts-scraper
FACEBOOK_PAGES = [
    "https://www.facebook.com/FonctionPublique.bf",   # Page officielle du Ministère
    "https://www.facebook.com/AgreBurkinaFaso",       # Agence Générale de Recrutement
]

# ─── Groupes Facebook ─────────────────────────────────────────────────────────
# Ces groupes parlent des concours / e-Concours.
# Utilisés avec l'acteur Apify : apify/facebook-groups-scraper (acteur dédié groupes).
FACEBOOK_GROUPS: list[str] = [
    "https://web.facebook.com/groups/675818295435493/",
    "https://web.facebook.com/groups/824839489557504/",
    "https://web.facebook.com/groups/476549514290353/",
]

# ─── Authentification Facebook ──────────────────────────────────────────────
# Cookies de session Facebook pour permettre à Apify d'accéder aux groupes.
# Exporter depuis le navigateur avec l'extension "Cookie-Editor" (format JSON).
FACEBOOK_COOKIES_FILE = "cookies.json"

# ─── Chemins de sauvegarde ───────────────────────────────────────────────────
OUTPUT_DIR       = "data/raw"
CSV_TWITTER      = "data/raw/twitter_posts.csv"
CSV_FACEBOOK     = "data/raw/facebook_posts.csv"
CSV_COMBINED     = "data/processed/combined_posts.csv"
JSON_TWITTER     = "data/raw/twitter_posts.json"
JSON_FACEBOOK    = "data/raw/facebook_posts.json"

# ─── Délais & robustesse ─────────────────────────────────────────────────────
REQUEST_DELAY_MIN = 2   # secondes (min entre requêtes)
REQUEST_DELAY_MAX = 5   # secondes (max entre requêtes)
MAX_RETRIES       = 3

# ─── Planificateur ───────────────────────────────────────────────────────────
# Fréquence de scraping automatique (en heures)
SCHEDULE_INTERVAL_HOURS = 6
