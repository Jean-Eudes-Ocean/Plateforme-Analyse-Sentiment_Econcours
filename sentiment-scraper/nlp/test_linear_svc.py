"""
test_linear_svc.py
==================
Entraînement et évaluation du modèle TF-IDF + LinearSVC
"""
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import time
from sklearn.model_selection import train_test_split, cross_val_score, StratifiedKFold
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.svm import LinearSVC
from sklearn.pipeline import Pipeline
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, ConfusionMatrixDisplay
import matplotlib.pyplot as plt
from nlp.model_training import load_and_clean_corpus, clean_text, balance_dataset, FRENCH_STOP_WORDS, RANDOM_SEED

def main():
    print("=" * 60)
    print("MODELE : TF-IDF + LinearSVC")
    print("=" * 60)

    df = load_and_clean_corpus()
    df["text_clean"] = df["text"].apply(clean_text)
    df_balanced = balance_dataset(df)

    X = df_balanced["text_clean"]
    y = df_balanced["sentiment"]
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=RANDOM_SEED, stratify=y)

    pipeline = Pipeline([
        ("tfidf", TfidfVectorizer(max_features=5000, ngram_range=(1, 2), sublinear_tf=True, min_df=2, stop_words=FRENCH_STOP_WORDS)),
        ("clf", LinearSVC(class_weight="balanced", max_iter=5000, random_state=RANDOM_SEED, C=1.0))
    ])

    print("\n[...] Validation croisee 5-plis en cours...")
    start_time = time.time()
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=RANDOM_SEED)
    scores = cross_val_score(pipeline, X, y, cv=cv, scoring="accuracy")
    print(f"   Accuracy moyenne (CV) : {scores.mean():.3f} +/- {scores.std():.3f}")
    print(f"   Temps d'evaluation : {time.time() - start_time:.2f} s")

    pipeline.fit(X_train, y_train)
    y_pred = pipeline.predict(X_test)
    print("\n" + "-" * 40)
    print("Rapport de Classification detaille (Test) :")
    print("-" * 40)
    print(classification_report(y_test, y_pred, zero_division=0))

    # Génération de la matrice de confusion
    print("\nGénération de la matrice de confusion...")
    cm = confusion_matrix(y_test, y_pred, labels=pipeline.classes_)
    disp = ConfusionMatrixDisplay(confusion_matrix=cm, display_labels=pipeline.classes_)
    
    fig, ax = plt.subplots(figsize=(8, 6))
    disp.plot(ax=ax, cmap='Blues', values_format='d')
    plt.title('Matrice de Confusion - Modèle LinearSVC', fontsize=14, pad=15)
    plt.xlabel('Prédictions du modèle', fontsize=12)
    plt.ylabel('Valeurs réelles (Annotées)', fontsize=12)
    
    output_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'confusion_matrix_linear_svc.png')
    plt.tight_layout()
    plt.savefig(output_path, dpi=300)
    print(f"✅ Matrice sauvegardée avec succès sous '{output_path}'")

if __name__ == "__main__":
    main()
