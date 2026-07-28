"""
resultats_finaux.py — Script de génération des résultats pour la soutenance
============================================================================
Évalue les 3 algorithmes classiques avec les métriques standards :
- Accuracy (Précision globale)
- F1-Score Macro (Moyenne équilibrée entre toutes les classes)
- Rappel Macro (Rappel moyen sur toutes les classes)

Ces métriques sont COHÉRENTES avec celles du PowerPoint et du rapport Word.
"""

import sys
import os
import time
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sklearn.model_selection import train_test_split
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.svm import LinearSVC
from sklearn.linear_model import LogisticRegression
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import Pipeline
from sklearn.metrics import accuracy_score, f1_score, recall_score, classification_report

from nlp.model_training import load_and_clean_corpus, clean_text, balance_dataset, FRENCH_STOP_WORDS, RANDOM_SEED


def main():
    print("=" * 65)
    print("  RESULTATS FINAUX -- COMPARATIF DES MODELES (SOUTENANCE)")
    print("=" * 65)

    # 1. Chargement et préparation des données
    print("\n[...] Chargement et nettoyage des donnees...")
    df = load_and_clean_corpus()
    df["text_clean"] = df["text"].apply(clean_text)
    df_balanced = balance_dataset(df)

    print(f"     Corpus equilibre : {len(df_balanced)} exemples")
    print(f"     Distribution des classes :\n{df_balanced['sentiment'].value_counts().to_string()}")

    X = df_balanced["text_clean"]
    y = df_balanced["sentiment"]

    # Split 80% train / 20% test (meme seed pour garantir la reproductibilite)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=RANDOM_SEED, stratify=y
    )
    print(f"\n     Taille Train : {len(X_train)} | Taille Test : {len(X_test)}")

    # Definition des modeles
    models = {
        "Naive Bayes": Pipeline([
            ("tfidf", TfidfVectorizer(max_features=5000, ngram_range=(1, 2), sublinear_tf=True, min_df=2, stop_words=FRENCH_STOP_WORDS)),
            ("clf", MultinomialNB())
        ]),
        "Regression Logistique": Pipeline([
            ("tfidf", TfidfVectorizer(max_features=5000, ngram_range=(1, 2), sublinear_tf=True, min_df=2, stop_words=FRENCH_STOP_WORDS)),
            ("clf", LogisticRegression(class_weight="balanced", max_iter=5000, random_state=RANDOM_SEED))
        ]),
        "Linear SVC (SVM)": Pipeline([
            ("tfidf", TfidfVectorizer(max_features=5000, ngram_range=(1, 2), sublinear_tf=True, min_df=2, stop_words=FRENCH_STOP_WORDS)),
            ("clf", LinearSVC(class_weight="balanced", max_iter=5000, random_state=RANDOM_SEED, C=1.0))
        ]),
    }

    # 3. Entraînement et évaluation
    results = []
    print("\n" + "-" * 65)

    for name, pipeline in models.items():
        print(f"\n[...] Entraînement : {name}...")
        start = time.time()
        pipeline.fit(X_train, y_train)
        inference_time = (time.time() - start) / len(X_test) * 1000  # ms par prédiction

        y_pred = pipeline.predict(X_test)

        acc    = accuracy_score(y_test, y_pred)
        f1     = f1_score(y_test, y_pred, average="macro", zero_division=0)
        rappel = recall_score(y_test, y_pred, average="macro", zero_division=0)

        results.append({
            "Modèle": name,
            "Accuracy": acc,
            "F1-Score Macro": f1,
            "Rappel Macro": rappel,
            "Temps inférence (ms)": inference_time
        })

        print(f"   [OK] Accuracy       : {acc:.1%}")
        print(f"   [OK] F1-Score Macro : {f1:.2f}")
        print(f"   [OK] Rappel Macro   : {rappel:.1%}")
        print(f"   [OK] Tps inference  : {inference_time:.1f} ms/exemple")

    # 4. Tableau de synthèse final
    print("\n\n" + "=" * 65)
    print("  TABLEAU DE SYNTHESE FINAL (Pour le memoire et la soutenance)")
    print("=" * 65)
    print(f"\n{'Algorithme':<25} | {'Accuracy':^10} | {'F1 Macro':^10} | {'Rappel Macro':^12} | {'Temps (ms)':^10}")
    print("-" * 75)
    for r in results:
        print(f"{r['Modèle']:<25} | {r['Accuracy']:^10.1%} | {r['F1-Score Macro']:^10.2f} | {r['Rappel Macro']:^12.1%} | {r['Temps inférence (ms)']:^10.1f}")
    print("=" * 75)

    # 5. Rapport détaillé du meilleur modèle (LinearSVC)
    print("\n\n" + "=" * 65)
    print("  RAPPORT DETAILLE -- Linear SVC (Modele retenu)")
    print("=" * 65)
    best_pipeline = models["Linear SVC (SVM)"]
    y_pred_best = best_pipeline.predict(X_test)
    print(classification_report(y_test, y_pred_best, zero_division=0))


if __name__ == "__main__":
    main()
