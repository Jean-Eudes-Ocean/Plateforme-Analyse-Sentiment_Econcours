# 🇧🇫 Plateforme d'Analyse de Sentiment — e-Services BF

> **Projet développé pour la Direction des Systèmes d'Information (DSI) du Ministère de la Fonction Publique, du Travail et de la Protection Sociale (MFPTPS) du Burkina Faso.**

Cette plateforme collecte automatiquement les commentaires et avis des usagers sur les réseaux sociaux (Facebook, X/Twitter) autour des services numériques de l'État (*e-Concours, ALIAS, SADINA*), analyse leur sentiment grâce à un modèle d'IA (NLP), et restitue les résultats sur des tableaux de bord interactifs à destination des décideurs.

---

## 📋 Table des Matières

- [Architecture Technique](#-architecture-technique)
- [Prérequis Logiciels](#-prérequis-logiciels)
- [Installation Complète (Méthode Manuelle)](#-installation-complète-méthode-manuelle)
  - [1. Cloner le projet](#1-cloner-le-projet)
  - [2. Base de données PostgreSQL](#2-base-de-données-postgresql)
  - [3. Module IA & Scraping (Python)](#3-module-ia--scraping-python)
  - [4. Backend Spring Boot (Java)](#4-backend-spring-boot-java)
  - [5. Frontend Angular](#5-frontend-angular)
- [Lancement avec Docker (Méthode Recommandée)](#-lancement-avec-docker-méthode-recommandée)
- [Variables d'environnement](#-variables-denvironnement)
- [Identifiants par Défaut](#-identifiants-par-défaut)
- [Structure du Projet](#-structure-du-projet)
- [Modèle IA — Informations Importantes](#-modèle-ia--informations-importantes)
- [Flux de Données](#-flux-de-données)
- [Commandes Utiles](#-commandes-utiles)
- [Dépannage](#-dépannage)

---

## 🏗️ Architecture Technique

L'application repose sur une architecture **monorepo multi-services** :

```
┌─────────────────────────────────────────────────────────────────┐
│                        NAVIGATEUR WEB                           │
│              http://localhost:4200  (dev)                       │
│              http://localhost:80    (docker)                     │
└───────────────────────────┬─────────────────────────────────────┘
                            │
             ┌──────────────▼──────────────┐
             │   FRONTEND Angular 22        │
             │   (TypeScript + SCSS)        │
             │   - Dashboard Décideur       │
             │   - Dashboard Admin          │
             │   - Authentification JWT     │
             └──────────────┬──────────────┘
                            │ HTTP REST
             ┌──────────────▼──────────────┐
             │  BACKEND Spring Boot 3      │
             │  (Java 21 / Maven)          │
             │  - API REST sécurisée       │
             │  - Authentification JWT     │
             │  - Logique métier           │
             └────────┬─────────┬──────────┘
                      │         │
          ┌───────────▼──┐  ┌───▼────────────────┐
          │  PostgreSQL  │  │  Module NLP/Scraper │
          │  (Base de    │  │  Python / Flask     │
          │   données)   │  │  - Analyse NLP      │
          │  Port 5432   │  │  - Scraping Apify   │
          └──────────────┘  │  Port 5000          │
                            └────────────────────┘
```

| Composant | Technologie | Port |
|-----------|-------------|------|
| Frontend | Angular 22, TypeScript, SCSS, Chart.js | 4200 (dev) / 80 (prod) |
| Backend | Java 21, Spring Boot 3.3, Maven, Spring Security, JWT | 8080 |
| IA / Scraping | Python 3.10+, Flask, LinearSVC, scikit-learn | 5000 |
| Base de données | PostgreSQL 15 | 5432 (local) / 5433 (docker) |

---

## 💻 Prérequis Logiciels

Installez tous ces outils **avant** de continuer.

### Outils Obligatoires

| Outil | Version minimale | Lien de téléchargement |
|-------|-----------------|------------------------|
| **Git** | 2.x | https://git-scm.com/downloads |
| **Node.js** | 18.x LTS ou 20.x LTS | https://nodejs.org/fr |
| **npm** | 9.x (inclus avec Node.js) | (inclus avec Node.js) |
| **Java JDK** | 21 | https://adoptium.net/ (Temurin 21) |
| **Apache Maven** | 3.9.x | https://maven.apache.org/download.cgi |
| **Python** | 3.10, 3.11, ou 3.12 | https://www.python.org/downloads/ |
| **PostgreSQL** | 14 ou 15 | https://www.postgresql.org/download/ |

### Outils Optionnels (pour Docker)

| Outil | Version minimale | Lien de téléchargement |
|-------|-----------------|------------------------|
| **Docker Desktop** | 4.x | https://www.docker.com/products/docker-desktop/ |
| **Docker Compose** | 2.x (inclus dans Docker Desktop) | (inclus) |

### Vérification des installations

Ouvrez un terminal et exécutez ces commandes pour vérifier :

```bash
git --version          # git version 2.x.x
node --version         # v18.x.x ou v20.x.x
npm --version          # 9.x.x ou 10.x.x
java --version         # openjdk 21.x.x
mvn --version          # Apache Maven 3.9.x
python --version       # Python 3.10.x / 3.11.x / 3.12.x
psql --version         # psql (PostgreSQL) 14.x ou 15.x
docker --version       # Docker version 24.x.x (optionnel)
```

---

## 🚀 Installation Complète (Méthode Manuelle)

### 1. Cloner le projet

```bash
# Cloner le dépôt
git clone https://github.com/Jean-Eudes-Ocean/Plateforme-Analyse-Sentiment.git

# Se placer dans le dossier
cd Plateforme-Analyse-Sentiment
```

### 2. Base de données PostgreSQL

#### Démarrer PostgreSQL

Assurez-vous que le service PostgreSQL est en cours d'exécution.

- **Windows** : Ouvrir `Services` → démarrer `postgresql-x64-15`
- **Linux** : `sudo systemctl start postgresql`
- **Mac** : `brew services start postgresql@15`

#### Créer la base de données

```bash
# Se connecter à PostgreSQL (remplacez par votre mot de passe si différent)
psql -U postgres

# Dans le shell psql, exécuter :
CREATE DATABASE sentiment_db;
\q
```

> **Note** : Le Backend Spring Boot crée automatiquement les tables au premier démarrage grâce à `spring.jpa.hibernate.ddl-auto=update`. Aucun script SQL manuel n'est nécessaire.

### 3. Module IA & Scraping (Python)

Ce module expose le modèle NLP via une API Flask que le Backend consulte pour analyser les sentiments.

```bash
# Se placer dans le dossier du module
cd sentiment-scraper

# Créer un environnement virtuel Python
python -m venv venv

# Activer l'environnement virtuel
venv\Scripts\activate        # Windows (PowerShell)
# source venv/bin/activate   # Linux / Mac

# Installer les dépendances
pip install -r requirements.txt

# Configurer les variables d'environnement
copy .env.example .env       # Windows
# cp .env.example .env       # Linux / Mac
# Puis éditez .env et renseignez votre APIFY_API_TOKEN

# Démarrer le serveur Flask
python api/sentiment_api.py
```

✅ Le serveur NLP démarre sur **http://localhost:5000**

> **Important** : Laissez ce terminal ouvert. Le Backend a besoin de cette API pour fonctionner.

### 4. Backend Spring Boot (Java)

Ouvrez un **nouveau terminal**.

```bash
# Se placer dans le dossier backend
cd backend

# (Optionnel) Vérifier que la config DB correspond à votre installation
# Éditez src/main/resources/application.properties si vos identifiants diffèrent

# Compiler et lancer le backend
mvn clean install -DskipTests
mvn spring-boot:run
```

✅ Le serveur Backend démarre sur **http://localhost:8080**

> **Configuration DB** : Si votre PostgreSQL n'utilise pas les identifiants par défaut (`postgres`/`postgres`), modifiez le fichier `backend/src/main/resources/application.properties` :
> ```properties
> spring.datasource.url=jdbc:postgresql://localhost:5432/sentiment_db
> spring.datasource.username=VOTRE_USERNAME
> spring.datasource.password=VOTRE_PASSWORD
> ```

### 5. Frontend Angular

Ouvrez un **nouveau terminal**.

```bash
# Se placer dans le dossier frontend
cd frontend

# Installer les dépendances Node.js
npm install

# Lancer le serveur de développement
npm start
```

✅ L'interface est accessible sur **http://localhost:4200**

---

## 🐳 Lancement avec Docker (Méthode Recommandée)

Cette méthode lance **tout le projet en une seule commande** sans avoir besoin d'installer Java, Node.js ou Python.

### Prérequis : Docker Desktop installé et démarré

### Étapes

```bash
# 1. Cloner le projet
git clone https://github.com/Jean-Eudes-Ocean/Plateforme-Analyse-Sentiment.git
cd Plateforme-Analyse-Sentiment

# 2. Créer le fichier .env à la racine
copy .env.example .env    # Windows
# cp .env.example .env    # Linux / Mac
# Renseignez votre APIFY_API_TOKEN dans .env

# 3. Construire et lancer tous les services
docker compose up --build

# 4. (En arrière-plan)
docker compose up --build -d
```

### URLs après lancement Docker

| Service | URL |
|---------|-----|
| Frontend | http://localhost:80 |
| Backend API | http://localhost:8080 |
| NLP API | http://localhost:5000 |
| Base de données | localhost:5433 |

### Commandes Docker utiles

```bash
# Voir les logs de tous les services
docker compose logs -f

# Voir les logs d'un service spécifique
docker compose logs -f backend
docker compose logs -f nlp-api
docker compose logs -f frontend

# Arrêter tous les services
docker compose down

# Arrêter et supprimer les données (réinitialisation complète)
docker compose down -v

# Redémarrer un seul service
docker compose restart backend
```

---

## 🔑 Variables d'environnement

Copiez `.env.example` en `.env` (à la racine ET dans `sentiment-scraper/`) et renseignez :

| Variable | Description | Où l'obtenir |
|----------|-------------|--------------|
| `APIFY_API_TOKEN` | Token API pour le scraping | https://console.apify.com/account/integrations |
| `POSTGRES_PASSWORD` | Mot de passe PostgreSQL | Défini lors de l'installation de PostgreSQL |
| `JWT_SECRET` | Clé secrète pour signer les tokens JWT | Générez une chaîne aléatoire de 64 caractères min. |

> ⚠️ **Ne jamais committer le fichier `.env` dans Git.** Il est déjà dans `.gitignore`.

---

## 🔐 Identifiants par Défaut

Au premier démarrage, le Backend crée automatiquement deux comptes :

| Rôle | Email | Mot de passe | Accès |
|------|-------|--------------|-------|
| **Administrateur** | `admin@minfonpub.bf` | `Admin@2026` | Gestion système, lancement des collectes, gestion utilisateurs |
| **Décideur** | `decideur@minfonpub.bf` | `Decideur@2026` | Consultation des tableaux de bord et rapports |

> ⚠️ **Changez ces mots de passe en production.**

---

## 📁 Structure du Projet

```
Plateforme-Analyse-Sentiment/
│
├── 📄 README.md                    # Ce fichier
├── 📄 .gitignore                   # Fichiers exclus de Git
├── 📄 .env.example                 # Template variables d'environnement
├── 📄 docker-compose.yml           # Orchestration Docker (lancement complet)
├── 📄 import_all.py                # Script d'import de données en masse
├── 📄 check_db.py                  # Script de vérification de la base de données
│
├── 📂 backend/                     # API REST Java Spring Boot
│   ├── 📄 Dockerfile
│   ├── 📄 pom.xml                  # Dépendances Maven
│   └── 📂 src/main/
│       ├── 📂 java/.../sentiment/
│       │   ├── 📂 config/          # Configuration Spring Security, JWT, CORS
│       │   ├── 📂 controller/      # Contrôleurs REST (Auth, Publications, Stats)
│       │   ├── 📂 dto/             # Data Transfer Objects
│       │   ├── 📂 entity/          # Entités JPA (Publication, User, etc.)
│       │   ├── 📂 repository/      # Interfaces Spring Data JPA
│       │   ├── 📂 security/        # Filtres JWT, UserDetailsService
│       │   └── 📂 service/         # Logique métier
│       └── 📂 resources/
│           └── 📄 application.properties  # ← Configurez votre DB ici
│
├── 📂 frontend/                    # Application web Angular 22
│   ├── 📄 Dockerfile
│   ├── 📄 package.json
│   ├── 📄 angular.json
│   └── 📂 src/app/
│       ├── 📂 components/
│       │   ├── 📂 admin-dashboard/ # Tableau de bord Administrateur
│       │   ├── 📂 decideur-dashboard/ # Tableau de bord Décideur
│       │   ├── 📂 login/           # Page de connexion
│       │   └── 📂 ...
│       ├── 📂 services/            # Services HTTP Angular
│       └── 📂 guards/              # Guards de routes (auth)
│
└── 📂 sentiment-scraper/           # Module Python IA + Scraping
    ├── 📄 Dockerfile
    ├── 📄 requirements.txt         # Dépendances Python
    ├── 📄 .env.example             # Template variables env (scraper)
    ├── 📄 config.py                # Configuration des sources à scraper
    ├── 📄 main.py                  # Point d'entrée principal du scraper
    │
    ├── 📂 api/
    │   └── 📄 sentiment_api.py     # ← Serveur Flask (API NLP)
    │
    ├── 📂 models/
    │   └── 📄 sentiment_pipeline.pkl  # Modèle ML entraîné (LinearSVC)
    │
    ├── 📂 nlp/                     # Scripts d'entraînement du modèle
    │   ├── 📄 model_training.py    # Entraînement LinearSVC
    │   ├── 📄 camembert_colab.py   # Entraînement CamemBERT (Colab)
    │   ├── 📄 compare_models.py    # Comparaison des modèles
    │   └── 📄 generate_dataset.py  # Génération du dataset d'entraînement
    │
    ├── 📂 scraper/                 # Scripts de collecte de données
    │   ├── 📄 facebook_scraper.py  # Scraping Facebook via Apify
    │   └── 📄 twitter_scraper.py   # Scraping X/Twitter via Apify
    │
    ├── 📂 scripts/                 # Scripts utilitaires
    └── 📂 data/                    # Données collectées (non versionné dans Git)
```

---

## 🤖 Modèle IA — Informations Importantes

### Modèle utilisé en production

Le modèle de production est un **LinearSVC** (Support Vector Classifier) entraîné avec un pipeline `TF-IDF + LinearSVC` via scikit-learn. Il est sauvegardé dans :

```
sentiment-scraper/models/sentiment_pipeline.pkl
```

Ce fichier est **inclus dans le dépôt Git** et doit être présent pour que l'API Flask fonctionne.

### Ré-entraîner le modèle (si nécessaire)

```bash
cd sentiment-scraper
python nlp/model_training.py
```

### Modèle CamemBERT (expérimental, nécessite GPU)

Un script d'entraînement CamemBERT pour Google Colab est disponible dans `sentiment-scraper/nlp/camembert_colab.py`. Pour l'utiliser :

1. Uploader le fichier sur [Google Colab](https://colab.research.google.com)
2. Activer l'accélérateur GPU dans Colab (Exécution → Modifier le type d'exécution)
3. Exécuter toutes les cellules

---

## 🔄 Flux de Données

```
1. COLLECTE (Apify)
   Facebook / X ──► sentiment-scraper/scraper/ ──► PostgreSQL

2. ANALYSE NLP
   Texte brut ──► Flask API (localhost:5000) ──► LinearSVC ──► Sentiment (Positif/Négatif/Neutre)

3. AFFICHAGE
   PostgreSQL ──► Spring Boot API ──► Angular Dashboard
```

---

## ⚙️ Commandes Utiles

### Backend (Maven / Spring Boot)

```bash
cd backend

# Compiler sans tests
mvn clean install -DskipTests

# Lancer le serveur
mvn spring-boot:run

# Lancer les tests
mvn test

# Générer le JAR déployable
mvn clean package -DskipTests
# → Génère : target/sentiment-backend-0.0.1-SNAPSHOT.jar
```

### Frontend (Angular / npm)

```bash
cd frontend

# Installer les dépendances
npm install

# Lancer en mode développement (avec rechargement auto)
npm start
# ou
npx ng serve

# Compiler pour la production
npm run build
# → Génère les fichiers dans : dist/frontend/

# Lancer les tests unitaires
npm test
```

### Python / Scraper

```bash
cd sentiment-scraper

# Activer l'environnement virtuel
venv\Scripts\activate        # Windows
source venv/bin/activate     # Linux / Mac

# Lancer l'API NLP (Flask)
python api/sentiment_api.py

# Lancer un scraping manuel
python main.py

# Vérifier la base de données
python ../check_db.py

# Désactiver l'environnement virtuel
deactivate
```

### Base de données (PostgreSQL)

```bash
# Se connecter à la base
psql -U postgres -d sentiment_db

# Lister les tables
\dt

# Voir le contenu d'une table
SELECT * FROM publications LIMIT 10;

# Quitter psql
\q
```

---

## 🔧 Dépannage

### Problème : `git` n'est pas reconnu

**Solution** : Installer Git depuis https://git-scm.com/downloads puis redémarrer le terminal.

### Problème : Le backend ne démarre pas (erreur DB)

**Vérifier** :
1. PostgreSQL est bien démarré
2. La base `sentiment_db` existe
3. Les identifiants dans `backend/src/main/resources/application.properties` sont corrects

```bash
# Tester la connexion
psql -U postgres -d sentiment_db -c "SELECT 1;"
```

### Problème : L'API NLP retourne une erreur 500

**Vérifier** :
1. Le fichier `sentiment-scraper/models/sentiment_pipeline.pkl` est présent
2. L'environnement virtuel Python est activé
3. Toutes les dépendances sont installées : `pip install -r requirements.txt`

### Problème : `npm install` échoue (EACCES / permission)

```bash
# Windows : Lancer PowerShell en tant qu'Administrateur
# Linux/Mac :
sudo npm install --unsafe-perm
```

### Problème : Port déjà utilisé

```bash
# Trouver le processus utilisant un port (ex: 8080)
# Windows :
netstat -ano | findstr :8080
taskkill /PID <PID> /F

# Linux/Mac :
lsof -ti:8080 | xargs kill -9
```

### Problème : `mvn` n'est pas reconnu

**Solution** :
1. Télécharger Maven depuis https://maven.apache.org/download.cgi
2. Extraire dans `C:\Program Files\Apache\maven`
3. Ajouter `C:\Program Files\Apache\maven\bin` au PATH système
4. Redémarrer le terminal

---

## 👥 Contribuer

1. Fork le projet
2. Créer une branche feature : `git checkout -b feature/ma-fonctionnalite`
3. Committer les changements : `git commit -m "feat: ajout de ma fonctionnalité"`
4. Pousser la branche : `git push origin feature/ma-fonctionnalite`
5. Ouvrir une Pull Request

---

## 📜 Licence

Projet développé pour le Ministère de la Fonction Publique, du Travail et de la Protection Sociale (MFPTPS) — Burkina Faso.

---

*Développé avec ❤️ pour la modernisation des services publics numériques du Burkina Faso 🇧🇫*
