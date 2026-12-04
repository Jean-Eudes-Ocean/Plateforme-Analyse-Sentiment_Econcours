# 📋 ÉTAT DES LIEUX COMPLET DU SYSTÈME DE COLLECTE & CAHIER DES CHARGES POUR RE-MODÉLISATION

> **Projet** : Plateforme d'Analyse de Sentiment des e-Services du Ministère de la Fonction Publique du Burkina Faso (priorité e-Concours)  
> **Date du rapport** : 21 Octobre 2026  
> **Auteur** : Synthèse technique du pipeline de données  
> **Objectif** : Fournir une radiographie technique exhaustive et objective du système actuel de collecte de données, décrire en détail son fonctionnement de bout en bout et l'implémentation de tous ses filtres (mots-clés, sémantiques, temporels, incrémentaux, anti-doublons), expliquer la cause exacte de l'épuisement rapide des crédits Apify, et poser le cahier des charges pour concevoir une nouvelle architecture de collecte automatisée (Cron), économique et résiliente avec une IA experte.

---

## 1. Vue d'ensemble de l'Architecture Actuelle

Le système repose sur 4 conteneurs Docker orchestrés par Docker Compose :

```mermaid
flowchart TD
    UI[Frontend Angular 17\n:80] -->|1. Déclenchement manuel\nPOST /api/scrape/trigger| BE[Backend Spring Boot 3\n:8080]
    BE -->|2. Appel REST asynchrone\nPOST /scrape/start| NLP[Micro-service Python Flask\n:5000]
    NLP -->|3. Lancement d'acteurs cloud\nSDK Apify Client| APIFY[Cloud Apify\nConteneurs Chromium]
    APIFY -->|Scraping navigateurs Playwright| FB[Pages & Groupes Facebook\nMinFonPub & AGRE]
    APIFY -->|4. Dataset JSON brut| NLP
    NLP -->|5. Filtrage sémantique, regex, nettoyage| CLEAN[data_cleaner.py & page_comments_scraper.py]
    CLEAN -->|6. Sauvegarde locale| JSON[data/processed/latest_scrape.json]
    BE -->|7. Polling /scrape/status & lecture JSON| JSON
    BE -->|8. Dédoublonnage PostgreSQL\nexistsByExternalId / existsByContenuBrut| BE
    BE -->|9. Analyse NLP par batch 50\nPOST /predict/batch| CAM[Modèle CamemBERT\ne-Concours v3]
    BE -->|10. Insertion SQL batch| DB[(PostgreSQL 15\nsentiment_db : 4 020 avis)]
    BE -->|11. Server-Sent Events SSE| UI
```

---

## 2. Fonctionnement Interne Détaillé Étape par Étape (Cycle de Vie d'un Scrape)

Voici le cycle de vie complet, du clic dans l'interface jusqu'à l'insertion en base :

### Étape 1 : Paramétrage & Déclenchement Frontend (`admin-dashboard.ts`)
- L'utilisateur ouvre le modal de configuration dans le dashboard Angular.
- Il sélectionne une portée (`collectScope`) : *Tout l'historique*, *Incrémental*, ou *30/180/365 jours*.
- La méthode `onScopeChange(scope)` configure dynamiquement l'objet :
  ```typescript
  scrapeParams = {
    source: 'facebook',
    target: 1000,
    maxPosts: 150,
    maxComments: 150,
    eservice: 'e-Concours',
    sinceDays: 0,        // ou 30, 180, 365
    incremental: false   // ou true si scope === 'incremental'
  };
  ```
- L'utilisateur clique sur **"Démarrer la collecte"** -> appel `POST /api/scrape/trigger`.
- Le frontend commence un polling toutes les 2.5 secondes sur `/api/scrape/status` et écoute le flux SSE `/api/dashboard/stream`.

### Étape 2 : Prise en charge asynchrone Backend (`DashboardController.java`)
- `DashboardController.triggerScraping(...)` valide qu'aucune collecte n'est déjà active (`scrapeStatus != RUNNING`).
- Il passe le statut à `RUNNING` et soumet la tâche à un `ExecutorService` (pool de threads asynchrone pour ne pas bloquer l'appel HTTP).
- Le backend tente un appel HTTP direct vers le micro-service conteneurisé :
  `POST http://nlp-api:5000/scrape/start` avec le payload JSON (`target`, `maxPosts`, `maxComments`, `sinceDays`, `source`, `incremental`).

### Étape 3 : Lancement du Worker Python (`sentiment_api.py`)
- L'API Flask reçoit la requête dans `/scrape/start`.
- Elle verrouille un `threading.Lock()` et démarre un thread daemon `_worker()`.
- Le worker prépare un `SimpleNamespace` contenant les arguments et appelle la fonction `run(args)` du fichier [`main.py`](sentiment-scraper/main.py).

### Étape 4 : Découverte des Posts e-Concours - Étape 1 (`page_comments_scraper.py`)
- **Vérification du cache** : Le scraper vérifie si `data/discovered_posts.json` existe.
  - *Si mode global sans filtre* (`incremental=False` et `sinceDays=0`) : il réutilise directement les posts qualifiés en cache pour éviter de consommer des crédits sur la recherche de posts.
  - *Si mode incrémental ou filtre de date* : il interroge Facebook via Apify pour trouver les posts récents.
- **Pages cibles** : `https://www.facebook.com/FonctionPublique.bf` et `https://www.facebook.com/AgreBurkinaFaso`.
- **Groupes cibles** : 3 grands groupes Facebook de préparation aux concours du Burkina Faso (via cookies de session).
- **Filtrage des posts** : Chaque post trouvé subit le filtre `_filter_econcours_posts()` pour vérifier qu'il parle bien d'e-Concours et non de cérémonies ou de conseils des ministres.

### Étape 5 : Sélection Stratégique "Goldmine" des Posts Cibles
- Au lieu de lancer des requêtes sur des centaines de posts vides (ce qui gaspillerait les crédits), le scraper trie les posts retenus par nombre de commentaires décroissant.
- En mode incrémental, les nouveaux posts découverts sont placés en tête de liste absolue.
- Les 15 à 25 posts majeurs à plus fort potentiel sont sélectionnés pour la collecte de commentaires.

### Étape 6 : Collecte des Commentaires via Apify - Étape 2
- Le scraper invoque l'acteur `apify/facebook-comments-scraper` en lui envoyant la liste des URLs de posts sélectionnées et le paramètre `since_iso`.
- L'acteur lance des instances de navigateur Chromium headless sur le cloud Apify, charge les posts, fait défiler la page et extrait les commentaires et leurs réponses imbriquées (`includeNestedComments: True`).
- Le scraper récupère le flux d'items JSON retourné par Apify.

### Étape 7 : Filtrage Qualité Sémantique, Nettoyage & Normalisation
- Chaque commentaire brut passe par `_is_valuable_comment()` :
  - Rejet si longueur inférieure à 8 caractères (ex: "ok", "merci").
  - Rejet si félicitations génériques isolées (`RE_CONGRATS`).
  - Rejet si spam commercial, arnaques WhatsApp ou prêt d'argent (`RE_SPAM`).
- Normalisation :
  - Attribution d'un identifiant unique : ID natif Facebook/Apify s'il existe, sinon hash déterministe SHA256 basé sur `post_url + author + date + text[:60]`.
  - Normalisation de la plateforme d'origine (Fonction Publique, AGRE, Groupes Facebook).
- Nettoyage du texte (`data_cleaner.py`) : suppression des URLs polluantes, des mentions `@`, normalisation des hashtags.
- Sauvegarde dans `data/processed/latest_scrape.json` et `latest_scrape.csv`.
- Mise à jour du fichier d'état `data/scraper_state.json` avec la date courante `last_scrape_at` et le nombre de commentaires.

### Étape 8 : Ingestion en Base de Données & Dédoublonnage (`NlpIntegrationService.java`)
- Le backend Spring Boot détecte la fin du scraping (`status === DONE`).
- Il lit directement `data/processed/latest_scrape.json` (partagé via un volume Docker).
- **Vérification anti-doublon pour chaque commentaire** :
  ```java
  if (externalId != null && !externalId.isBlank()) {
      if (publicationRepository.existsByExternalId(externalId)) {
          duplicates++;
          continue; // Déjà en base -> ignoré
      }
  } else if (publicationRepository.existsByContenuBrut(text)) {
      duplicates++;
      continue; // Texte identique déjà présent -> ignoré
  }
  ```
- Les commentaires réellement nouveaux sont regroupés par batchs de 50.

### Étape 9 : Inférence IA CamemBERT par Batch
- Chaque batch de 50 textes est envoyé à l'endpoint `POST http://nlp-api:5000/predict/batch`.
- Le modèle Deep Learning **CamemBERT fine-tuné sur e-Concours** (ou le pipeline de secours TF-IDF + LinearSVC si GPU/modèle indisponible) calcule :
  - La polarité : `POSITIF`, `NEUTRE`, `NEGATIF`, ou `INFOS`.
  - Le score de confiance (probabilité softmax entre 0.0 et 1.0).
  - Le sujet détecté : `GENERAL`, `PAIEMENT`, `RECIEPISSE`, `INSCRIPTION`, `PHOTO_CNIB`, `AGE_DIPLOME`, etc.
- Le backend instancie l'entité `Publication` et son `AnalyseSentiment` liée, puis exécute `publicationRepository.save(pub)`.

### Étape 10 : Notification Temps Réel de l'IHM
- Le backend émet un événement SSE `data_updated` et met à jour `scrapeMessage` avec les statistiques exactes :
  `✅ Collecte terminée ! X nouvelles publications importées et analysées (sur Y collectées).`
  *(ou si tout est doublon : `✅ Collecte terminée ! Y commentaires collectés : tous sont déjà enregistrés en base (aucun doublon créé).`)*
- Le dashboard Angular rafraîchit automatiquement ses graphiques (Camembert, Barres, KPI, Table des avis).

---

## 3. Implémentation Détaillée de Tous les Filtres

Le pipeline actuel comporte **7 niveaux de filtrage distincts** :

### Filtre 1 : Mots-clés Thématiques & Qualification des Posts ([`config.py`](sentiment-scraper/config.py))
Pour éviter de collecter des publications hors-sujet publiées sur les pages ministérielles (comme les décorations, les cérémonies de levée des couleurs, les conseils des ministres), un double mécanisme d'inclusion et d'exclusion est appliqué :

1. **Mots-clés d'exclusion automatique (`EXCLUDE_POST_KEYWORDS`)** :
   ```python
   EXCLUDE_POST_KEYWORDS = [
       "épreuves physiques", "epreuves physiques", "épreuves orales", "epreuves orales",
       "décoration", "décorés", "conseil de cabinet", "conseil des ministres",
       "arriérés de salaire", "visite de courtoisie", "arbre de noël", "match de gala",
       "levée des couleurs", "montée des couleurs", "programme de répartition",
       "résultats de présélection", "résultats d'admissibilité"
   ]
   ```
   *Règle* : Si un post contient l'un de ces mots sans mentionner explicitement le domaine officiel `econcours.gov.bf`, il est immédiatement disqualifié.

2. **Mots-clés d'inclusion obligatoire (`KEYWORDS_POST_FILTER`)** :
   ```python
   KEYWORDS_POST_FILTER = [
       "econcours", "econcours.gov.bf", "www.econcours.gov.bf", "e-concours", "econcours.bf",
       "inscription en ligne", "inscriptions en ligne", "dépôt des dossiers en ligne",
       "candidature en ligne", "candidatures en ligne", "plateforme econcours",
       "plateforme e-concours", "récépissé", "récipissé", "recipisse", "792", "postuler en ligne"
   ]
   ```
   *Règle* : Un post doit obligatoirement matcher au moins un de ces termes pour que ses commentaires soient extraits.

3. **Mots-clés sémantiques au niveau commentaire** :
   - `KEYWORDS_STRONG` : Termes discriminants seuls ("792 fcfa", "quittance de 792", "code de validation orange", "compte econcours", "numéro de récépissé").
   - `KEYWORDS_CONTEXT` : Termes génériques ("plateforme", "paiement", "compte") qui exigent un mot fort dans la même phrase pour être retenus.

---

### Filtre 2 : Filtres de Qualité Sémantique et Anti-Bruit ([`page_comments_scraper.py`](sentiment-scraper/scraper/page_comments_scraper.py))
Sur les réseaux sociaux burkinabè, une part massive des commentaires est constituée d'acclamations religieuses ou de spam WhatsApp. Le filtre `_is_valuable_comment(text)` élimine ce bruit :

1. **Longueur minimale** :
   - `MIN_COMMENT_LENGTH = 8` caractères (rejette "Ok", "Amen", "Merci", "Suis partant").
2. **Regex anti-félicitations vides (`RE_CONGRATS`)** :
   ```python
   RE_CONGRATS = re.compile(
       r"^(félicitations|bravo|felicitations|merci|du courage|courage|amen|super|cool|inchallah|machallah|merci beaucoup)[\s!.]*$",
       re.IGNORECASE
   )
   ```
   *Règle* : Les messages contenant uniquement une formule de politesse sans critique ni avis sur la plateforme sont écartés.
3. **Regex anti-spam commercial & arnaques financières (`RE_SPAM`)** :
   ```python
   RE_SPAM = re.compile(
       r"whatsapp|\+226|prêt d'argent|gagnez de l'argent|opportunité|crypto|bitcoin|investissez|rejoignez le groupe",
       re.IGNORECASE
   )
   ```
   *Règle* : Tout commentaire de démarchage frauduleux est immédiatement rejeté.

---

### Filtre 3 : Filtre Temporel & Plages de Dates (`sinceDays`)
- Dans l'IHM, l'utilisateur peut choisir : 30 jours, 180 jours, 365 jours.
- Implémentation :
  ```python
  def _since_iso(since_days: int) -> str | None:
      if since_days <= 0:
          return None
      dt = datetime.now(timezone.utc) - timedelta(days=since_days)
      return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")
  ```
- La date ISO 8601 générée est transmise nativement au paramètre `"since"` de l'acteur Apify pour ne scanner que la fenêtre temporelle désirée.

---

### Filtre 4 : Filtre Incrémental (`incremental`)
- **Objectif** : Ne récupérer que les commentaires postés depuis la dernière session de scraping sans retraiter tout l'historique.
- **Implémentation** :
  1. Au premier run, l'état est initialisé dans `data/scraper_state.json`.
  2. Aux runs suivants, si `incremental=True` :
     ```python
     last_ts = state.get("last_scrape_at")
     dt = datetime.fromisoformat(last_ts) - timedelta(hours=2) # 2h de marge de sécurité
     since_iso = dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")
     ```
  3. Le paramètre `since_iso` est injecté pour demander uniquement les nouveaux éléments à partir de cette date.
  4. En fin d'exécution réussie, `last_scrape_at` est mis à jour avec le timestamp de la fin de session.

---

### Filtre 5 : Gestion Intelligente du Cache des Posts (`data/discovered_posts.json`)
- **Problème résolu** : La recherche des posts Facebook (Étape 1) coûte des crédits Apify à chaque lancement.
- **Logique implémentée** :
  ```python
  if cached_posts and not incremental and since_days == 0 and len(cached_posts) >= 3:
      # Mode historique complet : réutilise le cache pour préserver 100% des crédits d'étape 1
      unique_posts = cached_posts
  else:
      # Mode incrémental ou filtre de date : recherche fraîche obligatoire sur Facebook
      # puis fusion des nouveaux posts découverts avec le cache
  ```

---

### Filtre 6 : Dédoublonnage Multi-Niveaux Base de Données ([`NlpIntegrationService.java`](backend/src/main/java/bf/gov/minfonpub/sentiment/service/NlpIntegrationService.java))
Pour garantir qu'aucun commentaire ne soit inséré en double (même si le scraper le renvoie) :
1. **Dédoublonnage Primaire par ID Unique Externe (`external_id`)** :
   - Repose sur l'ID natif Apify/Facebook ou sur le hash `fb_<sha256>`.
   - Requête SQL : `publicationRepository.existsByExternalId(externalId)`.
2. **Dédoublonnage Secondaire par Contenu Textuel (`contenu_brut`)** :
   - Si l'ID externe est absent, on vérifie si le texte exact existe déjà en base :
   - Requête SQL : `publicationRepository.existsByContenuBrut(text)`.
3. **Traçabilité détaillée (`ImportSummary`)** :
   Le service renvoie un record Java 21 :
   ```java
   public record ImportSummary(int totalChecked, int importedCount, int duplicateCount) {}
   ```
   Permettant d'indiquer précisément à l'utilisateur combien d'enregistrements ont été vérifiés, combien étaient des doublons et combien ont été insérés.

---

### Filtre 7 : Contrôle et Portée depuis l'IHM ([`admin-dashboard.ts`](frontend/src/app/components/admin-dashboard/admin-dashboard.ts))
Le composant Angular encapsule ces comportements via la méthode `onScopeChange` :
- `all` : Scrape historique complet (`incremental = false`, `sinceDays = 0`).
- `incremental` : Nouveaux avis récents uniquement (`incremental = true`, `sinceDays = 0`).
- `30` / `180` / `365` : Filtrage sur N derniers jours (`incremental = false`, `sinceDays = N`).

---

## 4. Pourquoi les Crédits Apify s'Épuisent-ils si Vite ? (Analyse Critique)

### A. Le Modèle Économique d'Apify
- Le compte gratuit Apify attribue **5.00 $ US de crédits par mois**, soit environ **20 à 25 Compute Units (CU)** (1 CU ≈ 1 Go de RAM tournant pendant 1 heure).
- Les acteurs utilisés (`apify/facebook-posts-scraper` et `apify/facebook-comments-scraper`) s'exécutent avec un environnement **Chromium / Playwright complet** qui consomme entre **1 Go et 4 Go de RAM** par conteneur.

### B. Des Quotas Démesurés par Défaut dans le Code
Regardons les paramètres injectés dans l'acteur Apify dans [`page_comments_scraper.py`](sentiment-scraper/scraper/page_comments_scraper.py) :
```python
# Ligne 501 de page_comments_scraper.py
global_results_limit = max(target_total, len(post_urls) * min(max_comments_per_post, 150), 1200)

run_input = {
    "startUrls"            : [{"url": url} for url in post_urls],
    "postUrls"             : post_urls,
    "resultsLimit"         : global_results_limit,       # -> Calculé à 2 250 commentaires !
    "maxComments"          : max_comments_per_post,      # -> 150 par post
    "commentsPerPost"      : max_comments_per_post,      # -> 150 par post
    "includeNestedComments": True,                       # -> Scrape tous les fils de discussion
    "commentsSortType"     : "all",
}
```
**Conséquence directe** :
- Pour une liste de 15 posts, Apify doit charger 15 pages Facebook complètes, faire défiler chacune des dizaines de fois en simulant des clics humains pour déplier les commentaires et réponses imbriquées.
- Une seule exécution de ce type tourne pendant **5 à 15 minutes** avec 2 à 4 Go de mémoire allouée sur les serveurs Apify.
- **Coût d'un seul run** : entre **0.80 $ et 2.50 $**.
- 👉 **En 2 à 4 clics sur le bouton "Collecter", 100% des crédits mensuels gratuits sont anéantis.**

### C. Le Piège du "Faux Incrémental" d'Apify
- Même quand le frontend sélectionne *"Nouveaux avis récents uniquement (Incrémental)"*, le paramètre `since` passé à `apify/facebook-comments-scraper` ne coupe pas court à l'exécution de l'acteur :
- L'acteur Apify charge la page Facebook entière et inspecte le DOM de fond en comble.
- Le temps CPU et la mémoire facturés par Apify sont quasiment identiques, qu'il y ait 10 nouveaux commentaires ou 0 nouveau commentaire !

---

## 5. Le Problème du Workflow 100% Manuel vs l'Automatisation Cron

### Ce qui était prévu vs la réalité actuelle :

1. **La base de données était prête pour le Cron** :
   Dans l'entité [`Configuration.java`](backend/src/main/java/bf/gov/minfonpub/sentiment/entity/Configuration.java) et la table SQL `configuration` :
   ```java
   @Column(name = "expression_cron", nullable = false, length = 50)
   private String expressionCron = "0 0 * * 5";
   @Column(nullable = false)
   private Boolean actif = true;
   @Column(name = "derniere_execution")
   private LocalDateTime derniereExecution;
   ```
2. **Mais aucun moteur de scheduling n'a été codé** :
   - Le fichier `scheduler.py` promis dans le `README.md` n'existe nulle part dans le dossier `sentiment-scraper/scraper/`.
   - Il n'y a aucun `@Scheduled` ni `@EnableScheduling` dans le backend Spring Boot.
   - Il n'y a aucun cron Linux ni conteneur dédié à la planification dans `docker-compose.yml`.
3. **Conséquence directe** :
   - L'utilisateur est contraint d'ouvrir le dashboard web, d'ouvrir une modale, de choisir des filtres manuels (30 jours, 180 jours, incrémental, max avis), de cliquer manuellement sur un bouton, et d'attendre 10 minutes devant son écran.
   - Ce fonctionnement manuel pousse à lancer des "gros scrapes massifs" au lieu de petites vérifications discrètes et fréquentes.

---

## 6. Cahier des Charges pour la Nouvelle Modélisation de la Collecte

Voici les spécifications et contraintes à soumettre à l'IA pour repenser entièrement le sous-système de collecte :

### A. Objectifs Majeurs
1. **Zéro Crédit Payant / Économie Radicale** :
   - Sortir de la dépendance aux acteurs lourds d'Apify (ou restreindre Apify à des micro-tâches ne coûtant que quelques centimes par mois, ou passer à du scraping local direct / API officielle).
2. **Automatisation Totale 24/7 (Cron / Scheduler)** :
   - La collecte doit tourner en tâche de fond automatique (ex: toutes les 6 heures, ou 1 fois par jour à minuit) sans intervention humaine.
   - L'expression cron doit être pilotable depuis l'interface d'administration (via la table `configuration`).
3. **Vrai Incrémental Léger ("Micro-Polling")** :
   - Ne pas rescraper l'historique complet à chaque tour.
   - Consulter uniquement les posts récents (dernières 24h ou 48h).
   - Arrêter la collecte dès qu'un commentaire déjà connu en base est rencontré.
4. **Résilience et Anti-Blocage** :
   - Respecter les limites de requêtes pour ne pas faire bannir les cookies ou l'IP par Facebook.

---

## 7. Les Pistes Architecturales à Soumettre à l'IA

| Solution | Principe | Avantages | Inconvénients / Défis |
|---|---|---|---|
| **Piste 1 : Graph API Facebook Officielle** | Utiliser l'API Graph Meta officielle (avec un token de page ou application). | **100% Gratuit, 0 ban, ultra-rapide**, webhooks temps réel possibles. | Nécessite des accès administrateur ou validation d'application sur la Page Facebook ciblée. |
| **Piste 2 : Scraper Local Léger (Playwright / BeautifulSoup)** | Exécuter le scraping directement dans le conteneur Docker Linux sans passer par Apify. | **0 $ de frais Apify**, contrôle total du code, early-stop immédiat à la première date connue. | Risque de blocage d'IP/captcha par Facebook si mauvaise rotation des headers/cookies. |
| **Piste 3 : Flux RSS / Mobile mbasic Facebook** | Scraper la version allégée (`mbasic.facebook.com` ou flux de posts) sans JavaScript lourd. | Consommation CPU/RAM divisée par 10, pas besoin de navigateur Chromium lourd. | Interface Facebook mobile parfois instable ou restreinte. |
| **Piste 4 : Micro-Polling Apify Strictement Budgété** | Conserver Apify mais modifier radicalement les paramètres (max 1 seul post récent, max 20 commentaires, timeout 60s max). | Facile à adapter sur le code existant. | Reste dépendant d'un quota de crédits, même réduit. |
| **Piste 5 : Orchestration par Spring Boot `@Scheduled`** | Le backend Spring Boot lit la table `configuration`, évalue `expression_cron` dynamiquement et déclenche la tâche. | Cohérence avec l'architecture Java existante, traçabilité et logs centralisés. | Nécessite d'implémenter un `ThreadPoolTaskScheduler` dynamique en Java. |

---

## 8. Questions Précises à Poser à l'IA pour la Nouvelle Modélisation

Copiez-collez ce prompt à votre IA experte :

```text
Bonjour, je travaille sur une plateforme open-source d'analyse de sentiment citoyen pour les services publics du Burkina Faso (e-Concours).
L'architecture actuelle utilise Angular 17, Spring Boot 3 (Java 21), PostgreSQL et Python Flask (CamemBERT).
Actuellement, notre système de collecte Facebook utilise des acteurs cloud Apify (apify/facebook-comments-scraper, etc.) déclenchés manuellement via l'IHM.

PROBLÈMES RENCONTRÉS :
1. Les crédits gratuits Apify (5$/mois) s'épuisent en 3 collectes seulement car les acteurs Chromium headless sont surdimensionnés et gourmands en Compute Units.
2. Le système est 100% manuel au lieu d'être un cron automatique autonome en arrière-plan.
3. Les filtres incrémentaux ne stoppent pas la consommation de calcul des acteurs tiers.

Voici l'état des lieux complet du projet avec le détail de tous les filtres existants : [joindre le fichier ETAT_DES_LIEUX_COLLECTE_ET_CAHIER_DES_CHARGES.md]

Je souhaite que tu me proposes une nouvelle architecture de collecte qui réponde aux critères suivants :
1. 0$ ou coût quasi-nul (abandonner ou minimiser drastiquement Apify).
2. Automatisation via Cron (Spring @Scheduled ou cron Linux/Python Dockerisé) paramétrable en base de données via notre table configuration existante.
3. Vrai mode incrémental avec détection d'arrêt anticipé (dès qu'un commentaire existant est rencontré).
4. Code prêt à l'emploi et intégrable dans notre stack Docker existante.

Quelle est la meilleure approche technique pour scraper les commentaires des pages publiques Facebook sans dépenser de crédits et sans se faire bloquer ? Détaille le plan de refonte étape par étape.
```
