"""
model_training.py — Entraînement du modèle de sentiment pour econcours.gov.bf
=============================================================================

Données : corpus_note.csv (2793 commentaires annotés manuellement)
Distribution AVANT équilibrage :
  - NEUTRE  : 2185 (78%)
  - INFOS   :  308 (11%)
  - NEGATIF :  260  (9%)
  - POSITIF :   36  (1%)

Stratégie :
  1. Nettoyage des labels (coquilles de frappe)
  2. Sous-échantillonnage de NEUTRE (cap à 600) pour éviter le biais
  3. LinearSVC avec class_weight='balanced' pour compenser POSITIF
  4. Validation croisée 5-plis pour mesurer la robustesse réelle
"""

import os
import re
import pandas as pd
from sklearn.model_selection import train_test_split, cross_val_score, StratifiedKFold
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.svm import LinearSVC
from sklearn.pipeline import Pipeline
from sklearn.metrics import accuracy_score, classification_report
import joblib

# ─── Configuration ─────────────────────────────────────────────────────────────
CORPUS_PATH   = "data/processed/corpus_note_final.csv"      # Vos annotations manuelles
MODEL_OUTPUT  = "models/sentiment_pipeline.pkl"
NEUTRE_CAP    = 600    # Max de NEUTRE utilisés à l'entraînement (sous-échantillonnage)
RANDOM_SEED   = 42

# Correspondances pour corriger les coquilles dans les labels
LABEL_CORRECTIONS = {
    "POSITF":   "POSITIF",
    "POISITIF": "POSITIF",
    "POSTIIF":  "POSITIF",
    "NEGATF":   "NEGATIF",
    "NEGATIIF": "NEGATIF",
}
# Labels valides après nettoyage
VALID_LABELS = {"POSITIF", "NEGATIF", "NEUTRE", "INFOS"}

# ─── Nettoyage du texte ────────────────────────────────────────────────────────
def clean_text(text: str) -> str:
    text = str(text).lower().strip()
    text = re.sub(r"http\S+|www\S+|https\S+", "", text, flags=re.MULTILINE)
    text = re.sub(r"[^\w\s]", "", text)
    text = re.sub(r"\s+", " ", text)
    return text


# ─── Chargement et nettoyage du corpus ────────────────────────────────────────
def load_and_clean_corpus() -> pd.DataFrame:
    print(f"[OK] Chargement du corpus : {CORPUS_PATH}")

    # Essai UTF-8 puis fallback latin1 (Excel Windows)
    for enc in ("utf-8", "latin1", "cp1252"):
        try:
            df = pd.read_csv(CORPUS_PATH, sep=";", encoding=enc, on_bad_lines="skip")
            print(f"   Encodage detecte : {enc}")
            break
        except UnicodeDecodeError:
            continue
    else:
        raise RuntimeError(f"Impossible de lire {CORPUS_PATH} avec utf-8, latin1 ou cp1252.")

    # Garder uniquement les colonnes utiles
    df = df[["text", "sentiment"]].copy()
    df = df.dropna(subset=["text", "sentiment"])

    # Normaliser les labels : strip + uppercase
    df["sentiment"] = df["sentiment"].astype(str).str.strip().str.upper()

    # Corriger les coquilles
    df["sentiment"] = df["sentiment"].replace(LABEL_CORRECTIONS)

    # Supprimer les labels invalides (ex: "V", "nan")
    nb_avant = len(df)
    df = df[df["sentiment"].isin(VALID_LABELS)]
    nb_apres = len(df)
    if nb_avant != nb_apres:
        print(f"   /!\ {nb_avant - nb_apres} ligne(s) supprimee(s) (labels invalides).")

    # Supprimer les doublons sur le texte
    df = df.drop_duplicates(subset=["text"])

    print(f"\nDistribution AVANT equilibrage :")
    print(df["sentiment"].value_counts().to_string())
    print(f"   Total : {len(df)} exemples\n")

    return df


# ─── Équilibrage : sous-échantillonnage de NEUTRE ─────────────────────────────
def balance_dataset(df: pd.DataFrame) -> pd.DataFrame:
    neutre = df[df["sentiment"] == "NEUTRE"]
    autres = df[df["sentiment"] != "NEUTRE"]

    if len(neutre) > NEUTRE_CAP:
        neutre_sampled = neutre.sample(n=NEUTRE_CAP, random_state=RANDOM_SEED)
        print(f"[=] Sous-echantillonnage : NEUTRE reduit de {len(neutre)} -> {NEUTRE_CAP}")
    else:
        neutre_sampled = neutre

    df_balanced = pd.concat([autres, neutre_sampled], ignore_index=True)
    df_balanced = df_balanced.sample(frac=1, random_state=RANDOM_SEED).reset_index(drop=True)

    print(f"\nDistribution APRES equilibrage :")
    print(df_balanced["sentiment"].value_counts().to_string())
    print(f"   Total : {len(df_balanced)} exemples utilises pour l'entrainement\n")

    return df_balanced


# ─── Stop words français étendus ──────────────────────────────────────────────
FRENCH_STOP_WORDS = [
    "le", "la", "les", "l", "de", "des", "d", "un", "une", "et", "ou",
    "mais", "donc", "car", "ni", "or", "pour", "dans", "par", "sur",
    "avec", "sans", "sous", "en", "vers", "ce", "cet", "cette", "ces",
    "mon", "ton", "son", "ma", "ta", "sa", "mes", "tes", "ses",
    "qui", "que", "quoi", "dont", "où", "au", "aux", "du",
    "je", "tu", "il", "elle", "nous", "vous", "ils", "elles",
    "est", "sont", "a", "ont", "suis", "es", "ne", "pas", "plus",
    "c", "s", "n", "qu", "m", "t", "y", "on", "se",
    "fait", "faire", "comme", "tout", "tous", "très", "bien", "bon",
    "oui", "non", "merci", "bonjour", "salut", "ça", "ca",
    # Mots spécifiques au domaine qui n'apportent pas de valeur discriminante
    "econcours", "concours", "plateforme", "site", "service", "burkina", "faso",
]


# ─── Entraînement principal ───────────────────────────────────────────────────
def train_sentiment_model():
    print("=" * 60)
    print("ENTRAINEMENT DU MODELE DE SENTIMENT - econcours.gov.bf")
    print("=" * 60)

    # 1. Charger et nettoyer
    df = load_and_clean_corpus()
    df["text_clean"] = df["text"].apply(clean_text)

    # 2. Équilibrer
    df_balanced = balance_dataset(df)

    X = df_balanced["text_clean"]
    y = df_balanced["sentiment"]

    # 3. Split Train / Test stratifié (garde les proportions par classe)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=RANDOM_SEED, stratify=y
    )

    # 4. Pipeline TF-IDF + LinearSVC
    pipeline = Pipeline([
        ("tfidf", TfidfVectorizer(
            max_features=5000,
            ngram_range=(1, 2),         # unigrams + bigrams
            sublinear_tf=True,           # log-normalisation TF
            min_df=2,                    # ignorer les mots très rares (bruit)
            stop_words=FRENCH_STOP_WORDS,
        )),
        ("clf", LinearSVC(
            class_weight="balanced",     # compense le déséquilibre résiduel
            max_iter=5000,
            random_state=RANDOM_SEED,
            C=1.0,
        )),
    ])

    # 5. Validation croisée 5-plis (mesure la robustesse)
    print("[...] Validation croisee 5-plis en cours...")
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=RANDOM_SEED)
    scores = cross_val_score(pipeline, X, y, cv=cv, scoring="accuracy")
    print(f"\nValidation Croisee (5-Fold) :")
    print(f"   Scores : {[f'{s:.2f}' for s in scores]}")
    print(f"   Accuracy moyenne : {scores.mean():.3f} +/- {scores.std():.3f}\n")

    # 6. Entraînement final sur le jeu de train
    pipeline.fit(X_train, y_train)

    # 7. Évaluation sur le jeu de test (données jamais vues)
    y_pred = pipeline.predict(X_test)
    accuracy = accuracy_score(y_test, y_pred)
    print(f"[OK] Accuracy sur le jeu de test : {accuracy:.3f}\n")
    print("Rapport de Classification detaille :")
    print(classification_report(y_test, y_pred, zero_division=0))

    # 8. Sauvegarde du modèle
    os.makedirs("models", exist_ok=True)
    joblib.dump(pipeline, MODEL_OUTPUT)
    # Nettoyage des anciens fichiers si présents
    for old_file in ["models/sentiment_model.pkl", "models/vectorizer.pkl"]:
        if os.path.exists(old_file):
            os.remove(old_file)

    print(f"\n[OK] Modele sauvegarde : {MODEL_OUTPUT}")
    print("=" * 60)
    print("[OK] ENTRAINEMENT TERMINE AVEC SUCCES !")
    print("=" * 60)


if __name__ == "__main__":
    train_sentiment_model()
