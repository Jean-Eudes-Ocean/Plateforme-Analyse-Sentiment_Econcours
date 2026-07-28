"""
compare_models.py — Comparaison des modèles NLP (Mémoire)
=========================================================
Ce script entraîne et compare trois algorithmes classiques :
1. TF-IDF + LinearSVC (Modèle actuel)
2. TF-IDF + Régression Logistique (Logistic Regression)
3. TF-IDF + Naive Bayes (MultinomialNB)
"""

import pandas as pd
from sklearn.model_selection import cross_val_score, StratifiedKFold
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.svm import LinearSVC
from sklearn.linear_model import LogisticRegression
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import Pipeline
import time

import sys
import os
# Ajouter le dossier parent au PATH pour importer depuis nlp.model_training
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from nlp.model_training import load_and_clean_corpus, clean_text, balance_dataset, FRENCH_STOP_WORDS, RANDOM_SEED

def compare_models():
    print("=" * 60)
    print("ETUDE COMPARATIVE DES MODELES (MEMOIRE)")
    print("=" * 60)

    # 1. Chargement et préparation des données (identique au modèle actuel)
    df = load_and_clean_corpus()
    df["text_clean"] = df["text"].apply(clean_text)
    df_balanced = balance_dataset(df)

    X = df_balanced["text_clean"]
    y = df_balanced["sentiment"]

    # 2. Définition du Vectoriseur commun
    vectorizer = TfidfVectorizer(
        max_features=5000,
        ngram_range=(1, 2),
        sublinear_tf=True,
        min_df=2,
        stop_words=FRENCH_STOP_WORDS,
    )

    # 3. Définition des Modèles à comparer
    models = {
        "1. TF-IDF + LinearSVC (Actuel)": LinearSVC(class_weight="balanced", max_iter=5000, random_state=RANDOM_SEED, C=1.0),
        "2. TF-IDF + Logistic Regression": LogisticRegression(class_weight="balanced", max_iter=5000, random_state=RANDOM_SEED),
        "3. TF-IDF + Naive Bayes (Multinomial)": MultinomialNB() # Naive Bayes n'a pas de paramètre class_weight natif aussi simple, on gère avec les priors ou tel quel
    }

    results = []
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=RANDOM_SEED)

    print("\n[...] Debut des evaluations croisees (5-Fold CV)...\n")

    # 4. Évaluation de chaque modèle
    for name, clf in models.items():
        print(f"Entraînement et évaluation de : {name}...")
        pipeline = Pipeline([
            ("tfidf", vectorizer),
            ("clf", clf)
        ])
        
        start_time = time.time()
        scores = cross_val_score(pipeline, X, y, cv=cv, scoring="accuracy")
        train_time = time.time() - start_time
        
        results.append({
            "Modèle": name,
            "Accuracy Moyenne": f"{scores.mean():.3f}",
            "Écart-Type (+/-)": f"{scores.std():.3f}",
            "Temps total (CV)": f"{train_time:.2f} s"
        })

    # 5. Affichage du tableau comparatif
    print("\n" + "=" * 80)
    print(f"{'MODÈLE':<40} | {'ACCURACY':<10} | {'ÉCART-TYPE':<12} | {'TEMPS'}")
    print("-" * 80)
    for res in results:
        print(f"{res['Modèle']:<40} | {res['Accuracy Moyenne']:<10} | {res['Écart-Type (+/-)']:<12} | {res['Temps total (CV)']}")
    print("=" * 80)

if __name__ == "__main__":
    compare_models()
