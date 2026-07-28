"""
test_logistic_regression.py
===========================
Entraînement et évaluation du modèle TF-IDF + Logistic Regression
"""
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import time
from sklearn.model_selection import train_test_split, cross_val_score, StratifiedKFold
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.metrics import accuracy_score, classification_report
from nlp.model_training import load_and_clean_corpus, clean_text, balance_dataset, FRENCH_STOP_WORDS, RANDOM_SEED

def main():
    print("=" * 60)
    print("MODELE : TF-IDF + Logistic Regression")
    print("=" * 60)

    df = load_and_clean_corpus()
    df["text_clean"] = df["text"].apply(clean_text)
    df_balanced = balance_dataset(df)

    X = df_balanced["text_clean"]
    y = df_balanced["sentiment"]
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=RANDOM_SEED, stratify=y)

    pipeline = Pipeline([
        ("tfidf", TfidfVectorizer(max_features=5000, ngram_range=(1, 2), sublinear_tf=True, min_df=2, stop_words=FRENCH_STOP_WORDS)),
        ("clf", LogisticRegression(class_weight="balanced", max_iter=5000, random_state=RANDOM_SEED))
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

if __name__ == "__main__":
    main()
