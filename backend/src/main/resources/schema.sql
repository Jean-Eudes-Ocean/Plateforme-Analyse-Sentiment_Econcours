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
    contenu_brut TEXT NOT NULL,
    plateforme VARCHAR(50) NOT NULL,
    date_publication TIMESTAMP NOT NULL,
    date_collecte TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    url_origine TEXT,
    eservice_id INT NOT NULL,
    CONSTRAINT fk_eservice FOREIGN KEY (eservice_id) REFERENCES eservice(id) ON DELETE CASCADE
);

-- 3. Table de l'Analyse des Sentiments
CREATE TABLE IF NOT EXISTS analyse_sentiment (
    id SERIAL PRIMARY KEY,
    polarite VARCHAR(20) NOT NULL,
    score_confiance REAL NOT NULL,
    date_analyse TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    publication_id INT NOT NULL UNIQUE,
    CONSTRAINT fk_publication FOREIGN KEY (publication_id) REFERENCES publication(id) ON DELETE CASCADE
);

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
    expression_cron VARCHAR(50) NOT NULL DEFAULT '0 0 * * *',
    actif BOOLEAN DEFAULT TRUE,
    derniere_execution TIMESTAMP,
    urls_cibles TEXT,
    eservice_id INT UNIQUE NOT NULL,
    CONSTRAINT fk_eservice_config FOREIGN KEY (eservice_id) REFERENCES eservice(id) ON DELETE CASCADE
);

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
