# 📋 COLLECTE v2 — ÉTAT DES LIEUX CORRIGÉ ET PLAN DE REFONTE

> **Projet** : Plateforme d'analyse de sentiment des e-Services du Ministère de la Fonction Publique du Burkina Faso (priorité e-Concours)
> **Version** : 2.1 — 29 novembre 2026 (remplace l'état des lieux du 21 octobre 2026 ; enrichie après audit complet du code, des logs et de l'image Docker)
> **Objet** : dire ce qui est mélangé, bogué et coûteux dans la collecte actuelle, décider quels filtres supprimer ou garder, fixer l'architecture cible et un plan de migration vérifiable étape par étape.
> **Légende** : ✅ confirmé (sources officielles ou vérification directe dans le code/logs) · 🔍 à vérifier dans la console Apify ou auprès de la DSI/Page Meta · 🧪 à tester avant de s'y fier.

---

## 0. En bref

1. **Faut-il enlever les filtres « 30 / 180 / 365 jours » ?** Oui, ceux-là, ainsi que « Tout l'historique », « Incrémental » et « max avis » : une personne n'a pas à choisir une fenêtre de dates. Le système doit décider seul quoi collecter, à partir de ce qu'il a déjà vu (le compteur de commentaires de chaque post). En revanche, on **garde** les filtres de *pertinence* (mots-clés au niveau **post**, qualité des commentaires) et le *dédoublonnage* : ce sont eux qui protègent la qualité des données (§2).
2. **Pourquoi les crédits partent si vite** : confirmé dans `page_comments_scraper.py` ✅ — l'acteur de commentaires reçoit des paramètres absents de son schéma (`since`, `maxComments`, `commentsPerPost`, `postUrls`, `commentsSortType`) qui sont ignorés, et l'acteur de posts reçoit `since` (ignoré) + `resultsLimit = 300` **par page** (572 items ramenés le 21/10 à 21:56 malgré le mode incrémental). Chaque collecte rachète donc jusqu'à 2 250 commentaires déjà vus pour la plupart. De plus, l'acteur de commentaires est facturé **au résultat** (« à partir de 1,40 $ pour 1 000 commentaires »), pas à la mémoire utilisée comme le rapport du 21 octobre le supposait (§1.3).
3. **Ce qui est mélangé et bogué dans l'existant** : l'état vit à trois endroits (mémoire de Spring, thread de Flask, fichiers JSON), Flask mêle IA et pilotage de collecte, la table `configuration` est ignorée, le cache `discovered_posts.json` corrompt l'attribution des plateformes (`"page": "cache"` sur les 751 derniers avis), `_fetch_page_posts` duplique ×2 les posts trouvés, `cancel` n'interrompt pas Apify, et `apify-client==1.6.2` ne supporte pas encore `max_total_charge_usd` (§1.2, §1.4).
4. **Cible** : Spring Boot est le chef d'orchestre et le seul propriétaire de l'état (PostgreSQL) ; le collecteur Python est un exécutant sans mémoire ; Flask ne fait que la prédiction. La collecte tourne en automatique (cron), n'interroge Apify que pour les posts dont le compteur de commentaires a augmenté, et s'arrête sur des plafonds de coût (§3).
5. **Coût visé** : proportionnel aux *nouveaux* commentaires, pas au nombre de clics. Au tarif réel vérifié sur votre plan Free (**2,50 $ / 1 000 commentaires**, et non 1,40 $), 100 nouveaux commentaires coûtent **0,25 $** (contre **2,14 à 4,36 $** par collecte aujourd'hui) (§3.4).
6. **Mesures de référence (Phase 0 ✅ complétée via l'API Apify)** : les runs récents (`RNCrsgzbfSy93bRFu`, `J2TByBghXEZIXpsVY`, `MOLfth1GEhhUUhM6l`, `AqE2EdW6IsjyjGyjz`) ont permis de relever l'`INPUT` réel, le coût exact par événement (`usageTotalUsd`) et le prix du filtre de date (`0,002 $ / post ou page`). Il ne reste qu'un test pilote optionnel 🧪 pour confirmer l'ordre exact de `RECENT_ACTIVITY` (§7).

---

## 1. Diagnostic

### 1.1 Le pipeline actuel (vérifié dans le code)

```mermaid
flowchart LR
    UI[Angular 22<br/>modale de filtres] -->|POST /api/scrape/trigger| BE[Spring Boot 3.3<br/>scrapeStatus en mémoire]
    BE -->|POST /scrape/start| PY[Flask<br/>IA + scraper + thread]
    PY -->|acteurs posts + groupes + commentaires| AP[(Apify)]
    PY -->|écrit| F[(fichiers JSON/CSV<br/>latest_scrape<br/>scraper_state<br/>discovered_posts<br/>progress.json)]
    BE -->|lit le volume partagé<br/>ou GET /scrape/latest-data| F
    BE -->|POST /predict/batch| PY
    BE -->|INSERT| DB[(PostgreSQL 15)]
    BE -.->|SSE /api/stream/events<br/>+ polling 2,5 s| UI
```

En résumé : le clic ouvre une modale de filtres, Spring lance un thread qui appelle Flask (`POST /scrape/start`, avec un repli `ProcessBuilder` local), Flask pilote Apify (pages, puis 3 groupes séquentiels si `cookies.json` existe, puis commentaires), écrit `latest_scrape.{json,csv}` et `progress.json`, puis Spring relit le fichier JSON sur le volume partagé, dédoublonne un à un, envoie les textes par lots de 50 à `/predict/batch` et insère en base. Côté Twitter/X, `twitter_scraper.py` est un stub de simulation (2 tweets factices) et le backend force `"source": "facebook"`.

### 1.2 Ce qui est mélangé

| # | Où | Problème | Conséquence | Correction v2 |
|---|---|---|---|---|
| M1 | Flask (`sentiment_api.py`) | Fait l'inférence **et** lance/pilote la collecte (thread + verrou `_scrape_lock`) | Deux métiers dans un service ; redémarrer l'IA tue la collecte | Flask = IA seulement ; collecteur sans mémoire piloté par Spring (§3.2) |
| M2 | État | Trois sources de vérité : `scrapeStatus` en mémoire (Spring), verrou et thread (Flask), fichiers `scraper_state.json`, `discovered_posts.json`, `latest_scrape.json`, `progress.json` | État perdu au redémarrage, statut « RUNNING » possiblement bloqué, aucun historique des collectes | Tables `collecte_job` et `post_collecte` (§4) |
| M3 | Couplage | Spring lit le fichier produit par Python via un volume Docker partagé (`SCRAPER_DIR`) | Contrat implicite et fragile (fichiers créés en `root`), impossible à tester séparément | Résultats renvoyés par l'API du collecteur (§3.2) |
| M4 | Règles | Mots-clés, regex et sources codés en dur dans `config.py` ; la table `configuration` (`mots_cles`, `urls_cibles`, `expression_cron`, `actif`) n'est jamais lue | Modifier une règle = redéployer ; la promesse du mémoire (mots-clés et cron configurables) n'est pas tenue | Tables `source_collecte`, `regle_filtrage` et `configuration`, lues par Spring (§4) |
| M5 | Filtrage éclaté | Qualité en Python (`_is_valuable_comment`), `data_cleaner.py` et `KEYWORDS_CONTEXT` inutilisés, dédoublonnage en Java, portée dans l'interface | Impossible de savoir pourquoi un commentaire a disparu ; incohérence entre `page_comments_scraper.py` et `fast_prefilter.py` | Deux étages nommés (contenu sans état, dédoublonnage avec état) et des compteurs par motif de rejet dans le job (§3.3) |
| M6 | Sélection des posts | « Goldmine » : tri par nombre de commentaires décroissant | Favorise les vieux posts énormes déjà collectés — et avec le cache corrompu (`comments_count = 0`), le tri ne trie plus rien (§1.4) | Sélection par **croissance** du compteur (delta) (§3.3) |
| M7 | Déclenchement | 100 % manuel, avec modale de filtres | Gros scrapes ponctuels au lieu de petites vérifications régulières | Cron lu dans `configuration` (§5) |
| M8 | Dédoublonnage | Une requête SQL par commentaire (`existsByExternalId`), puis `existsByContenuBrut` en Java + repli `md5(text)` en Python (L540) | Jusqu'à 2 250 requêtes SQL par collecte ; deux usagers qui écrivent la même phrase sont confondus si l'ID natif manque | Contrôle par lot (`IN (...)`), index unique existant, clé composite de repli (§4) |

### 1.3 Coût : ce que disait le rapport du 21 octobre et ce que montrent le code, les logs et les sources

| Affirmation du rapport | Ce que montrent les sources, le code et les mesures Phase 0 (API Apify) | Conséquence |
|---|---|---|
| Le coût vient de Chromium (RAM, Compute Units) | Modèle réel **`PAY_PER_EVENT`** ✅ (vérifié sur `RNCrsgzbfSy93bRFu` / `J2TByBghXEZIXpsVY`) : sur votre plan Free, **0,0025 $/commentaire** (`2,50 $/1 000`), **0,005 $/post** (`5,00 $/1 000`) et **0,001 $/lancement** (`actor-start`). `RNCrsgzbfSy93bRFu` a consommé seulement `0,042 CU` en 38 s mais coûté **2,136 $** (`854 × 0,0025 + 0,001`). | Le coût dépend strictement du **nombre d'items écrits dans le dataset**, pas de la RAM ni de la durée. Un run à 0 résultat coûte 0,001 $. |
| `since`, `maxComments`, `commentsPerPost`, `postUrls`, `commentsSortType` pilotent l'acteur | Confirmé dans `INPUT` Apify de `RNCrsgzbfSy93bRFu` et `J2TByBghXEZIXpsVY` ✅ : Apify reçoit ces paramètres inconnus, injecte `viewOption: "RANKED_UNFILTERED"` par défaut et marque **`filter-applied: 0`**. Sur `J2TByBghXEZIXpsVY` (`since: 2026-10-21T18:32:56Z`), `since` a été ignoré et `resultsLimit: 300` a ramené **573 posts** facturés **2,861 $**. | Chaque collecte incrémentale paye plein tarif sans filtre de date réel (`2,861 $` pour les pages + `0,751 $ × 2` pour deux groupes le 21/10 à 21:56 = **4,363 $** avant l'erreur 403). |
| `includeNestedComments: True` = « tous les fils » | Chaque réponse (jusqu'à 3 niveaux) est un item séparé, et la limite couvre commentaires et réponses ✅. Or dans les 5 dernières sessions JSON locales (jusqu'au 21/10), `is_reply` et `replies_count` valent `0` pour 100 % des commentaires. | Multiplie potentiellement les items facturés sans rien apporter dans la base actuelle. |
| `resultsLimit` ≈ 2 250 | Dans les runs réussis (`18/10` : 2 019 items sur 24 posts ; `21/10 20:32` : 854 items sur 15 posts, de 27 à 112/post), `resultsLimit` s'applique **par URL** ✅ tandis que `max_items` borne le run entier. | Sans filtre effectif, chaque run rachète tous les commentaires des posts ciblés (**2,136 $** par run sur 15 posts). |
| « Le filtre de date ne réduit pas le calcul » | Mesuré dans `pricingInfo` ✅ : l'add-on **`filter-applied`** (`onlyCommentsNewerThan` / `onlyPostsNewerThan`) coûte seulement **0,002 $ par post ou par page** (soit **+0,004 $** pour 2 pages ou **+0,01 $** pour 5 posts). | **Très rentable** : utiliser `onlyPostsNewerThan` à 0,004 $ évite de payer 2,86 $ de vieux posts ! |
| Crédits gratuits : 5 $ par mois | Confirmé ✅ (plan Free : 5 $ d'usage prépayé par mois sur chacun de vos deux comptes `airy_sidewall` et `innate_chickpea`) | À **2,50 $/1 000 commentaires** et **5,00 $/1 000 posts**, 5 $/mois = ~1 500 à 2 000 items max/mois. |

**Vérification effectuée (Phase 0 ✅)** : comptes identifiés via `.env` (`airy_sidewall` / `tougma617@gmail.com` pour le 21/10) et `sentiment-scraper/.env` (`innate_chickpea` / `o4115839@gmail.com` pour les 19–20/10).

### 1.4 Bugs critiques et fragilités détectés lors de l'audit du code et des logs

Au-delà des problèmes architecturaux du §1.2, l'inspection directe des sources et de `sentiment-scraper/data/logs/scraper.log` a mis en évidence 6 anomalies à corriger impérativement :

| # | Où (fichier / ligne) | Bug / Fragilité observée | Impact concret | Correction prévue |
|---|---|---|---|---|
| B1 | `page_comments_scraper.py` (`_fetch_page_posts`, L307–310) | L'appel groupé retourne tous les items des pages combinées, mais la boucle `for page_url in pages:` passe **tous** les `items` à `_filter_econcours_posts(items, page_url)` sans filtrer par page. | **Duplication ×2** de chaque post trouvé (`101 + 101 = 202 posts` dans `scraper.log` le 21/10) avant dédoublonnage par URL. | Filtrer selon l'URL source réelle de l'item (ou rattacher chaque post à sa `source_collecte` côté Spring). |
| B2 | `page_comments_scraper.py` (L703, L438, L442) & `NlpIntegrationService.java` (L68–83) | À la relecture de `discovered_posts.json`, `_filter_econcours_posts(raw_cached, "cache")` écrase `"page"` avec `"cache"` et lit `commentsCount` alors que le cache stocke `comments_count`. | Les 36 posts en cache ont tous `page="cache"` et `comments_count=0` : le tri Goldmine est cassé et **les 751 avis de `latest_scrape.json` portent `page="cache"`** ; `normalizePlatform` attribue alors des commentaires AGRE (`AgreBurkinaFaso`) à `Facebook (Fonction Publique)`. | Corriger immédiatement en Phase 1 si le cache reste utilisé ; supprimé définitivement en Phase 3 (`post_collecte` en base) + script SQL de réparation des lignes existantes via `url_origine` en Phase 2. |
| B3 | `page_comments_scraper.py` (`_fetch_group_posts`, L341–398) & `cookies.json` | Chaque groupe lance un run séquentiel de 150 items. Le 21/10, 300 items (Groupes 1 et 2) ont donné **0 post retenu** (filtres calibrés sur annonces officielles, pas sur discussions libres) avant l'erreur 403 sur Groupe 3/3. | Gaspillage massif de crédits pour 0 résultat + exposition d'un compte personnel via 7 cookies dans `cookies.json`. | Désactiver les groupes par défaut (risque R1), n'exécuter que si explicitement activé en base. |
| B4 | `sentiment_api.py` (`scrape_cancel`, L815–825) | `scrape_cancel()` change seulement `_scrape_state["status"] = "CANCELLED"` sans appeler l'abort Apify ni arrêter `_worker()`. | Le run Apify continue de tourner et de facturer ; `_worker()` écrase ensuite l'état à `DONE`. | Appeler `POST /v2/actor-runs/{runId}/abort` côté Apify et vérifier l'annulation dans le job (Phase 3). |
| B5 | `requirements.txt` (L7) & image Docker `nlp-api` | `apify-client==1.6.2` (janvier 2024) ne supporte pas `max_total_charge_usd` dans `ActorClient.start()` (vérifié via `inspect.signature` sur l'image Docker). | L'ajout naïf de `max_total_charge_usd` provoquerait une `TypeError` au lancement d'un run. | Mettre à niveau `apify-client` dans `requirements.txt` (+ rebuild Docker) ou passer par `max_items` / appel REST direct (Phase 1). |
| B6 | Modules non câblés & bugs périphériques | 1) `data_cleaner.py` n'est jamais appelé au scraping ; 2) `twitter_scraper.py` est un stub de 2 tweets factices ; 3) double polling (Spring 2 s + Angular 2,5 s) en plus du SSE ; 4) `AppConfig.restTemplate()` sans timeout ; 5) `api.service.ts` (L80) appelle `/api/dashboard/export/annotation` alors que `DashboardController` (L354) expose `/api/export/annotation` (404). | Code mort trompeur, risque de blocage thread HTTP sans timeout, et export d'annotation cassé côté front. | Nettoyer les modules morts (Phase 3), configurer les timeouts `RestTemplate` (Phase 2), corriger l'URL d'export et supprimer le polling redondant côté Angular (Phase 5). |

---

## 2. Les filtres : supprimer, garder, corriger

| Filtre actuel | Décision | Pourquoi | Devient |
|---|---|---|---|
| Portée dans l'interface : 30 / 180 / 365 jours, « Tout l'historique » | **Supprimer de l'interface** | Une fenêtre de dates ne réduit pas le coût : on paie les items renvoyés, et les chevauchements sont rachetés puis jetés par le dédoublonnage | Repère automatique (ligne suivante) |
| Case « Incrémental » | **Supprimer comme option** | Devient le seul comportement du quotidien | Mode `INCREMENTAL` par défaut |
| Max avis, `maxPosts`, `maxComments` saisis dans la modale | **Déplacer** | Ce sont des plafonds de sécurité, pas un choix d'usage | Configuration › Avancé : budget par collecte, budget mensuel |
| `since_iso` et `scraper_state.json` | **Garder le principe, migrer** | « Dernière collecte réussie − 2 h » est un bon repère, mais il doit vivre en base | `debut_le` du dernier `collecte_job` terminé |
| Cache `discovered_posts.json` | **Remplacer** | Un fichier ne sait pas dire quand revérifier un post — et l'implémentation actuelle écrase `page="cache"` et `comments_count=0` | Table `post_collecte` (`prochaine_verif_le`) |
| Mots-clés des posts (inclusion et exclusion) | **Garder** : c'est le filtre le plus rentable | Évite de payer des commentaires de posts hors sujet | `regle_filtrage` (portée `POST`), modifiable par l'admin |
| Mots-clés du commentaire (`KEYWORDS_STRONG` / `KEYWORDS_CONTEXT`) | **Ne pas rendre obligatoires sur les commentaires** *(corrigé ✅)* | Dans le code réel, `KEYWORDS_CONTEXT` est **inutilisé** et aucun mot-clé n'est exigé sur les commentaires. Exiger des mots-clés sur `portee='COMMENTAIRE'` rejetterait des avis valides (*« Le site ne passe pas depuis matin »*) | Règles `POST` pour le ciblage thématique ; `COMMENTAIRE` réservé à la qualité / anti-bruit / spam |
| Qualité : longueur ≥ 8, prières, félicitations seules, spam | **Garder en corrigeant** (voir ci-dessous) | Protège la qualité du jeu de données | `regle_filtrage` + compteurs par motif |
| Dédoublonnage par `external_id` | **Garder et renforcer** | Indispensable | Index unique existant (`idx_publication_external_id`) |
| Dédoublonnage par texte seul (`existsByContenuBrut` + `md5(text)` Python L540) | **Supprimer** | Deux usagers différents peuvent écrire la même phrase (« Je n'arrive pas à payer ») | Clé de repli : hash `(post, auteur, date, début du texte)` (`fb_<sha256>`), aussi appliqué dans `_fetch_all_comments` si `id` manque |

**Quatre corrections de fond sur les filtres de qualité**

- **`RE_SPAM` réelle dans le code** *(vérifié ✅ dans `page_comments_scraper.py` L54–57)* : la regex actuelle est `\b(whatsapp|inbox|contactez-moi au|contactez le \d{2}|vente de|disponible [àa] ouaga|prix en pv)\b`. Les mots `"opportunité"`, `"+226"`, `"bitcoin"` et `"crypto"` mentionnés dans l'ancien document du 21 octobre **ne sont pas dans le code Python** (le cas *"belle opportunité pour les jeunes"* n'est donc pas rejeté aujourd'hui). En revanche, `"whatsapp"` et `"inbox"` isolés peuvent rejeter des plaintes légitimes (*« contactez-moi sur WhatsApp, mon paiement est bloqué »*). Solution : garder les motifs commerciaux non ambigus (`vente de`, `disponible à ouaga`, `prix en pv`, `prêt d'argent`, `crypto`…) et traiter `whatsapp` / `inbox` / numéros par co-occurrence (au moins deux signaux commerciaux). À valider sur un échantillon de 100 commentaires rejetés.
- **`RE_PRAYER` et `RE_CONGRATS` vs `fast_prefilter.py`** : aligner les regex de rejet au scraping (`page_comments_scraper.py`) et celles du pré-filtre NLP (`nlp/fast_prefilter.py`). Écarter « bravo / merci / courage » est un choix défendable, à **documenter dans le mémoire comme biais assumé** (variante plus prudente : les conserver avec `hors_sujet = true` et les exclure seulement du score de satisfaction).
- **Ne pas imposer de mots-clés sur `COMMENTAIRE`** : tant qu'un post a passé le filtre `POST` e-Concours, tout commentaire de qualité sous ce post est potentiellement pertinent pour l'analyse de sentiment.
- **Aucun rejet silencieux** : chaque rejet incrémente un compteur par motif dans le job (« 12 rejetés : 7 trop courts, 3 félicitations, 2 spam »).

**Où reste-t-il une notion de date ?** Trois endroits seulement, tous invisibles dans l'usage quotidien : (1) le repère automatique « dernière collecte − 2 h » ; (2) `fenetre_posts_jours` (technique, 14 jours par défaut) : on ne regarde que les posts récents ; (3) le mode `HISTORIQUE`, rare, caché dans « Avancé », pour importer le passé d'une *nouvelle* source (date de début **et** plafond de coût obligatoires).

---

## 3. Architecture cible

### 3.1 Cinq règles

1. **Un seul propriétaire de l'état** : PostgreSQL, via Spring Boot. Plus aucun fichier d'état.
2. **Un seul chef d'orchestre** : Spring Boot (cron, budget, sélection des posts, dédoublonnage, appel de l'IA, insertion).
3. **Des exécutants sans mémoire** : le collecteur Python (Apify) et Flask NLP ne gardent rien entre deux appels.
4. **Tout ce qu'un administrateur peut vouloir changer est en base** : sources, règles, cron, budgets.
5. **Chaque collecte est tracée** : un job, des compteurs, un coût.

### 3.2 Schéma et responsabilités

```mermaid
flowchart LR
    CRON[Planificateur<br/>cron lu en base] --> ORC
    BTN[Bouton admin<br/>Collecter maintenant] --> ORC
    subgraph SPRING[Spring Boot : chef d'orchestre]
        direction TB
        ORC[Orchestrateur<br/>job + garde-fous budget]
        SEL[Sélection par delta<br/>des posts à interroger]
        DED[Dédoublonnage<br/>par lot + index unique]
        ORC --> SEL
        ORC --> DED
    end
    ORC <-->|1. posts récents<br/>2. posts à interroger<br/>3. commentaires filtrés| COL[Collecteur Python<br/>sans mémoire]
    COL <-->|acteur posts<br/>acteur commentaires| APIFY[(Apify)]
    DED -->|lots de 50| NLP[Flask NLP<br/>/predict/batch]
    DED -->|INSERT| DB[(PostgreSQL<br/>collecte_job<br/>post_collecte<br/>publication)]
    ORC -->|état et compteurs| DB
    ORC -.->|SSE| UI[Angular]
```

| Composant | Fait | Ne fait plus |
|---|---|---|
| **Spring Boot** | Cron, jobs, budget, sélection par delta, règles lues en base, dédoublonnage, appel NLP, insertion, SSE | — |
| **Collecteur Python** | Appelle Apify avec les paramètres reçus ; applique les règles de *contenu* reçues dans la requête ; renvoie les résultats par API | Écrire `latest_scrape.json`, `scraper_state.json`, `discovered_posts.json` ; décider de la portée ; garder un cache |
| **Flask NLP** | `/predict/batch` (CamemBERT), nettoyage du texte | Lancer ou suivre une collecte |
| **Angular** | Page Collecte, configuration, historique | La modale de filtres |

**Principe de partage des filtres** : tout ce qui ne dépend que du texte (mots-clés, longueur, spam) reste en Python, avec les règles envoyées par Spring ; tout ce qui dépend de la base (doublons, compteurs, budget) est en Java. Le code Python existant est donc réutilisé, pas réécrit.

**Contrat du collecteur** (HTTP interne, sans fichiers partagés)

| Appel | Entrée | Sortie |
|---|---|---|
| `POST /collect/posts` | `source` (type, url), `depuis`, `limite`, `regles` (portée `POST`) | `posts[]` : `url`, `externalPostId`, `publieLe`, `texte`, `nbCommentaires`, `qualifie`, `motifRejet` |
| `POST /collect/comments` | `jobId`, `postUrls[]`, `limite`, `plafondUsd`, `timeoutS`, `regles` (portée `COMMENTAIRE`) | 202 + `collectId` |
| `GET /collect/comments/{collectId}` | — | `statut`, `apifyRunId`, `coutUsd`, et à la fin `commentaires[]` + `rejetsParMotif{}` |
| `POST /collect/comments/{collectId}/cancel` | — | Arrête le run Apify |

Si le collecteur redémarre pendant un run, Spring reçoit un 404 et passe le job à `INTERROMPUE` : aucune donnée n'est perdue, car rien n'est stocké côté Python.

**Évolution possible** : Spring peut appeler directement l'API REST d'Apify (démarrer un run, suivre son statut, lire le dataset, l'arrêter). Le collecteur Python disparaît alors, et il ne reste que Spring, Flask NLP et la base. Les phases ci-dessous fonctionnent dans les deux cas.

### 3.3 Déroulé d'une collecte

```text
COLLECTE (mode INCREMENTAL — déclenchée par le cron ou par le bouton)

0. Garde-fous
   - un seul job EN_COURS (index unique en base) ; sinon refuser (HTTP 409)
   - budget restant du mois = budget_mensuel − Σ cout_usd du mois ; si ≤ 0 → job ECHEC « budget épuisé »
   - plafond de cette collecte = min(budget_par_collecte, budget restant)

1. Repère        : depuis = debut_le du dernier job TERMINEE − 2 h  (aucun job → mode INIT)

2. Découverte    : pour chaque source active → collecteur /collect/posts
                   (posts publiés depuis fenetre_posts_jours)
                   upsert dans post_collecte ; nouveau post → filtre mots-clés → qualifie = true/false (+ motif)

3. Sélection     : cibles = posts qualifiés, actifs, prochaine_verif_le ≤ maintenant
                   delta = nbCommentaires (maintenant) − compteur_fb_dernier
                   garder delta ≥ delta_minimum (ou post jamais interrogé), trier par delta décroissant,
                   limiter à max_posts_par_collecte
                   → aucune cible : job TERMINEE (0 nouveau), fin

4. Commentaires  : UN seul run Apify pour toutes les cibles
                   resultsLimit = min( Σ(delta × 1,3) + 5 , max_commentaires_par_collecte )

5. Filtres de contenu (sans état, règles lues en base) → compteurs par motif de rejet

6. Dédoublonnage (avec état) : SELECT external_id ... WHERE external_id IN (lot)
                   INSERT ... ON CONFLICT DO NOTHING

7. Analyse       : lots de 50 → /predict/batch → insertion Publication + AnalyseSentiment

8. Clôture       : par post : compteur_fb_dernier = nbCommentaires ;
                   intervalle_jours ×2 (maximum 30) s'il n'y a eu aucun nouveau commentaire, sinon 1 ;
                   prochaine_verif_le = maintenant + intervalle_jours
                   job : compteurs, cout_usd (lu sur le run Apify), statut, fin_le ; événement SSE data_updated
```

- **Mode `INIT`** (première exécution après la migration) : étapes 0 à 2 seulement, puis les compteurs de départ sont posés sans collecter de commentaires. Seuls les posts sont facturés.
- **Mode `HISTORIQUE`** (manuel, « Avancé ») : `depuis` est choisi par l'administrateur, le plafond de coût est obligatoire, et l'option `onlyCommentsNewerThan` peut être utilisée.
- Le compteur `nbCommentaires` vient du champ `comments` renvoyé par l'acteur de posts ✅. S'il baisse (commentaires supprimés), on le resynchronise sans collecter.

### 3.4 Paramètres Apify corrigés et budget

**Acteur de posts** (`apify/facebook-posts-scraper`) ✅

```json
{
  "startUrls": [
    { "url": "https://www.facebook.com/FonctionPublique.bf" },
    { "url": "https://www.facebook.com/AgreBurkinaFaso" }
  ],
  "resultsLimit": 30,
  "onlyPostsNewerThan": "2026-11-15"
}
```
*(Attention ✅ : `resultsLimit` s'applique **par page** dans `facebook-posts-scraper`. Ne plus multiplier par `len(pages)` comme à la ligne 290 de `page_comments_scraper.py`, et remplacer `since` par `onlyPostsNewerThan`.)*

**Acteur de commentaires** (`apify/facebook-comments-scraper`) ✅

```json
{
  "startUrls": [{ "url": "<url du post 1>" }, { "url": "<url du post 2>" }],
  "resultsLimit": 120,
  "includeNestedComments": false,
  "viewOption": "RECENT_ACTIVITY"
}
```

| Paramètre | Valeur | Raison |
|---|---|---|
| `startUrls` | Uniquement les posts sélectionnés, dans **un seul** run | Un run = des frais fixes ; on ne paie pas pour les posts sans nouveauté |
| `resultsLimit` | `min(Σ(delta × 1,3) + 5, plafond)` | Borne le nombre de commentaires extraits par URL ; couplé à `max_items` sur le run pour borner le total global |
| `includeNestedComments` | `false` | Chaque réponse est un item facturé ; dans nos 5 dernières sessions JSON, `is_reply` est déjà à `0` partout |
| `viewOption` | `RECENT_ACTIVITY` | Les plus récents d'abord 🧪 (à confirmer en Phase 0) |
| `onlyCommentsNewerThan` | Facultatif | Option facturée à part ✅ ; à n'activer que si le surcoût est acceptable |
| Options de run | `timeout_secs` (600 s), `max_items`, `maxTotalChargeUsd` (plafond du run), `build` épinglé | Aucun run interminable, aucune mauvaise surprise de coût ✅. **Note code (`apify-client==1.6.2`) ✅** : `max_total_charge_usd` n'est pas supporté en `1.6.2` — mettre à jour `apify-client` dans `requirements.txt` (+ rebuild Docker) ou utiliser `max_items` / paramètre HTTP `maxTotalChargeUsd`. |

**À supprimer du code** : `postUrls`, `maxComments`, `commentsPerPost`, `commentsSortType`, `since` (absents des schémas publiés).

**Grille de coût** (commentaires seulement, 1,40 $ / 1 000, tarif « à partir de » ; hors acteur de posts et hors option de date)
**Grille de coût réelle mesurée sur votre plan Free** (commentaires : **2,50 $ / 1 000**, soit `0,0025 $/item` + `0,001 $/run` ; posts : **5,00 $ / 1 000**, soit `0,005 $/item` ; add-on date `onlyPostsNewerThan` / `onlyCommentsNewerThan` : **+0,002 $/page ou post**)

| Nouveaux commentaires par collecte | Coût par collecte | Si collecte quotidienne (30 jours) |
| Nouveaux commentaires par collecte | Coût commentaires (+ `0,001 $` start) | Si collecte quotidienne (30 jours) |
|---|---|---|
| 20 | 0,03 $ | 0,84 $ |
| 50 | 0,07 $ | 2,10 $ |
| 100 | 0,14 $ | 4,20 $ |
| 200 | 0,28 $ | 8,40 $ |
| 20 | **0,051 $** | 1,53 $ |
| 50 | **0,126 $** | 3,78 $ |
| 100 | **0,251 $** | 7,53 $ |
| 200 | **0,501 $** | 15,03 $ |

Avec 5 $ gratuits par mois, on reste sous le plafond tant que le volume est inférieur à environ 100 nouveaux commentaires par jour. Au-delà, passer à une collecte tous les 2 ou 3 jours, ou utiliser la voie Graph API (§3.5). Budget par défaut recommandé : **4 $ par mois** (réserve de 20 %), **0,30 $ par collecte**.
Avec **5,00 $ gratuits par mois** au tarif Free (`2,50 $/1 000` commentaires et `5,00 $/1 000` posts), la capacité mensuelle est d'environ **1 500 à 2 000 commentaires** (découverte incluse), soit ~50 nouveaux commentaires/jour en collecte quotidienne (ou davantage en collectant tous les 2–3 jours / via Graph API §3.5). Budget par défaut recommandé : **4 $ par mois** (réserve de 20 %), **0,30 $ par collecte**. Grâce à `onlyPostsNewerThan` à seulement **0,002 $/page** (`0,004 $` pour 2 pages), la découverte ne consomme quasiment plus rien comparée aux `2,861 $` précédents.

### 3.5 Sources et connecteurs

Une interface unique côté collecteur : `listerPostsRecents(source, depuis)` et `recupererCommentaires(posts, depuis, limite)`, avec une implémentation par fournisseur (colonne `source_collecte.fournisseur`).

| Voie | Pour quelles sources | Principe | Coût | Réserves |
|---|---|---|---|---|
| **A. Graph API Meta** | Pages dont le **ministère est propriétaire** (ex. FonctionPublique.bf) | Jeton de Page ; commentaires lus via l'arête `/{post-id}/comments` avec `since` | 0 $ | La personne qui autorise doit pouvoir effectuer les tâches `MODERATE` et `CREATE_CONTENT` sur la Page ✅ ; les permissions de lecture d'engagement s'appliquent ✅ ; Page Public Content Access « peut être requis » ✅ 🧪 tester en mode Développement avec l'administrateur de la Page |
| **B. Apify** | Pages tierces (ex. AGRE) | Stratégie delta + plafonds (§3.3, §3.4) | ≈ 1,40 $ / 1 000 commentaires | Budget gratuit limité |
| **B. Apify** | Pages tierces (ex. AGRE) | Stratégie delta + plafonds (§3.3, §3.4) | **2,50 $ / 1 000** commentaires (`5,00 $ / 1 000` posts) | Budget gratuit limité (~2 000 avis/mois) |
| **C. Groupes** | Les 3 groupes de préparation aux concours | **Désactivés par défaut** | — | Voir risque R1 (§9) et bug B3 (§1.4) |
| Écartées | Playwright local, mbasic, RSS | — | — | Interfaces non supportées, blocages d'IP ou de cookies à votre charge, hors conditions d'utilisation de Facebook |

Esquisse de la voie A (noms exacts à vérifier dans la documentation Meta de la version utilisée) :

```text
GET /{page-id}/posts?fields=id,created_time,message,permalink_url,comments.summary(true).limit(0)&since=<date>
GET /{post-id}/comments?filter=stream&order=reverse_chronological&since=<date>&fields=id,message,created_time&limit=100
```

Le champ `since` est documenté ✅. Meta précise que l'ordre demandé peut être ignoré si les commentaires sont classés par pertinence ✅ : s'appuyer sur `since` et sur le dédoublonnage, et s'arrêter dès qu'une page entière ne contient que des identifiants connus. Ne pas demander le champ `from` (nom de l'auteur) : il n'est pas nécessaire.

---

## 4. Modèle de données

> **Compatibilité `schema.sql` (`spring.sql.init.mode=always`) ✅** : dans `backend/src/main/resources/application.properties`, `schema.sql` est exécuté à **chaque démarrage** de Spring Boot. Toutes les instructions ci-dessous sont donc écrites de façon **idempotente** (`IF NOT EXISTS`, `ON CONFLICT DO NOTHING`), et tiennent compte de l'index `idx_publication_external_id` déjà existant dans `schema.sql` (ligne 37).

```sql
-- Sources à surveiller (remplace les URLs codées en dur dans config.py)
CREATE TABLE IF NOT EXISTS source_collecte (
  id           BIGSERIAL PRIMARY KEY,
  eservice_id  BIGINT REFERENCES eservice (id) ON DELETE CASCADE,
  type         VARCHAR(10)  NOT NULL CHECK (type IN ('PAGE', 'GROUPE')),
  nom          VARCHAR(100) NOT NULL,
  url          TEXT         NOT NULL UNIQUE,
  fournisseur  VARCHAR(10)  NOT NULL DEFAULT 'APIFY' CHECK (fournisseur IN ('APIFY', 'GRAPH_API')),
  actif        BOOLEAN      NOT NULL DEFAULT TRUE
);

-- Règles de filtrage (valeurs initiales = celles de config.py)
CREATE TABLE IF NOT EXISTS regle_filtrage (
  id        BIGSERIAL PRIMARY KEY,
  eservice_id BIGINT REFERENCES eservice (id) ON DELETE CASCADE,
  portee    VARCHAR(12)  NOT NULL CHECK (portee IN ('POST', 'COMMENTAIRE')),
  action    VARCHAR(12)  NOT NULL CHECK (action IN ('INCLURE', 'EXCLURE', 'SPAM', 'LONGUEUR_MIN')),
  motif     TEXT         NOT NULL,          -- mot-clé, regex ou valeur numérique
  est_regex BOOLEAN      NOT NULL DEFAULT FALSE,
  libelle   VARCHAR(100) NOT NULL,          -- nom du motif affiché dans les compteurs de rejet
  actif     BOOLEAN      NOT NULL DEFAULT TRUE
);

-- État de chaque post suivi (remplace discovered_posts.json)
CREATE TABLE IF NOT EXISTS post_collecte (
  id                   BIGSERIAL PRIMARY KEY,
  source_id            BIGINT    NOT NULL REFERENCES source_collecte (id),
  external_post_id     VARCHAR(150),
  url                  TEXT      NOT NULL UNIQUE,
  publie_le            TIMESTAMP,
  qualifie             BOOLEAN   NOT NULL,                 -- passe le filtre de mots-clés ?
  motif_rejet          VARCHAR(100),
  compteur_fb_dernier  INTEGER   NOT NULL DEFAULT 0,       -- compteur Facebook au dernier contrôle
  derniere_verif_le    TIMESTAMP,
  prochaine_verif_le   TIMESTAMP,
  intervalle_jours     INTEGER   NOT NULL DEFAULT 1,
  actif                BOOLEAN   NOT NULL DEFAULT TRUE
);

-- Une ligne par collecte (remplace scrapeStatus en mémoire et scraper_state.json)
CREATE TABLE IF NOT EXISTS collecte_job (
  id                  BIGSERIAL PRIMARY KEY,
  eservice_id         BIGINT REFERENCES eservice (id) ON DELETE SET NULL,
  mode                VARCHAR(12) NOT NULL CHECK (mode IN ('INCREMENTAL', 'HISTORIQUE', 'INIT')),
  declencheur         VARCHAR(10) NOT NULL CHECK (declencheur IN ('CRON', 'MANUEL')),
  statut              VARCHAR(12) NOT NULL CHECK (statut IN ('EN_COURS', 'TERMINEE', 'ECHEC', 'ANNULEE', 'INTERROMPUE')),
  etape               VARCHAR(20),                         -- DECOUVERTE, SELECTION, COMMENTAIRES, ANALYSE, ENREGISTREMENT
  debut_le            TIMESTAMP   NOT NULL DEFAULT now(),
  fin_le              TIMESTAMP,
  depuis_utilise      TIMESTAMP,
  posts_vus           INT NOT NULL DEFAULT 0,
  posts_interroges    INT NOT NULL DEFAULT 0,
  commentaires_recus  INT NOT NULL DEFAULT 0,
  rejetes             INT NOT NULL DEFAULT 0,
  rejets_par_motif    TEXT,                                -- JSON {"trop court": 7, "spam": 2}
  doublons            INT NOT NULL DEFAULT 0,
  importes            INT NOT NULL DEFAULT 0,
  cout_usd            NUMERIC(8, 4) NOT NULL DEFAULT 0,
  apify_run_ids       TEXT,
  message             TEXT
);

-- Un seul job EN_COURS à la fois (verrou porté par la base, pas par la mémoire)
CREATE UNIQUE INDEX IF NOT EXISTS un_seul_job_en_cours ON collecte_job ((1)) WHERE statut = 'EN_COURS';

-- Table existante : rattacher les commentaires à leur post
-- Note : idx_publication_external_id existe déjà dans schema.sql (ligne 37) sur publication(external_id).
-- Vérifier d'abord : SELECT external_id, COUNT(*) FROM publication GROUP BY external_id HAVING COUNT(*) > 1;
ALTER TABLE publication ADD COLUMN IF NOT EXISTS post_collecte_id BIGINT REFERENCES post_collecte (id);

-- Réparation des lignes déjà mal attribuées à cause du bug B2 (page = 'cache') :
UPDATE publication
SET plateforme = 'Facebook (AGRE)'
WHERE url_origine ILIKE '%AgreBurkina%' AND plateforme <> 'Facebook (AGRE)';

-- Table existante : paramètres de la collecte (cron, actif, derniere_execution existent déjà)
ALTER TABLE configuration
  ADD COLUMN IF NOT EXISTS budget_mensuel_usd          NUMERIC(6, 2) NOT NULL DEFAULT 4.00,
  ADD COLUMN IF NOT EXISTS budget_par_collecte_usd     NUMERIC(6, 2) NOT NULL DEFAULT 0.30,
  ADD COLUMN IF NOT EXISTS max_posts_par_collecte      INT NOT NULL DEFAULT 10,
  ADD COLUMN IF NOT EXISTS max_commentaires_collecte   INT NOT NULL DEFAULT 150,
  ADD COLUMN IF NOT EXISTS delta_minimum               INT NOT NULL DEFAULT 5,
  ADD COLUMN IF NOT EXISTS fenetre_posts_jours         INT NOT NULL DEFAULT 14;

-- Valeurs initiales des sources (liées à e-Concours)
INSERT INTO source_collecte (eservice_id, type, nom, url, fournisseur)
SELECT id, 'PAGE', 'Fonction Publique', 'https://www.facebook.com/FonctionPublique.bf', 'APIFY'
FROM eservice WHERE nom_service = 'e-Concours'
ON CONFLICT (url) DO NOTHING;

INSERT INTO source_collecte (eservice_id, type, nom, url, fournisseur)
SELECT id, 'PAGE', 'AGRE', 'https://www.facebook.com/AgreBurkinaFaso', 'APIFY'
FROM eservice WHERE nom_service = 'e-Concours'
ON CONFLICT (url) DO NOTHING;
```

Budget consommé du mois : `SELECT COALESCE(SUM(cout_usd), 0) FROM collecte_job WHERE debut_le >= date_trunc('month', now());`

---

## 5. Planification (cron) et garde-fous

- **Table `configuration`** : `expression_cron`, `actif` et `derniere_execution` existent déjà ; on ajoute les plafonds (§4).
- **Piège n°1** : la valeur stockée (`0 0 * * 5`) est un cron Unix à **5 champs**. Spring (`CronExpression`) en attend **6**, secondes en premier : il faut préfixer `0 ` et valider l'expression avant de l'enregistrer.
- **Planificateur dynamique** : un `ThreadPoolTaskScheduler` et le `ScheduledFuture` conservé en mémoire ; quand l'administrateur enregistre un nouveau cron, on annule la tâche et on la replanifie, sans redémarrage.

```java
String spring = "0 " + config.getExpressionCron();               // 5 champs Unix -> 6 champs Spring
if (!CronExpression.isValidExpression(spring)) {
    throw new IllegalArgumentException("Expression cron invalide");
}
future = scheduler.schedule(this::lancerCollectePlanifiee,
        new CronTrigger(spring, ZoneId.of("Africa/Ouagadougou")));
```

- **Choix proposés dans l'interface** (au lieu de saisir un cron) : toutes les 6 heures · chaque jour à 02:00 · chaque lundi à 02:00 · personnalisé. **Défaut recommandé : chaque jour à 02:00**, suffisant pour un tableau de bord décisionnel.
- **Verrou** : l'index unique partiel (§4). Au démarrage de Spring, tout job resté `EN_COURS` passe à `INTERROMPUE`.
- **Échecs** : pas de relance en rafale ; la collecte suivante reprend au prochain passage du cron. Après 3 échecs consécutifs, la planification est suspendue et un bandeau le signale.
- **Annulation** : arrêter le run Apify (`POST /v2/actor-runs/{runId}/abort` ; l'ancienne route sous `/actors/...` est dépréciée ✅) ; ce qui a déjà été importé est conservé, le job passe à `ANNULEE`.
- **Coût réel** : lu sur le run Apify à la fin de chaque étape (champ d'usage du run ✅, nom exact à vérifier 🔍) et additionné dans `cout_usd`.
- **Coût réel** : lu sur le champ **`usageTotalUsd`** du run Apify à la fin de chaque étape (vérifié ✅ sur les runs via `GET /v2/actor-runs/{runId}`) et additionné dans `cout_usd`.

---

## 6. Interface d'administration

**Supprimer** : la modale de portée (tout / incrémental / 30 / 180 / 365 jours) et le champ « max avis ».

**Page « Collecte »**

- Bandeau d'état : dernière collecte réussie, prochain passage, budget du mois (ex. « 1,20 $ sur 4,00 $ »).
- Un seul bouton : **Collecter maintenant** (mode `INCREMENTAL`), désactivé si un job est en cours. Un lien discret « Importer l'historique » ouvre le mode `HISTORIQUE` (date de début et plafond de coût obligatoires, avec une estimation).
- Progression **par étapes**, pas en pourcentage : Découverte → Sélection → Commentaires → Analyse → Enregistrement, avec des compteurs réels (« 128 reçus · 94 analysés »). Barre déterminée seulement pendant l'analyse (le total y est connu), animation indéterminée pendant les phases Apify ; temps écoulé affiché, pas de temps restant.
- Bouton **Annuler**, confirmation de fin avec bilan : importés, doublons, rejetés par motif, coût, durée, lien vers le tableau de bord. En cas d'échec : cause lisible et bouton « Réessayer ».
- **Historique** des collectes (date, déclencheur, statut, durée, importés, coût), alimenté par `collecte_job`.

**Page « Configuration »** : sources (ajouter, désactiver), règles de filtrage avec une zone « tester un texte » (retenu ou rejeté, et pourquoi), cron (choix proposés), budgets.

**Décideur** : aucun détail de collecte, seulement « Données à jour au … » *(et décider si la colonne `auteur` de `dashboard.html` affiche `Anonyme` / un pseudonyme hashé selon le risque R2)*.

**Compatibilité** : garder les routes réellement existantes (`POST /api/scrape/trigger`, `GET /api/scrape/status`, `DELETE /api/scrape/cancel`, flux SSE **`/api/stream/events`** ✅) pour limiter les changements du front ; supprimer le polling redondant côté Angular quand le SSE suffit ; corriger la route d'export annotation dans `api.service.ts` (`/api/export/annotation` au lieu de `/api/dashboard/export/annotation`). Le corps de `trigger` devient `{ mode, depuis?, plafondUsd? }`. Ajouter `GET /api/scrape/jobs` (historique) et accepter éventuellement `POST` en plus de `DELETE` sur `/api/scrape/cancel`.

---

## 7. Plan de migration

Chaque phase est livrable seule et se termine par un critère vérifiable. Durées : ordre de grandeur, avec un assistant de code.

| Phase | Contenu | Fichiers concernés | Terminé quand |
|---|---|---|---|
| **0. Mesurer** (30 min, aucun code) | Console Apify → derniers runs (`RNCrsgzbfSy93bRFu`, `J2TByBghXEZIXpsVY`) : onglets *Input*, *Output*, *Usage*. Comparer le nombre d'items reçus au « X nouvelles sur Y collectées » du dernier message de fin (part de doublons). *(Déjà vérifié localement ✅ : 854 items sur 15 posts le 21/10, 27 à 112/post, `is_reply=0`.)* 🧪 Pilote : 2 posts, `resultsLimit: 20`, `includeNestedComments: false`, `viewOption: RECENT_ACTIVITY` → l'ordre est-il récent d'abord ? quel coût ? 🧪 Même pilote avec `onlyCommentsNewerThan: "3 days"` → surcoût de l'option ? | — | Le tableau « avant » est rempli : coût par collecte, items reçus, % de doublons (sert de référence pour le mémoire) |
| **0. Mesurer** (**✅ Mesures AVANT complétées**) | Comptes identifiés (`airy_sidewall` / `tougma617@gmail.com`, `innate_chickpea` / `o4115839@gmail.com`) et métriques extraites par API : **Commentaires (`RNCrsgzbfSy93bRFu`, 21/10)** = `2,136 $` (`854` items bruts → `751` retenus, `12,1 %` bruit, `100 %` doublons vs veille, `0,0025 $/commentaire`) ; **Posts + Groupes (`J2TByBghXEZIXpsVY` + 2 groupes, 21/10)** = `4,363 $` (`573 + 300` items, `filter-applied: 0`, `0` commentaire avant erreur 403) ; **Add-on date** = `0,002 $/item` (`posts-scraper`) et `0,002 $/post` (`comments-scraper`) ; **`RECENT_ACTIVITY`** confirmé ✅ décroissant sur le dataset `KoDsnT579gM5l0inL`. | — | Tableau « avant » rempli ✅ |
| **1. Corriger les appels Apify & bugs critiques du scraper** (½ jour) | 1) Remplacer `run_input` des **deux** acteurs (`facebook-comments-scraper` et `facebook-posts-scraper`) par les schémas valides (§3.4) et supprimer les paramètres inconnus (`postUrls`, `maxComments`, `commentsPerPost`, `commentsSortType`, `since`) ; 2) Corriger la duplication ×2 dans `_fetch_page_posts` (B1) et l'écrasement `page="cache"` / `comments_count=0` dans `discovered_posts.json` (B2) ; 3) `includeNestedComments: false`, `resultsLimit` = 40 × nb posts (max 200), limiter aux 5 posts les plus récents **triés par date** ; 4) Passer `timeout_secs=600` et `max_items`, et mettre à jour `apify-client` dans `requirements.txt` (+ rebuild Docker) pour `max_total_charge_usd=0.30` (B5) ; 5) Remplacer le repli `md5(text)` L540 par le hash composite ; 6) Logger `run_input`, nb d'items et coût lu sur le run Apify. | `page_comments_scraper.py`, `requirements.txt`, `config.py` | L'onglet *Input* d'un run montre uniquement les champs valides ; aucun `"page": "cache"` ; une collecte de 5 posts coûte < 0,30 $ ; deux collectes d'affilée : la seconde n'importe presque rien et ne coûte pas plus que la première |
| **2. Base de données & ingestion** (**✅ Complétée**) | Tables/colonnes idempotentes dans `schema.sql` (`source_collecte`, `regle_filtrage`, `post_collecte`, `collecte_job`, `un_seul_job_en_cours`, `echecs_consecutifs`) ; réparation `plateforme = 'Facebook (AGRE)'` ; `NlpIntegrationService` (CSV + Map unifiés, `resolveExternalId` SHA-256 aligné Python, dédoublonnage par lots de 500) ; timeouts `AppConfig` (`10s` / `120s`). | `schema.sql`, `NlpIntegrationService.java`, `AppConfig.java`, entités | Double exécution `schema.sql` idempotente sur Postgres 15 ; `4/4` tests `NlpIntegrationServiceTest` ; `RE_SPAM` Python sans faux positifs (T9, T10, T11) |
| **3. Orchestrateur et collecteur sans mémoire** (**✅ Complétée**) | Spring : `CollecteOrchestrator`, `PostSelector`, `CollecteController`, `SseBroadcastService` (reprise au démarrage `INTERROMPUE`, découverte sur fenêtre glissante `fenetre_posts_jours`). Python : `/collect/posts`, `/collect/comments`, `/collect/abort`, `/collect/status` sans fichiers d'état ; suppression de `data_cleaner.py` & `twitter_scraper.py` et du volume partagé `backend`. | `CollecteOrchestrator.java`, `PostSelector.java`, `CollecteController.java`, `DashboardController.java`, `sentiment_api.py`, `page_comments_scraper.py`, `main.py`, `docker-compose.yml` | Tests E2E HTTP/Postgres (`INIT`, T1, T2, T3, T5, T6, T8, T9, T10, T11) ✅ |
| **4. Cron et budgets** (**✅ Complétée**) | `CollecteScheduler` dynamique (`ThreadPoolTaskScheduler`, cron Unix 5 champs → Spring 6 champs, fuseau `Africa/Ouagadougou`, défaut `0 2 * * *`), préréglages `/api/admin/config/presets`, plafond mensuel bloquant sans appel Apify (T4), plafonnement au reste mensuel, suspension automatique après 3 échecs consécutifs + événement SSE `schedule_suspended`. | `Configuration.java`, `ConfigurationDTO.java`, `ConfigurationController.java`, `CollecteScheduler.java`, `CollecteOrchestrator.java` | `19/19` tests JUnit + vérification HTTP T4 & T7 sur Postgres 15 ✅ |
| **5. Interface** (**✅ Complétée**) | Page `/admin/collecte` (pilotage manuel `Collecter maintenant`, mode avancé `HISTORIQUE` avec date + plafond USD obligatoires, 5 étapes sans faux `%` pendant Apify, annulation/reprise, motifs de rejet, historique `collecte_job`) ; page `/admin/config` (préréglages cron, budgets, CRUD `source_collecte` & `regle_filtrage` + bac à sable `Tester un texte`) ; suppression modale/polling 2,5 s ; correction `/api/export/annotation` ; anonymisation Décideur `Usager #<id>` (R2) + `lastUpdated`. | `api.service.ts`, `app.routes.ts`, `collecte/*`, `admin-dashboard/*`, `config/*`, `users/users.html`, `dashboard/dashboard.html`, `SourceCollecteController.java`, `RegleFiltrageController.java` | Build Docker Angular sans erreur, `npx`/bundle propres, flux HTTP complets vérifiés ✅ |
| **6. Option Graph API** *(optionnelle, hors périmètre livré — en attente accès Page)* | Connecteur de la voie A (§3.5) | collecteur, `source_collecte.fournisseur` | Une collecte à 0 $ sur la page du ministère |
| **7. Validation et mémoire** (**✅ Complétée**) | Campagne réelle Apify (`innate_chickpea`) + CamemBERT v3 + Postgres 15 + Nginx Frontend, réconciliation `pricingPerEvent`/`chargedEventCounts`, tableau Avant/Après, mise à jour §8 et §10 du mémoire. | `COLLECTE_V2_ETAT_DES_LIEUX_ET_REFONTE.md`, `CollecteOrchestrator.java` (`resolveDepuis`), `page_comments_scraper.py` (consolidation coût Apify) | `19/19` tests JUnit + `PHASE7_LIVE_E2E_PASSED` (Apify réel + CamemBERT réel) ✅ |

---

## 8. Tests d'acceptation et bilan Avant / Après

### 8.1 Statut vérifié des critères T1–T11

| # | Scénario | Résultat attendu | Vérification Phase 7 (état réel observé) |
|---|---|---|---|
| T1 | Collecte sans nouveau commentaire | Aucun appel à l'acteur de commentaires ; job `TERMINEE` ; coût limité à l'acteur de posts | ✅ **Validé en réel Apify** (`OSp5P0SRFL0lGiuIr`) : `30` posts scannés sur `FonctionPublique.bf` + `AgreBurkinaFaso` (`fenetre_posts_jours=30`), `posts_interroges=0`, `importes=0`, `cout_usd=0,2110 $` (`16,7 s`). |
| T2 | Nouveaux commentaires sur un seul post qualifié | Seul ce post est interrogé ; nouveaux commentaires filtrés, classés et importés | ✅ **Validé en réel Apify + CamemBERT v3** sur 1 post historique e-Concours `AgreBurkinaFaso` amorcé (`pfbid02Qr1...`, juin 2026) : `posts_interroges=1` (`Vs7xD0CIdozEMCAaf` + `jADVT8hCnplCXBFmc`), `15` commentaires reçus, `1` rejeté (`Trop court`), **`14` importés** (`10` `NEUTRE` conf. moy. `0,921`, `4` `NEGATIF` conf. moy. `0,700`), `0` doublon, `37,4 s` ; également vérifié en JUnit (`CollecteOrchestratorTest`). |
| T3 | Relance immédiate d'une collecte | `0` importé, `0` doublon créé, aucun appel commentaires | ✅ **Validé en réel Apify** (`mZxzLTDnVEmg1GIMW`) : `posts_interroges=0`, `commentaires_recus=0`, `importes=0`, `doublons=0`, `cout_usd=0,2110 $` (coût de découverte ; `0,0000 $` de commentaires). *(Voir note cadence §8.2 sur le coût de découverte.)* |
| T4 | Budget mensuel épuisé | Job `ECHEC` (budget), aucun appel Apify, bandeau dans l'interface | 🧪✅ **Validé en JUnit & HTTP Postgres 15** (`CollecteOrchestratorTest#exhaustedMonthlyBudgetFailsWithoutCallingApify_T4`, vérification Phase 4 sans appel Apify). |
| T5 | Annulation en plein milieu | Run Apify arrêté (`abort` confirmé), données déjà importées conservées, job `ANNULEE` | 🧪✅ **Validé en JUnit & HTTP/mock Flask** (`CollecteOrchestratorTest#abortCancelsApifyRunAndMarksJobCancelled_T5`, tests Phase 3 `POST /collect/abort` + `DELETE /api/scrape/cancel`). |
| T6 | Redémarrage de Spring pendant une collecte | Job `INTERROMPUE` au redémarrage, nouvelle collecte possible | 🧪✅ **Validé en JUnit & Postgres 15** (`CollecteOrchestratorTest#startupRecoveryMarksRunningJobsInterrupted_T6` + test d'intégration Phase 3). |
| T7 | Cron modifié depuis l'interface | Prochain passage recalculé, sans redémarrage | 🧪✅ **Validé en JUnit & HTTP Postgres 15** (`CollecteSchedulerTest`, contrôle Phase 4 `PUT /api/admin/config/{id}`). |
| T8 | Posts hors sujet / résultats | Jamais interrogés pour les commentaires ; motif visible dans `post_collecte` | ✅ **Validé en réel Apify** sur les 30 posts découverts le 29/11 : `19` « Hors sujet : résultats », `7` « Aucun mot-clé cible », `3` « Hors sujet : conseil des ministres », `1` « Texte vide » ; `0` acteur commentaires lancé dessus. |
| T9 | Commentaire légitime avec « WhatsApp » / « opportunité » | Retenus (`_is_commercial_spam` par co-occurrence ≥ 2 signaux) | ✅ **Validé en tests Python & JUnit** (`PostSelectorTest#filterCommentsRetainsLegitimateCitizenCommentsAndBlocksMultiSignalSpam_T9`). |
| T10 | Deux usagers écrivent la même phrase sous le même post | Conservés avec identifiants distincts (`fb_<sha256>` aligné Python/Java) | ✅ **Validé en tests Python & JUnit** (`NlpIntegrationServiceTest`). |
| T11 | Collecte sur pages officielles (Fonction Publique + AGRE) | Aucun post dupliqué ×2 ; tous les avis AGRE sous `Facebook (AGRE)`, aucun `"page": "cache"` | ✅ **Validé en réel Apify + Postgres 15** : `30` posts uniques découverts (15/page) ; `14/14` avis importés classés sous `Facebook (AGRE)` et exposés dans `/api/stats` (`volumeBySource`) et `/api/export/annotation` (`HTTP 200`, `5 576` octets). |

### 8.2 Tableau comparatif Avant (Phase 0) vs Après (Phase 7)

| Indicateur mesuré | **AVANT** (Phase 0 — 21/10, sans v2) | **APRÈS — `INIT` / `T1` / `T3` sans delta** (Phase 7 réel — 29/11) | **APRÈS — `T2` avec 1 post ciblé** (Phase 7 réel — 29/11) | Écart / Enseignement |
|---|---|---|---|---|
| **Run Apify posts (`KoJrdxJCTtpon81KY`)** | `J2TByBghXEZIXpsVY` + 2 groupes : `573 + 300` items → **`4,363 $`** (puis HTTP 403 sur groupe 3) | `jYfhpvcLOIN85xYF0` / `OSp5P0SRFL0lGiuIr` / `mZxzLTDnVEmg1GIMW` : **`30` posts** → **`0,2110 $`** (`16,7–23,0 s`) | `Vs7xD0CIdozEMCAaf` : **`30` posts** → **`0,2110 $`** (`11,2 s` acteur) | **-95,2 %** sur la phase découverte (suppression des groupes cookies par défaut + `resultsLimit=15/page` + `onlyPostsNewerThan`) |
| **Run Apify commentaires (`us5srxAYnsrkgUv2v`)** | `RNCrsgzbfSy93bRFu` : `15` posts, `854` items bruts (`751` retenus, **`100 %` doublons** vs veille) → **`2,1360 $`** | **Aucun lancement** (`posts_interroges = 0`) → **`0,0000 $`** | `jADVT8hCnplCXBFmc` : **`1` post**, `15` commentaires bruts → **`0,0385 $`** facturé Apify (`0,2285 $` consol. job incl. découverte ; diff. `0,021 $` d'agrégation tardive Apify sur le run commentaires) | **-100 %** sur commentaires à delta nul ; **`-98,2 %`** sur collecte ciblée d'un post actif vs rafale sur 15 posts |
| **Coût total d'une session** | **`6,499 $`** cumulés le 21/10 (dépasse le quota mensuel Free de 5 $ en 1 journée) | **`0,2110 $`** | **`0,2495 $`** réel Apify (`0,2110 $` découverte + `0,0385 $` commentaires) | Budget maîtrisé sous plafond (`budget_par_collecte_usd`, `max_total_charge_usd`, garde-fou `4,00 $/mois`) |
| **Part de doublons sur relance immédiate** | Jusqu'à **100 %** (`854/854` déjà en base rachetés) | **`0` doublon, `0` item racheté** | **`0` doublon** (`14` nouveaux importés / `15` reçus ; relance `T3` : `0` doublon) | Dédoublonnage pré-appel Apify via `post_collecte` + contrôle par lots SQL |
| **Traçabilité & attribution source** | `scraper_state.json`, `discovered_posts.json` (`page="cache"` sur 751 avis), `progress.json` | 100 % PostgreSQL (`collecte_job`, `post_collecte`, `0` fichier d'état) ; `30` rejets motivés | **`14` avis** classés `Facebook (AGRE)` + classifiés par **CamemBERT v3** (`10` `NEUTRE`, `4` `NEGATIF`) | Suppression totale de B1/B2 ; export `/api/export/annotation` `HTTP 200` (`5 576 o`, 15 lignes) |

> **Constat budgétaire empirique important issu de la Phase 7 (pour l'exploitation)** : grâce à la lecture réelle de `pricingInfo` (`0,001 $/start` + `0,005 $/post` + `0,002 $/post` pour `onlyPostsNewerThan`), une découverte quotidienne à `30` posts (`0,211 $/jour`) consommerait à elle seule `~6,33 $/mois` (> plafond gratuit de `4–5 $/mois`). En hors-campagne, privilégier le préréglage **`0 2 */3 * *`** (tous les 3 jours, `~2,11 $/mois` pour la découverte, laissant `~1,89 $/mois` ≈ `750` nouveaux commentaires ciblés) ou **`0 0 * * 5`** hebdomadaire (`~0,84 $/mois` de découverte), et réserver la cadence quotidienne (`0 2 * * *`) au pic des inscriptions e-Concours. Le plafond mensuel `budget_mensuel_usd = 4,00 $` (T4) protège dans tous les cas le quota Apify.

---

## 9. Risques et points d'attention

| # | Risque | Mesure |
|---|---|---|
| R1 | **Groupes Facebook via cookies de session** : risque de blocage du compte personnel utilisé, non-respect des conditions d'utilisation de Facebook, données de membres de groupes fermés | Désactiver par défaut ; n'activer que pour des groupes publics ou avec l'accord de leurs administrateurs ; ne jamais utiliser un compte personnel |
| R2 | **Données personnelles** : les commentaires contiennent des noms et des profils | Ne pas stocker le nom ni le profil de l'auteur (un hash suffit pour dédoublonner) ; adapter `dashboard.html` qui affiche aujourd'hui `pub.auteur \|\| 'Anonyme'` ; vérifier avec la DSI les exigences de la loi burkinabè sur la protection des données personnelles (autorité : CIL) 🔍 ; le mentionner dans le mémoire |
| R3 | **Dépendance à un acteur tiers** : le schéma d'entrée peut changer | Épingler `build` une fois validé ; test de fumée hebdomadaire (1 post, 5 résultats) |
| R4 | **Compteurs Facebook imparfaits** (réponses comptées, suppressions) | Marge de 30 % sur `resultsLimit` ; resynchronisation du compteur quand il baisse |
| R5 | **Budget gratuit limité** : ≈ 3 500 commentaires par mois | Budget mensuel et plafond par collecte ; voie Graph API pour les pages du ministère |
| R5 | **Budget gratuit limité** : ≈ **1 500–2 000 commentaires/mois** au tarif Free (`2,50 $/1 000`) | Budget mensuel et plafond par collecte ; voie Graph API pour les pages du ministère |
| R6 | **Biais des filtres de qualité** (félicitations écartées, faux positifs du spam) | Compteurs par motif, échantillon de contrôle, limite assumée dans le mémoire |
| R7 | **`resultsLimit` vs `max_items`** : les sessions locales montrent que `resultsLimit` borne par URL (27 à 169 avis répartis sur 15 à 24 posts), mais un run très large peut consommer le budget | Borner `resultsLimit` par URL **et** passer `max_items` + `maxTotalChargeUsd` au niveau du run ; séparer les très gros posts si besoin |
| R8 | **Prix de `onlyCommentsNewerThan` inconnu** | Mesurer en Phase 0 ; sinon se contenter de `RECENT_ACTIVITY` + `resultsLimit` borné |
| R8 | **Prix de `onlyCommentsNewerThan` / `onlyPostsNewerThan`** (vérifié ✅) | Mesuré sur `fK8bTnOcb4jWf3TCR` et `pricingInfo` : **+0,002 $/post scrappé** sur `posts-scraper` (total `0,007 $/post`, d'où la limite `resultsLimit=15`) et **+0,002 $/post** sur `comments-scraper` (`0,01 $` pour 5 posts). Très rentable si borné par `resultsLimit` + `maxTotalChargeUsd`. |

---

## 10. Impact sur le mémoire

- **Incohérences corrigées par la refonte v2** : l'ancien texte accompagnant la figure 4 décrivait `POST /scrape`, un fichier `progress.json` relu toutes les trois secondes, un appel `/predict` par commentaire, une route `/import`, et des URL cibles « chargées depuis la configuration en base ». Le code v2 aligne désormais l'architecture sur ce que défend le mémoire : la table `configuration`, `source_collecte` et `regle_filtrage` sont effectivement lues en PostgreSQL ; Spring Boot orchestre `POST /api/scrape/trigger` (piloté depuis `/admin/collecte` ou par le planificateur dynamique `CollecteScheduler` en `Africa/Ouagadougou`), pilote le collecteur Python sans mémoire (`/collect/posts`, `/collect/comments`, `/collect/abort`), notifie l'interface via le flux SSE `/api/stream/events` (sans polling 2,5 s ni `progress.json`), analyse les textes par lots de 50 via `/predict/batch` (CamemBERT v3 + repli TF-IDF/SVC) et dédoublonne en base par lot (`IN (...)`).
- **Figure 4 actualisée — Architecture v2 de collecte sélective par delta et d'analyse NLP** :

```mermaid
flowchart LR
    UI["Angular 22 /admin/collecte"] -->|"POST /api/scrape/trigger"| ORC["Spring Boot : CollecteOrchestrator"]
    CRON["CollecteScheduler (cron DB)"] --> ORC
    ORC <-->|"Sources, règles, jobs, compteurs"| DB[("PostgreSQL 15")]
    ORC -->|"1. POST /collect/posts (fenetre_posts_jours)"| PY["Collecteur Python sans mémoire"]
    PY -->|"facebook-posts-scraper"| AP[("Apify API v2")]
    ORC -->|"2. PostSelector (règles POST + delta >= deltaMinimum)"| ORC
    ORC -->|"3. POST /collect/comments (posts ciblés)"| PY
    PY -->|"facebook-comments-scraper"| AP
    ORC -->|"4. Règles COMMENTAIRE + dédoublonnage SQL par lot"| ORC
    ORC -->|"5. POST /predict/batch (lots de 50)"| NLP["Flask IA : CamemBERT v3"]
    ORC -->|"INSERT publication + analyse_sentiment"| DB
    ORC -.->|"SSE /api/stream/events"| UI
    ORC -.->|"DELETE /api/scrape/cancel -> POST /collect/abort"| PY
```

- **Texte d'accompagnement suggéré pour la Figure 4** : *« La collecte repose sur une séparation stricte entre l'orchestrateur Spring Boot (seul propriétaire de l'état dans PostgreSQL) et le collecteur Python sans mémoire. À chaque exécution (manuelle ou planifiée par `CollecteScheduler` selon `expression_cron`), `CollecteOrchestrator` vérifie d'abord les garde-fous budgétaires mensuel et unitaire puis interroge `POST /collect/posts` sur les sources actives dans `source_collecte`. Le moteur `PostSelector` applique ensuite les règles d'inclusion/exclusion (`regle_filtrage`) et ne retient que les posts qualifiés ayant enregistré une croissance réelle de commentaires (`delta >= delta_minimum`) depuis la dernière vérification tracée dans `post_collecte`. Seuls ces posts cibles sont soumis à `POST /collect/comments`, réduisant drastiquement le volume facturé à l'item par Apify. Les commentaires retenus après filtrage qualité et dédoublonnage par lot (`external_id` SHA-256) sont classés par CamemBERT via `POST /predict/batch`, persistés en base et diffusés en temps réel à l'interface administrateur par SSE (`/api/stream/events`). »*
- **Diagramme d'états à intégrer (`collecte_job`)** :

```mermaid
stateDiagram-v2
    [*] --> EN_COURS : "Verrou unique DB (un_seul_job_en_cours)"
    EN_COURS --> TERMINEE : "Cycle complet achevé (echecsConsecutifs = 0)"
    EN_COURS --> ANNULEE : "DELETE /api/scrape/cancel + abort Apify"
    EN_COURS --> ECHEC : "Budget épuisé (T4) ou erreur critique (3 échecs -> suspension cron)"
    EN_COURS --> INTERROMPUE : "Redémarrage serveur (reprise au démarrage)"
    TERMINEE --> [*]
    ANNULEE --> [*]
    ECHEC --> [*]
    INTERROMPUE --> [*]
```

- **Tableaux et justifications à reprendre dans le mémoire** : justification « facturation Apify `PAY_PER_EVENT` (`0,0025 $/commentaire`, `0,005 $/post`, add-on date `+0,002 $/item`) → stratégie par delta + exclusion des posts résultats/cérémonies », tableau des paramètres Apify et plafonds (§3.4), et bilan quantitatif Phase 0 vs Phase 7 (§8.2).
- **Choix de l'outil** : compléter « Alternatives considérées » avec la Graph API (perspective à 0 $ pour les pages gérées par le ministère, Phase 6) et préciser pourquoi Playwright local et `mbasic` ont été écartés.
- **Limites et éthique** : budget gratuit mensuel limité (importance du réglage `0 2 */3 * *` hors-pic vs quotidien en campagne), dépendance à un acteur tiers, biais assumé des filtres de qualité (« félicitations / prières isolées »), désactivation par défaut des groupes à cookies (R1), et pseudonymisation côté Décideur (`Usager #<id>` dans `dashboard.html`, sans exposition de l'identité brute des usagers conformément à R2 et aux exigences de la CIL).

---

## 11. Sources

- Apify, *Run Actor* (options `timeout`, `maxItems`, `maxTotalChargeUsd`, `build`, `waitForFinish`, statuts du run) : https://docs.apify.com/api/v2/actors-runs-post
- Apify, *Abort run* : https://docs.apify.com/api/v2/actors-run-abort-post.md
- Apify, événements de webhooks : https://docs.apify.com/platform/integrations/webhooks/events
- Apify, `apify/facebook-comments-scraper`, schéma d'entrée (`startUrls`, `resultsLimit`, `includeNestedComments`, `viewOption`, `onlyCommentsNewerThan`) : https://apify.com/apify/facebook-comments-scraper/input-schema
- Apify, `apify/facebook-comments-scraper`, fiche (« à partir de 1,40 $ pour 1 000 commentaires », réponses comptées dans la limite) : https://apify.com/apify/facebook-comments-scraper
- Apify, `apify/facebook-posts-scraper`, exemple d'entrée et champs de sortie : https://apify.com/apify/facebook-posts-scraper/examples/facebook-posts-engagement-metrics.md
- Apify, tarifs (plan Free : 5 $ d'usage prépayé par mois) : https://apify.com/pricing.md
- Meta, *Pages API — Comments and @mentions* : https://developers.facebook.com/documentation/pages-api/comments-mentions.md
- Meta, *Graph API — Page post comments* : https://developers.facebook.com/docs/graph-api/reference/page-post/comments/

---

## Annexe A — Carte de l'existant : fichier → devenir

| Fichier ou fonction actuel | Rôle actuel | Devenir en v2 |
|---|---|---|
| `frontend/.../admin-dashboard.ts` (`onScopeChange`, `scrapeParams`, polling 2,5 s, SSE) | Modale de portée et suivi | Page Collecte + Configuration ; SSE `/api/stream/events` conservé ; polling redondant supprimé |
| `frontend/.../api.service.ts` (`/stream/events`, `/dashboard/export/annotation`, `DELETE /scrape/cancel`) | Client HTTP Angular 22 | Corriger `/api/export/annotation` (L80) ; aligner `trigger` / `jobs` / `cancel` |
| `frontend/.../dashboard.html` (`pub.auteur`) | Affichage de l'auteur dans la vue Décideur | Conserver « Anonyme » ou pseudonyme hashé selon décision R2 |
| `backend/.../DashboardController.java` (`triggerScraping`, `ExecutorService`, `scrapeStatus`, `cancelScraping`) | Déclenchement et état en mémoire | `CollecteController` + `CollecteOrchestrator` + `collecte_job` |
| `backend/.../NlpIntegrationService.java` (`existsByExternalId`, `existsByContenuBrut`, `normalizePlatform`, lots de 50) | Dédoublonnage, analyse, insertion | Conservé ; dédoublonnage par lot ; suppression de `existsByContenuBrut` ; timeouts `RestTemplate` (`AppConfig.java`) |
| `backend/.../entity/Configuration.java` & `schema.sql` | Cron et actif, jamais lus | Lu par le planificateur ; ajout des budgets ; scripts SQL idempotents (`IF NOT EXISTS`) |
| `sentiment-scraper/api/sentiment_api.py` (`/scrape/start`, `/scrape/status`, `/scrape/cancel`, thread + `Lock`, `/predict/batch`) | IA et pilotage de la collecte (annulation factice) | `/collect/*` sans mémoire + réel `abort` Apify ; `/predict/batch` inchangé |
| `sentiment-scraper/main.py` (`run(args)`) | Enchaînement complet de la collecte | Réduit à l'exécution des appels du collecteur (ou supprimé si appel direct API) |
| `sentiment-scraper/scraper/page_comments_scraper.py` (`_fetch_page_posts`, `_filter_econcours_posts`, `_is_valuable_comment`, `_fetch_all_comments`, `run_input`) | Découverte (dupliquée ×2), cache (`page="cache"`), filtres, appel Apify | Phase 1 : `run_input` + bugs B1/B2/L540 corrigés ; Phase 3 : sélection et cache supprimés (faits par Spring) |
| `sentiment-scraper/config.py` (`EXCLUDE_POST_KEYWORDS`, `KEYWORDS_POST_FILTER`, `KEYWORDS_STRONG`, `KEYWORDS_CONTEXT`) | Règles en dur (`KEYWORDS_CONTEXT` inutilisé) | Valeurs initiales de `regle_filtrage` (`POST`) ; ensuite lues en base |
| `sentiment-scraper/requirements.txt` (`apify-client==1.6.2`) | Client Apify sans `max_total_charge_usd` | Mettre à niveau `apify-client` pour supporter `max_total_charge_usd` |
| `sentiment-scraper/scraper/data_cleaner.py` & `twitter_scraper.py` | Nettoyage inutilisé & stub Twitter (2 tweets factices) | À archiver ou supprimer pour éviter la dette morte |
| `data/processed/latest_scrape.json`, `data/scraper_state.json`, `data/discovered_posts.json` | Fichiers d'état et de transfert (`root` dans Docker) | Supprimés en Phase 3 (export CSV facultatif) |

---

## Annexe B — Prompt à donner à l'assistant de code (Phase 1 uniquement)

```text
Contexte : plateforme d'analyse de sentiment (Angular 22, Spring Boot 3.3 / Java 21, PostgreSQL 15,
Flask + CamemBERT, Apify). Lis d'abord COLLECTE_V2_ETAT_DES_LIEUX_ET_REFONTE.md (notamment §1.4 et §3.4).

Tâche (Phase 1 uniquement) : dans sentiment-scraper/scraper/page_comments_scraper.py
(et sentiment-scraper/requirements.txt si mise à niveau d'apify-client) :
1. remplace le run_input de apify/facebook-comments-scraper par le schéma valide du §3.4
   (startUrls, resultsLimit, includeNestedComments=False, viewOption="RECENT_ACTIVITY")
   et supprime les paramètres inconnus : postUrls, maxComments, commentsPerPost, commentsSortType, since ;
2. corrige aussi _fetch_page_posts (apify/facebook-posts-scraper) : remplace since par
   onlyPostsNewerThan, passe resultsLimit par page (sans multiplier par len(pages)), et corrige
   la duplication ×2 (B1 : ne pas appliquer _filter_econcours_posts à tous les items pour chaque URL) ;
3. corrige l'écrasement du cache (B2 : préserver le vrai champ page et comments_count à la lecture
   de discovered_posts.json) et trie par date décroissante pour limiter la collecte aux 5 posts les plus récents ;
4. plafonne resultsLimit sur les commentaires à min(40 × len(post_urls), 200) et remplace le repli
   md5(text) (ligne 540) par la clé composite (post_url, author, date, text[:60]) ;
5. ajoute au lancement du run timeout_secs=600, max_items=200 et un plafond de coût (0,30 $) :
   attention, apify-client==1.6.2 ne supporte pas max_total_charge_usd -> mets à niveau apify-client
   dans requirements.txt (en prévenant qu'il faut rebuild nlp-api) ou passe maxTotalChargeUsd via REST ;
6. affiche dans les logs le run_input réellement envoyé, le nombre d'items reçus et le coût du run
   (champ d'usage retourné par client.run(run_id).get()).
Ne modifie ni l'interface Angular, ni le backend Java, ni la base PostgreSQL.
Montre-moi le diff et la commande pour tester. Quand je valide, on passe à la Phase 2.
```
