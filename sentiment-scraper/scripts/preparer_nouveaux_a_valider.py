#!/usr/bin/env python3
"""
preparer_nouveaux_a_valider.py
==============================
Extrait les 2 008 commentaires uniques du scrape d'aujourd'hui et prépare un fichier
CSV pré-rempli pour une validation humaine rapide (Active Annotation).

Colonnes générées :
  - id : identifiant
  - text : texte nettoyé du commentaire
  - sentiment_suggere : prédiction initiale du modèle actuel
  - sentiment_final : pré-rempli avec sentiment_suggere (l'utilisateur ne modifie que les erreurs)
  - likes : popularité du commentaire
  - sujet : thématique détectée (PAIEMENT, RECEPISSE, etc.)
"""

import json
import re
import pandas as pd
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_JSON = BASE_DIR / "data" / "sessions" / "2026-10-16_08-36-28" / "raw" / "page_comments.json"
OUTPUT_CSV = BASE_DIR / "data" / "processed" / "nouveaux_commentaires_a_valider.csv"

def clean(t):
    t = re.sub(r'@\[?\w+[\s\w]*\]?', '', str(t))
    t = re.sub(r'http\S+|www\S+', '', t)
    return re.sub(r'\s+', ' ', t).strip()

def main():
    if not RAW_JSON.exists():
        print(f"Fichier introuvable : {RAW_JSON}")
        return

    with open(RAW_JSON, encoding="utf-8") as f:
        data = json.load(f)

    unique_comments = {}
    for item in data:
        t = clean(item.get("text", ""))
        if len(t) >= 8:
            if t not in unique_comments:
                unique_comments[t] = item

    rows = []
    for idx, (text, item) in enumerate(unique_comments.items(), 1):
        likes = int(item.get("likes", 0) or 0)
        rows.append({
            "id": idx,
            "text": text,
            "sentiment_suggere": "NEUTRE", # sera complété
            "sentiment_final": "NEUTRE",
            "likes": likes,
            "date": item.get("date", "")[:10]
        })

    df = pd.DataFrame(rows)

    # Récupérer les prédictions existantes dans la base pour les suggérer
    DB_CSV = BASE_DIR / "data" / "processed" / "db_publications.csv"
    if DB_CSV.exists():
        try:
            df_db = pd.read_csv(DB_CSV).dropna(subset=['text', 'sentiment'])
            mapping = dict(zip(df_db['text'].apply(clean), df_db['sentiment']))
            df['sentiment_suggere'] = df['text'].map(mapping).fillna('NEUTRE')
            df['sentiment_final'] = df['sentiment_suggere']
        except Exception:
            pass

    # Trier par nombre de likes décroissant (les avis les plus vus et importants en premier)
    df = df.sort_values(by="likes", ascending=False)

    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUTPUT_CSV, sep=";", index=False, encoding="utf-8-sig") # utf-8-sig pour ouverture directe parfaite dans Excel
    print(f"✔ Fichier prêt pour validation humaine : {OUTPUT_CSV}")
    print(f"Total avis extraits : {len(df)}")
    print(f"Suggestions actuelles :\n{df['sentiment_suggere'].value_counts()}")

if __name__ == "__main__":
    main()
