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
# Ces termes désignent l'e-service sans ambiguïté possible dans le contexte BF.
# NOTE : On cible uniquement e-Concours (econcours.gov.bf)
KEYWORDS_STRONG = [
    # Noms exacts de la plateforme e-Concours
    "e-Concours",
    "eConcours",
    "econcours",
    "econcours.bf",
    "econcours.gov.bf",       # domaine officiel (apparaît dans les liens des posts)
    "www.econcours.gov.bf",
    # Expressions spécifiques aux concours directs BF
    "concours directs",       # processus géré EXCLUSIVEMENT par econcours.bf
    "e-service",
    "eservice",
    "plateforme numérique",
    "site web du ministère",
    # Expressions très spécifiques à econcours.bf
    "paiement de 792",        # montant exact des frais d'inscription econcours
    "mes inscriptions aucun concours ne s'affiche",
    "probleme de recipisse",
    "récipissé",              # document généré UNIQUEMENT par econcours.bf
    "récépissé",
    "mon récépissé",
    "numéro de récépissé",
    "télécharger les récépissés",
    "inscription dans la plateforme",
]

# ── Mots-clés pour repérer les posts qui contiennent des liens econcours ───────
# Utilisés UNIQUEMENT pour cibler les posts dont on collecte TOUS les commentaires.
# Ces posts parlent de concours/listes → les gens commentent en dessous.
KEYWORDS_POST_FILTER = [
    "econcours",
    "econcours.gov.bf",
    "www.econcours.gov.bf",
    "e-Concours",
    "concours",
    "inscription en ligne",
]

# ── Niveau 2 : mots-clés CONTEXTUELS (exigent un mot fort dans le même texte) ─
# Ces termes sont trop génériques seuls. Ils ne retiennent un post que si
# un KEYWORDS_STRONG est également présent dans le texte.
KEYWORDS_CONTEXT = [
    "inscription en ligne",  # trop vague seul (commerce, banque...)
    "plateforme",            # trop vague (tout site web)
    "paiement",              # trop vague (banque, commerce...)
    "compte",                # trop vague (compte bancaire, réseau social...)
    "démarche en ligne",     # trop vague
]

# Union des deux listes — utilisé pour la première passe Apify (large filet)
KEYWORDS = KEYWORDS_STRONG + KEYWORDS_CONTEXT

# Langues ciblées (fr = français, ar = arabe, en = anglais)
LANGUAGES = ["fr", "en"]

# ─── Paramètres de collecte ───────────────────────────────────────────────────
MAX_TWEETS_PER_KEYWORD  = 200   # Limite par mot-clé pour Twitter/X
MAX_POSTS_PER_PAGE      = 200   # Limite de posts à scraper par page Facebook
MAX_COMMENTS_PER_POST   = 200   # Limite de commentaires par post (objectif: 1000+ total)
MIN_COMMENT_LENGTH      = 5     # Longueur minimale d'un commentaire (caractères)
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
