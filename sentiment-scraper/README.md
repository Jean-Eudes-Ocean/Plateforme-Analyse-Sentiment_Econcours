# Module de Scraping — Plateforme d'Analyse de Sentiment
## e-Concours · ALIAS · SADINA

---

## Structure du projet

```
sentiment-scraper/
├── config.py                    # Configuration centrale (mots-clés, chemins)
├── main.py                      # Point d'entrée CLI
├── requirements.txt             # Dépendances Python
│
├── scraper/
│   ├── __init__.py
│   ├── twitter_scraper.py       # Collecte Twitter/X via Nitter (sans clé API)
│   ├── facebook_scraper.py      # Collecte Facebook via Playwright / mbasic
│   ├── data_cleaner.py          # Nettoyage NLP + déduplication
│   ├── storage.py               # Sauvegarde CSV + JSON
│   └── scheduler.py             # Orchestration périodique automatique
│
└── data/
    ├── raw/
    │   ├── twitter_posts.csv    # Tweets bruts (nettoyés)
    │   ├── twitter_posts.json
    │   ├── facebook_posts.csv
    │   └── facebook_posts.json
    ├── processed/
    │   ├── combined_posts.csv   # Données combinées (Twitter + Facebook)
    │   └── combined_posts.json
    ├── reports/
    │   └── scraping_report.json # Rapport de chaque session
    └── logs/
        └── scraper.log          # Journal d'exécution
```

---

## Installation

### 1. Créer un environnement virtuel

```bash
python -m venv venv
# Windows
venv\Scripts\activate
# Linux/macOS
source venv/bin/activate
```

### 2. Installer les dépendances

```bash
pip install -r requirements.txt
```

### 3. Installer le navigateur Playwright (pour Facebook Playwright)

```bash
playwright install chromium
```

---

## Utilisation

### Collecte complète (Twitter + Facebook)

```bash
python main.py
```

### Twitter uniquement

```bash
python main.py --twitter-only --max 100
```

### Facebook uniquement (mode mobile, plus stable)

```bash
python main.py --facebook-only --fb-mobile
```

### Mots-clés personnalisés

```bash
python main.py --keywords "e-Concours" "SADINA" "ALIAS inscription"
```

### Collecte sur une période

```bash
python main.py --since 2024-01-01 --until 2024-06-30
```

### Mode daemon (scraping automatique toutes les 6h)

```bash
python main.py --daemon --interval 6
```

### Planificateur direct

```bash
python -m scraper.scheduler --once            # un seul cycle
python -m scraper.scheduler --interval 12     # toutes les 12h
```

---

## Architecture des données collectées

Chaque post collecté (Twitter ou Facebook) suit ce schéma unifié :

| Champ             | Type   | Description                                      |
|-------------------|--------|--------------------------------------------------|
| `id`              | str    | Identifiant unique du post                       |
| `source`          | str    | `"twitter"` ou `"facebook"`                     |
| `keyword`         | str    | Mot-clé ayant déclenché la collecte              |
| `author`          | str    | Nom/pseudo de l'auteur                           |
| `date`            | str    | Date de publication (ISO 8601)                   |
| `text`            | str    | Texte brut du post                               |
| `text_clean`      | str    | Texte nettoyé (prêt pour le NLP)                 |
| `likes`           | int    | Nombre de likes/réactions                        |
| `retweets`        | int    | Nombre de retweets (Twitter)                     |
| `replies`         | int    | Nombre de réponses (Twitter)                     |
| `comments`        | int    | Nombre de commentaires (Facebook)                |
| `shares`          | int    | Nombre de partages (Facebook)                    |
| `url`             | str    | URL du post original                             |
| `language`        | str    | Langue détectée (`fr`, `ar`, `en`…)              |
| `scraped_at`      | str    | Horodatage de la collecte (ISO 8601)             |
| `sentiment`       | str    | **Rempli par le modèle NLP** : pos/neg/neu       |
| `sentiment_score` | float  | **Rempli par le modèle NLP** : score de confiance|

---

## Nettoyage du texte (`data_cleaner.py`)

Le pipeline de nettoyage appliqué à chaque texte :

1. **Suppression des URLs** (`http://…`, `t.co/…`, `www.…`)
2. **Suppression des mentions** (`@utilisateur`)
3. **Traitement des hashtags** (suppression du `#`, conservation du mot)
4. **Suppression des emojis** (plages Unicode complètes)
5. **Normalisation arabe** (Tatweel, Alef, diacritiques)
6. **Normalisation des espaces** (sauts de ligne → espace)
7. **Déduplication** par empreinte MD5 du texte normalisé

---

## Stratégies de scraping

### Twitter / X

| Méthode           | Bibliothèque       | Avantage              | Limite                    |
|-------------------|--------------------|-----------------------|---------------------------|
| **Principale**    | `ntscraper`        | Simple, filtres date  | Dépend des instances Nitter|
| **Fallback**      | `httpx` + `bs4`   | Aucune dépendance ext | Plus lent, pagination man.|

### Facebook

| Méthode            | Bibliothèque        | Avantage               | Limite                   |
|--------------------|---------------------|------------------------|--------------------------|
| **Playwright**     | `playwright`        | Rendu JS complet       | Lourd, peut être bloqué  |
| **Mobile (recomm)**| `requests` + `bs4` | Léger, stable, rapide  | Pages publiques seulement|

---

## Intégration avec la plateforme complète

Ce module de scraping s'intègre avec :

```
[Scraper Python] → CSV/JSON → [API FastAPI NLP] → sentiment
                                      ↓
                              [Spring Boot Backend]
                                      ↓
                              [Angular Dashboard]
                                      ↓
                              [PostgreSQL Database]
```

Le fichier `combined_posts.csv` est directement consommable par :
- Le module NLP (Scikit-learn / NLTK) pour l'annotation et l'entraînement
- L'API FastAPI pour l'inférence en lot (`/api/sentiment/batch`)
- Spring Boot via lecture CSV ou connexion à une base PostgreSQL

---

## Considérations éthiques et légales

> ⚠️ **Important pour le mémoire :**
>
> - Ce scraper cible **uniquement des contenus publics** (pages publiques, tweets publics).
> - Il respecte les délais entre requêtes (`REQUEST_DELAY_MIN/MAX` dans `config.py`).
> - Aucune authentification n'est contournée.
> - Les données sont utilisées à des fins de **recherche académique**.
> - Se référer aux CGU de Twitter/X et Facebook pour les restrictions d'usage commercial.
> - Dans le cadre d'un mémoire, l'anonymisation des auteurs est recommandée.

---

## Dépendances principales

| Bibliothèque  | Version | Rôle                              |
|---------------|---------|-----------------------------------|
| ntscraper     | 0.3.4   | Scraping Twitter via Nitter       |
| playwright    | 1.44.0  | Scraping Facebook (navigateur)    |
| requests      | 2.32.3  | HTTP (Facebook mobile)            |
| beautifulsoup4| 4.12.3  | Parser HTML                       |
| langdetect    | 1.0.9   | Détection de langue               |
| pandas        | 2.2.2   | Manipulation données              |
| schedule      | 1.2.1   | Planification automatique         |

---

*Module développé dans le cadre du mémoire : Conception et réalisation d'une plateforme d'analyse de sentiment sur la perception des e-services de l'administration.*
