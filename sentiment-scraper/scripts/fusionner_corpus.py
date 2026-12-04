#!/usr/bin/env python3
"""
fusionner_corpus.py
===================
Fusionne l'ancien corpus annoté manuellement par l'étudiant avec les nouvelles
données récemment collectées et validées.

Entrées :
  1. Ancien corpus (ex: Corpus_note_final_original.csv ou Corpus_note_final.csv)
  2. Nouveaux commentaires validés (nouveaux_commentaires_a_valider.csv)

Sortie :
  - data/processed/Corpus_entrainement_consolide.csv (pour CamemBERT & LinearSVC)
"""

import sys
import re
import pandas as pd
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PROCESSED_DIR = BASE_DIR / "data" / "processed"

LABEL_CORRECTIONS = {
    "POSITF": "POSITIF", "POISITIF": "POSITIF", "POSTIIF": "POSITIF",
    "NEGATF": "NEGATIF", "NEGATIIF": "NEGATIF", "INFO": "INFOS", "INFORMATION": "INFOS"
}
VALID_LABELS = {"POSITIF", "NEGATIF", "NEUTRE", "INFOS"}

def clean(t):
    t = re.sub(r'@\[?\w+[\s\w]*\]?', '', str(t))
    t = re.sub(r'http\S+|www\S+', '', t)
    return re.sub(r'\s+', ' ', t).strip()

def load_csv(path):
    for sep in [';', ',']:
        for enc in ['utf-8', 'utf-8-sig', 'latin1']:
            try:
                df = pd.read_csv(path, sep=sep, encoding=enc, on_bad_lines='skip')
                if 'text' in df.columns:
                    return df
            except Exception:
                pass
    return pd.DataFrame()

def fusionner(ancien_path, nouveaux_path, sortie_path):
    print("=" * 60)
    print("  FUSION DE L'ANCIEN CORPUS & DES NOUVEAUX COMMENTAIRES")
    print("=" * 60)

    df_ancien = load_csv(ancien_path)
    if df_ancien.empty:
        print(f"❌ Impossible de charger l'ancien corpus : {ancien_path}")
        return

    # Normaliser colonnes ancien
    sent_col_ancien = 'sentiment' if 'sentiment' in df_ancien.columns else 'sentiment_final'
    df_ancien = df_ancien[['text', sent_col_ancien]].rename(columns={sent_col_ancien: 'sentiment'})
    df_ancien['source_type'] = 'ancien_corpus_humain'
    print(f"[OK] Ancien corpus chargé : {len(df_ancien)} exemples")

    df_nouveaux = load_csv(nouveaux_path)
    if not df_nouveaux.empty:
        sent_col_nouv = 'sentiment_final' if 'sentiment_final' in df_nouveaux.columns else 'sentiment'
        df_nouveaux = df_nouveaux[['text', sent_col_nouv]].rename(columns={sent_col_nouv: 'sentiment'})
        df_nouveaux['source_type'] = 'nouveaux_commentaires'
        print(f"[OK] Nouveaux commentaires chargés : {len(df_nouveaux)} exemples")
    else:
        print(f"[WARN] Nouveaux commentaires vides ou introuvables.")
        df_nouveaux = pd.DataFrame()

    # Fusion
    df_total = pd.concat([df_ancien, df_nouveaux], ignore_index=True)
    df_total['text'] = df_total['text'].apply(clean)
    df_total = df_total[df_total['text'].str.len() >= 6]

    df_total['sentiment'] = df_total['sentiment'].astype(str).str.strip().str.upper().replace(LABEL_CORRECTIONS)
    df_total = df_total[df_total['sentiment'].isin(VALID_LABELS)]

    # Déduplication : en cas de doublon, on garde en priorité l'ancien corpus annoté manuellement
    df_total = df_total.drop_duplicates(subset=['text'], keep='first').reset_index(drop=True)

    print("\n--- Distribution finale du corpus fusionné ---")
    print(df_total['sentiment'].value_counts())
    print(f"Total net consolidé : {len(df_total)} avis d'entraînement")

    # Sauvegardes
    Path(sortie_path).parent.mkdir(parents=True, exist_ok=True)
    df_total[['text', 'sentiment']].to_csv(sortie_path, sep=';', index=False, encoding='utf-8')
    colab_path = Path(sortie_path).with_name("Corpus_econcours_colab.csv")
    df_total[['text', 'sentiment']].to_csv(colab_path, sep=',', index=False, encoding='utf-8')

    print(f"\n✔ Dataset final généré : {sortie_path}")
    print(f"✔ Dataset Colab généré  : {colab_path}")

if __name__ == "__main__":
    if len(sys.argv) >= 3:
        ancien = sys.argv[1]
        nouveaux = sys.argv[2]
        sortie = sys.argv[3] if len(sys.argv) >= 4 else "data/processed/Corpus_note_final.csv"
    else:
        ancien = "data/processed/Corpus_note_final_original.csv"
        nouveaux = "data/processed/nouveaux_commentaires_a_valider.csv"
        sortie = "data/processed/Corpus_note_final.csv"
    fusionner(ancien, nouveaux, sortie)
