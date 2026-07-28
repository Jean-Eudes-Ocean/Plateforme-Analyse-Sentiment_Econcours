import pandas as pd
import os
import sys

# Ajouter le dossier parent au path pour importer les modules nlp
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from nlp.generate_dataset import generate_dataset
from nlp.model_training import train_sentiment_model

def prepare_final_dataset():
    print("=== ÉTAPE 1 : Préparation du Dataset Final ===")
    
    annotated_file = "data/processed/corpus_note.csv"
    if not os.path.exists(annotated_file):
        print(f"❌ Fichier annoté introuvable : {annotated_file}")
        return False
        
    # 1. Charger les vraies données annotées
    try:
        # Essayer avec point-virgule d'abord (format d'export Excel fréquent)
        df_real = pd.read_csv(annotated_file, sep=';', encoding='utf-8')
        if 'sentiment' not in df_real.columns:
            df_real = pd.read_csv(annotated_file, sep=',', encoding='utf-8')
    except Exception as e:
        print(f"Erreur de lecture CSV: {e}")
        return False

    print(f"Lignes totales dans le fichier annoté : {len(df_real)}")
    
    # Nettoyer la colonne sentiment (espaces, majuscules)
    df_real['sentiment'] = df_real['sentiment'].astype(str).str.strip().str.upper()
    
    # Ne garder que les lignes valides (POSITIF, NEGATIF, NEUTRE)
    valid_sentiments = ['POSITIF', 'NEGATIF', 'NEUTRE']
    df_real = df_real[df_real['sentiment'].isin(valid_sentiments)]
    print(f"Nombre de vrais commentaires annotés valides : {len(df_real)}")
    
    # Afficher la répartition des vrais commentaires
    print(df_real['sentiment'].value_counts())
    
    # Formater pour le merge final (on a besoin de: text, sentiment, source)
    df_real = df_real[['text', 'sentiment']]
    df_real['source'] = 'facebook'
    
    # 2. Fusionner avec le corpus d'enrichissement (phrases spécifiques aux cas réels)
    enrichment_file = "data/processed/enrichissement_corpus.csv"
    df_enriched = df_real.copy()
    if os.path.exists(enrichment_file):
        try:
            df_enrich = pd.read_csv(enrichment_file, sep=';', encoding='utf-8')
            df_enrich['sentiment'] = df_enrich['sentiment'].astype(str).str.strip().str.upper()
            df_enrich = df_enrich[df_enrich['sentiment'].isin(['POSITIF', 'NEGATIF', 'NEUTRE'])]
            df_enrich['source'] = 'enrichissement'
            df_enriched = pd.concat([df_real, df_enrich[['text', 'sentiment', 'source']]], ignore_index=True)
            df_enriched = df_enriched.drop_duplicates(subset=['text'])
            print(f"\n[OK] Corpus d'enrichissement fusionne : {len(df_enrich)} phrases ajoutees")
            print("Repartition apres enrichissement :")
            print(df_enriched['sentiment'].value_counts())
        except Exception as e:
            print(f"[WARN] Impossible de charger le fichier d'enrichissement : {e}")
    
    print("\n=== ÉTAPE 2 : Préparation du dataset final ===")
    df_final = df_enriched.copy()
    
    # Mélanger le dataset (shuffle)
    df_final = df_final.sample(frac=1, random_state=42).reset_index(drop=True)
    
    print(f"Taille totale du dataset d'entraînement : {len(df_final)}")
    print("Répartition globale :")
    print(df_final['sentiment'].value_counts())
    
    output_path = "data/processed/training_dataset_final.csv"
    df_final.to_csv(output_path, index=False, encoding='utf-8')
    print(f"Dataset final sauvegardé dans : {output_path}")
    
    return True

if __name__ == "__main__":
    success = prepare_final_dataset()
    if success:
        print("\n=== ÉTAPE 4 : Entraînement du modèle ===")
        train_sentiment_model()
