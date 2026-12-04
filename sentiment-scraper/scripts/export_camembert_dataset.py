#!/usr/bin/env python3
"""
export_camembert_dataset.py
===========================
Consolide le corpus complet d'entraînement pour CamemBERT :
  1. Lit les publications extraites de PostgreSQL (db_publications.csv).
  2. Fusionne les 322 commentaires positifs spécialisés (commentaires_positifs_a_copier.csv).
  3. Nettoie les textes, supprime les doublons et filtre les labels valides.
  4. Sauvegarde dans :
       - data/processed/Corpus_note_final.csv (format point-virgule compatible model_training.py)
       - data/processed/Corpus_econcours_colab.csv (format virgule standard pour Google Colab)
"""

import os
import re
import pandas as pd
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PROCESSED_DIR = BASE_DIR / "data" / "processed"
PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

DB_CSV = PROCESSED_DIR / "db_publications.csv"
OUTPUT_FILE = PROCESSED_DIR / "Corpus_note_final.csv"
OUTPUT_COLAB = PROCESSED_DIR / "Corpus_econcours_colab.csv"
POSITIFS_FILE = BASE_DIR / "commentaires_positifs_a_copier.csv"

LABEL_CORRECTIONS = {
    "POSITF": "POSITIF",
    "POISITIF": "POSITIF",
    "POSTIIF": "POSITIF",
    "NEGATF": "NEGATIF",
    "NEGATIIF": "NEGATIF",
    "INFO": "INFOS",
    "INFORMATION": "INFOS",
}
VALID_LABELS = {"POSITIF", "NEGATIF", "NEUTRE", "INFOS"}

def clean_text(text: str) -> str:
    text = str(text)
    text = re.sub(r'http\S+|www\S+|https\S+', '', text)
    text = re.sub(r'@\[?\w+[\s\w]*\]?', '', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text

def main():
    print("=" * 65)
    print("  GÉNÉRATION DU DATASET CONSOLIDÉ POUR LE FINE-TUNING CAMEMBERT")
    print("=" * 65)

    combined = []

    # 1. Chargement DB
    if DB_CSV.exists():
        print(f"\n[1/3] Chargement des publications PostgreSQL ({DB_CSV.name})...")
        try:
            df_db = pd.read_csv(DB_CSV, on_bad_lines='skip')
            df_db = df_db.dropna(subset=['text', 'sentiment'])
            print(f"      → {len(df_db)} avis chargés.")
            combined.append(df_db[["text", "sentiment"]])
        except Exception as e:
            print(f"      [WARN] Erreur chargement {DB_CSV}: {e}")

    # 2. Chargement Positifs
    if POSITIFS_FILE.exists():
        print(f"\n[2/3] Chargement des commentaires positifs ({POSITIFS_FILE.name})...")
        try:
            df_pos = pd.read_csv(POSITIFS_FILE, sep=';', encoding='utf-8')
            if 'sentiment' not in df_pos.columns:
                df_pos = pd.read_csv(POSITIFS_FILE, sep=',', encoding='utf-8')
            df_pos = df_pos.dropna(subset=['text', 'sentiment'])
            print(f"      → {len(df_pos)} avis positifs chargés.")
            combined.append(df_pos[["text", "sentiment"]])
        except Exception as e:
            print(f"      [WARN] Erreur chargement {POSITIFS_FILE}: {e}")

    if not combined:
        print("❌ Aucune donnée trouvée !")
        return

    # 3. Consolidation et Nettoyage
    print("\n[3/3] Nettoyage, normalisation des labels et déduplication...")
    df = pd.concat(combined, ignore_index=True)
    initial_len = len(df)

    # Nettoyage texte
    df["text"] = df["text"].apply(clean_text)
    df = df[df["text"].str.len() >= 6]

    # Normalisation labels
    df["sentiment"] = df["sentiment"].astype(str).str.strip().str.upper()
    df["sentiment"] = df["sentiment"].replace(LABEL_CORRECTIONS)
    df = df[df["sentiment"].isin(VALID_LABELS)]

    # Suppression doublons exacts sur le texte
    df = df.drop_duplicates(subset=["text"]).reset_index(drop=True)
    final_len = len(df)

    print(f"      → Total brut : {initial_len} | Total final nettoyé : {final_len}")
    print("\nDistribution des classes :")
    counts = df["sentiment"].value_counts()
    for label, c in counts.items():
        pct = (c / final_len) * 100
        print(f"      • {label:<10} : {c:>5} exemples ({pct:.1f}%)")

    # 4. Sauvegarde
    df.to_csv(OUTPUT_FILE, sep=";", index=False, encoding="utf-8")
    print(f"\n✔ Fichier généré pour pipeline local : {OUTPUT_FILE}")

    df.to_csv(OUTPUT_COLAB, sep=",", index=False, encoding="utf-8")
    print(f"✔ Fichier généré pour Google Colab : {OUTPUT_COLAB}")

    print("\n" + "=" * 65)
    print("  CORPUS PRÊT POUR LE FINE-TUNING CAMEMBERT !")
    print("=" * 65)

if __name__ == "__main__":
    main()
