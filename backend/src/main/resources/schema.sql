-- ================================================================
-- Script d'initialisation de la base de données
-- Plateforme d'Analyse de Sentiment des E-Services BF
-- ================================================================

-- 1. Table des E-Services
CREATE TABLE IF NOT EXISTS eservice (
    id SERIAL PRIMARY KEY,
    nom_service VARCHAR(100) NOT NULL UNIQUE,
    description TEXT,
    date_ajout TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. Table des Publications
CREATE TABLE IF NOT EXISTS publication (
    id SERIAL PRIMARY KEY,
    external_id VARCHAR(150) UNIQUE,
    contenu_brut TEXT NOT NULL,
    plateforme VARCHAR(50) NOT NULL,
    auteur VARCHAR(150),
    likes INT DEFAULT 0,
    is_reply BOOLEAN DEFAULT FALSE,
    replies_count INT DEFAULT 0,
    date_publication TIMESTAMP NOT NULL,
    date_collecte TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    url_origine TEXT,
    eservice_id INT NOT NULL,
    CONSTRAINT fk_eservice FOREIGN KEY (eservice_id) REFERENCES eservice(id) ON DELETE CASCADE
);

-- Migration automatique si la table existe déjà :
ALTER TABLE publication ADD COLUMN IF NOT EXISTS external_id VARCHAR(150);
ALTER TABLE publication ADD COLUMN IF NOT EXISTS auteur VARCHAR(150);
ALTER TABLE publication ADD COLUMN IF NOT EXISTS likes INT DEFAULT 0;
ALTER TABLE publication ADD COLUMN IF NOT EXISTS is_reply BOOLEAN DEFAULT FALSE;
ALTER TABLE publication ADD COLUMN IF NOT EXISTS replies_count INT DEFAULT 0;
CREATE UNIQUE INDEX IF NOT EXISTS idx_publication_external_id ON publication (external_id);

-- Nettoyage & normalisation des noms de plateformes (remplace les URLs brutes et fragments corrompus)
UPDATE publication SET plateforme = 'Facebook (Fonction Publique)' WHERE plateforme LIKE '%FonctionPublique%' OR plateforme LIKE '%27 ans%';
UPDATE publication SET plateforme = 'Facebook (AGRE)' WHERE plateforme LIKE '%AgreBurkinaFaso%' OR plateforme LIKE '%Agre%';
UPDATE publication SET plateforme = 'Facebook (Groupes)' WHERE plateforme LIKE '%groups%' OR plateforme LIKE '%groupe%';
UPDATE publication SET plateforme = 'Twitter / X' WHERE plateforme LIKE '%twitter%' OR plateforme LIKE '%x.com%';
UPDATE publication SET plateforme = 'Facebook' WHERE plateforme NOT IN ('Facebook', 'Facebook (Fonction Publique)', 'Facebook (AGRE)', 'Facebook (Groupes)', 'Twitter / X');

-- 3. Table de l'Analyse des Sentiments
CREATE TABLE IF NOT EXISTS analyse_sentiment (
    id SERIAL PRIMARY KEY,
    polarite VARCHAR(20) NOT NULL,
    score_confiance REAL NOT NULL,
    sujet VARCHAR(50) DEFAULT 'GENERAL',
    date_analyse TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    publication_id INT NOT NULL UNIQUE,
    CONSTRAINT fk_publication FOREIGN KEY (publication_id) REFERENCES publication(id) ON DELETE CASCADE
);

ALTER TABLE analyse_sentiment ADD COLUMN IF NOT EXISTS sujet VARCHAR(50) DEFAULT 'GENERAL';

-- 4. Table des Utilisateurs
CREATE TABLE IF NOT EXISTS utilisateur (
    id SERIAL PRIMARY KEY,
    nom VARCHAR(100) NOT NULL,
    prenom VARCHAR(100) NOT NULL,
    email VARCHAR(150) NOT NULL UNIQUE,
    mot_de_passe VARCHAR(255) NOT NULL,
    role VARCHAR(20) NOT NULL DEFAULT 'DECIDEUR',
    actif BOOLEAN DEFAULT TRUE,
    date_creation TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 5. Table des Configurations (pilote le scraping depuis le Dashboard)
CREATE TABLE IF NOT EXISTS configuration (
    id SERIAL PRIMARY KEY,
    mots_cles TEXT NOT NULL,
    expression_cron VARCHAR(50) NOT NULL DEFAULT '0 2 * * *',
    actif BOOLEAN DEFAULT TRUE,
    derniere_execution TIMESTAMP,
    urls_cibles TEXT,
    eservice_id INT UNIQUE NOT NULL,
    CONSTRAINT fk_eservice_config FOREIGN KEY (eservice_id) REFERENCES eservice(id) ON DELETE CASCADE
);

-- Extensions Phase 2 & Phase 4 sur configuration (budgets, plafonds & compteur d'échecs)
ALTER TABLE configuration
    ADD COLUMN IF NOT EXISTS budget_mensuel_usd NUMERIC(6, 2) NOT NULL DEFAULT 4.00,
    ADD COLUMN IF NOT EXISTS budget_par_collecte_usd NUMERIC(6, 2) NOT NULL DEFAULT 0.30,
    ADD COLUMN IF NOT EXISTS max_posts_par_collecte INT NOT NULL DEFAULT 10,
    ADD COLUMN IF NOT EXISTS max_commentaires_collecte INT NOT NULL DEFAULT 150,
    ADD COLUMN IF NOT EXISTS delta_minimum INT NOT NULL DEFAULT 5,
    ADD COLUMN IF NOT EXISTS fenetre_posts_jours INT NOT NULL DEFAULT 14,
    ADD COLUMN IF NOT EXISTS echecs_consecutifs INT NOT NULL DEFAULT 0;

-- 6. Table des Sources de collecte (remplace FACEBOOK_PAGES / FACEBOOK_GROUPS en dur)
CREATE TABLE IF NOT EXISTS source_collecte (
    id BIGSERIAL PRIMARY KEY,
    eservice_id BIGINT REFERENCES eservice(id) ON DELETE CASCADE,
    type VARCHAR(10) NOT NULL CHECK (type IN ('PAGE', 'GROUPE')),
    nom VARCHAR(100) NOT NULL,
    url TEXT NOT NULL UNIQUE,
    fournisseur VARCHAR(10) NOT NULL DEFAULT 'APIFY' CHECK (fournisseur IN ('APIFY', 'GRAPH_API')),
    actif BOOLEAN NOT NULL DEFAULT TRUE
);

-- 7. Table des Règles de filtrage (remplace les listes et regex codées en dur)
CREATE TABLE IF NOT EXISTS regle_filtrage (
    id BIGSERIAL PRIMARY KEY,
    eservice_id BIGINT REFERENCES eservice(id) ON DELETE CASCADE,
    portee VARCHAR(12) NOT NULL CHECK (portee IN ('POST', 'COMMENTAIRE')),
    action VARCHAR(12) NOT NULL CHECK (action IN ('INCLURE', 'EXCLURE', 'SPAM', 'LONGUEUR_MIN')),
    motif TEXT NOT NULL,
    est_regex BOOLEAN NOT NULL DEFAULT FALSE,
    libelle VARCHAR(100) NOT NULL,
    actif BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT ux_regle_filtrage_unique UNIQUE (portee, action, motif)
);

-- 8. Table d'état des posts suivis (remplace discovered_posts.json)
CREATE TABLE IF NOT EXISTS post_collecte (
    id BIGSERIAL PRIMARY KEY,
    source_id BIGINT NOT NULL REFERENCES source_collecte(id) ON DELETE CASCADE,
    external_post_id VARCHAR(150),
    url TEXT NOT NULL UNIQUE,
    publie_le TIMESTAMP,
    qualifie BOOLEAN NOT NULL,
    motif_rejet VARCHAR(100),
    compteur_fb_dernier INT NOT NULL DEFAULT 0,
    derniere_verif_le TIMESTAMP,
    prochaine_verif_le TIMESTAMP,
    intervalle_jours INT NOT NULL DEFAULT 1,
    actif BOOLEAN NOT NULL DEFAULT TRUE
);

-- 9. Table des jobs de collecte (remplace scrapeStatus en mémoire et scraper_state.json)
CREATE TABLE IF NOT EXISTS collecte_job (
    id BIGSERIAL PRIMARY KEY,
    eservice_id BIGINT REFERENCES eservice(id) ON DELETE SET NULL,
    mode VARCHAR(12) NOT NULL CHECK (mode IN ('INCREMENTAL', 'HISTORIQUE', 'INIT')),
    declencheur VARCHAR(10) NOT NULL CHECK (declencheur IN ('CRON', 'MANUEL')),
    statut VARCHAR(12) NOT NULL CHECK (statut IN ('EN_COURS', 'TERMINEE', 'ECHEC', 'ANNULEE', 'INTERROMPUE')),
    etape VARCHAR(20),
    debut_le TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    fin_le TIMESTAMP,
    depuis_utilise TIMESTAMP,
    posts_vus INT NOT NULL DEFAULT 0,
    posts_interroges INT NOT NULL DEFAULT 0,
    commentaires_recus INT NOT NULL DEFAULT 0,
    rejetes INT NOT NULL DEFAULT 0,
    rejets_par_motif TEXT,
    doublons INT NOT NULL DEFAULT 0,
    importes INT NOT NULL DEFAULT 0,
    cout_usd NUMERIC(8, 4) NOT NULL DEFAULT 0,
    apify_run_ids TEXT,
    message TEXT
);

-- Verrou DB : un seul job EN_COURS à la fois
CREATE UNIQUE INDEX IF NOT EXISTS un_seul_job_en_cours ON collecte_job ((1)) WHERE statut = 'EN_COURS';

-- Rattachement des publications au post source & réparation historique (bug B2 : page = 'cache')
ALTER TABLE publication ADD COLUMN IF NOT EXISTS post_collecte_id BIGINT REFERENCES post_collecte(id) ON DELETE SET NULL;
UPDATE publication
SET plateforme = 'Facebook (AGRE)'
WHERE url_origine ILIKE '%AgreBurkina%' AND plateforme <> 'Facebook (AGRE)';

-- ================================================================
-- Données initiales
-- ================================================================

-- Insérer les 3 e-services cibles
INSERT INTO eservice (nom_service, description) VALUES
    ('e-Concours', 'Plateforme d''inscription en ligne aux concours directs de la Fonction Publique (econcours.gov.bf)')
ON CONFLICT (nom_service) DO NOTHING;

-- Insérer les configurations de scraping initiales
INSERT INTO configuration (mots_cles, expression_cron, actif, urls_cibles, eservice_id)
SELECT 'econcours,récépissé,inscription en ligne,paiement,plateforme,concours directs', '0 0 * * 5', TRUE, 'https://www.facebook.com/FonctionPublique.bf\nhttps://www.facebook.com/AgreBurkinaFaso\nhttps://web.facebook.com/groups/675818295435493/\nhttps://web.facebook.com/groups/824839489557504/\nhttps://web.facebook.com/groups/476549514290353/', id
FROM eservice WHERE nom_service = 'e-Concours'
ON CONFLICT (eservice_id) DO NOTHING;


-- Insérer l'utilisateur Admin par défaut (mot de passe: Admin@2026)
INSERT INTO utilisateur (nom, prenom, email, mot_de_passe, role) VALUES
    ('Admin', 'Système', 'admin@minfonpub.bf', '$2a$10$N9qo8uLOickgx2ZMRZoMyeIjZAgcfl7p92ldGxad68LJZdL17lHum', 'ADMIN')
ON CONFLICT (email) DO UPDATE SET role = 'ADMIN';

-- Insérer l'utilisateur Décideur par défaut (mot de passe: Decideur@2026)
-- Hash BCrypt de "Decideur@2026"
INSERT INTO utilisateur (nom, prenom, email, mot_de_passe, role) VALUES
    ('Décideur', 'Exemple', 'decideur@minfonpub.bf', '$2a$10$Xy9mGzPcRvVnL3fKsD8kUuWqZnX1jM4oPeH7rA2sT6vBcN0iE5lWy', 'DECIDEUR')
ON CONFLICT (email) DO NOTHING;

-- Sources initiales de collecte (pages officielles actives par défaut)
INSERT INTO source_collecte (eservice_id, type, nom, url, fournisseur, actif)
SELECT id, 'PAGE', 'Fonction Publique', 'https://www.facebook.com/FonctionPublique.bf', 'APIFY', TRUE
FROM eservice WHERE nom_service = 'e-Concours'
ON CONFLICT (url) DO NOTHING;

INSERT INTO source_collecte (eservice_id, type, nom, url, fournisseur, actif)
SELECT id, 'PAGE', 'AGRE', 'https://www.facebook.com/AgreBurkinaFaso', 'APIFY', TRUE
FROM eservice WHERE nom_service = 'e-Concours'
ON CONFLICT (url) DO NOTHING;

-- Règles de filtrage initiales (portée POST : mots-clés ; portée COMMENTAIRE : qualité uniquement)
INSERT INTO regle_filtrage (eservice_id, portee, action, motif, est_regex, libelle, actif)
SELECT e.id, r.portee, r.action, r.motif, r.est_regex, r.libelle, TRUE
FROM eservice e
CROSS JOIN (VALUES
    ('POST', 'INCLURE', 'econcours', FALSE, 'Mot-clé e-Concours'),
    ('POST', 'INCLURE', 'econcours.gov.bf', FALSE, 'Mot-clé e-Concours'),
    ('POST', 'INCLURE', 'www.econcours.gov.bf', FALSE, 'Mot-clé e-Concours'),
    ('POST', 'INCLURE', 'e-concours', FALSE, 'Mot-clé e-Concours'),
    ('POST', 'INCLURE', 'econcours.bf', FALSE, 'Mot-clé e-Concours'),
    ('POST', 'INCLURE', 'inscription en ligne', FALSE, 'Mot-clé inscription'),
    ('POST', 'INCLURE', 'inscriptions en ligne', FALSE, 'Mot-clé inscription'),
    ('POST', 'INCLURE', 'dépôt des dossiers en ligne', FALSE, 'Mot-clé dépôt en ligne'),
    ('POST', 'INCLURE', 'candidature en ligne', FALSE, 'Mot-clé candidature'),
    ('POST', 'INCLURE', 'candidatures en ligne', FALSE, 'Mot-clé candidature'),
    ('POST', 'INCLURE', 'plateforme econcours', FALSE, 'Mot-clé plateforme'),
    ('POST', 'INCLURE', 'plateforme e-concours', FALSE, 'Mot-clé plateforme'),
    ('POST', 'INCLURE', 'récépissé', FALSE, 'Mot-clé récépissé'),
    ('POST', 'INCLURE', 'récipissé', FALSE, 'Mot-clé récépissé'),
    ('POST', 'INCLURE', 'recipisse', FALSE, 'Mot-clé récépissé'),
    ('POST', 'INCLURE', '792', FALSE, 'Mot-clé frais 792 F'),
    ('POST', 'INCLURE', 'postuler en ligne', FALSE, 'Mot-clé postuler'),
    ('POST', 'INCLURE', '792 fcfa', FALSE, 'Mot-clé frais 792 F'),
    ('POST', 'INCLURE', '792f', FALSE, 'Mot-clé frais 792 F'),
    ('POST', 'INCLURE', '792 f', FALSE, 'Mot-clé frais 792 F'),
    ('POST', 'INCLURE', 'paiement de 792', FALSE, 'Mot-clé paiement 792'),
    ('POST', 'INCLURE', 'frais de 792', FALSE, 'Mot-clé paiement 792'),
    ('POST', 'INCLURE', 'quittance de 792', FALSE, 'Mot-clé quittance 792'),
    ('POST', 'INCLURE', 'code de validation orange', FALSE, 'Mot-clé validation Orange'),
    ('POST', 'INCLURE', 'compte econcours', FALSE, 'Mot-clé compte e-Concours'),
    ('POST', 'EXCLURE', 'épreuves physiques', FALSE, 'Hors sujet : épreuves physiques'),
    ('POST', 'EXCLURE', 'epreuves physiques', FALSE, 'Hors sujet : épreuves physiques'),
    ('POST', 'EXCLURE', 'épreuves orales', FALSE, 'Hors sujet : épreuves orales'),
    ('POST', 'EXCLURE', 'epreuves orales', FALSE, 'Hors sujet : épreuves orales'),
    ('POST', 'EXCLURE', 'décoration', FALSE, 'Hors sujet : décoration'),
    ('POST', 'EXCLURE', 'décorés', FALSE, 'Hors sujet : décoration'),
    ('POST', 'EXCLURE', 'conseil de cabinet', FALSE, 'Hors sujet : conseil de cabinet'),
    ('POST', 'EXCLURE', 'conseil des ministres', FALSE, 'Hors sujet : conseil des ministres'),
    ('POST', 'EXCLURE', 'arriérés de salaire', FALSE, 'Hors sujet : salaire'),
    ('POST', 'EXCLURE', 'visite de courtoisie', FALSE, 'Hors sujet : visite'),
    ('POST', 'EXCLURE', 'arbre de noël', FALSE, 'Hors sujet : événement'),
    ('POST', 'EXCLURE', 'match de gala', FALSE, 'Hors sujet : événement'),
    ('POST', 'EXCLURE', 'levée des couleurs', FALSE, 'Hors sujet : cérémonie'),
    ('POST', 'EXCLURE', 'montée des couleurs', FALSE, 'Hors sujet : cérémonie'),
    ('POST', 'EXCLURE', 'programme de répartition', FALSE, 'Hors sujet : répartition'),
    ('POST', 'EXCLURE', 'résultats de présélection', FALSE, 'Hors sujet : résultats'),
    ('POST', 'EXCLURE', 'résultats d''admissibilité', FALSE, 'Hors sujet : résultats'),
    ('COMMENTAIRE', 'LONGUEUR_MIN', '8', FALSE, 'Trop court'),
    ('COMMENTAIRE', 'EXCLURE', '^(amen|merci seigneur|que dieu vous benisse|dieu merci|gloire a dieu|inshallah|inchallah|amine|amen amen|alhamdoulilah|baraka allah)[.!\s]*$', TRUE, 'Prière isolée'),
    ('COMMENTAIRE', 'EXCLURE', '^(f[ée]licitations|bravo|congratulations)[.!\s]*(mon fr[èe]re|ma soeur|mon ami|les gars|[àa] tous|aux admis|adjudant|capitaine|docteur)?[.!\s]*$', TRUE, 'Félicitation générique'),
    ('COMMENTAIRE', 'SPAM', '\b(pr[êe]t d''argent|gagnez de l''argent|crypto|bitcoin|investissez|rejoignez le groupe|vente de|disponible [àa] ouaga|prix en pv|contactez[- ]moi au \d|contactez le \d{2})\b', TRUE, 'Spam commercial')
) AS r(portee, action, motif, est_regex, libelle)
WHERE e.nom_service = 'e-Concours'
ON CONFLICT (portee, action, motif) DO NOTHING;
