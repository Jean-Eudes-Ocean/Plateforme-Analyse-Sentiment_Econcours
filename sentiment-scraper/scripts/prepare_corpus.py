import pandas as pd
import re
import os
import glob

def find_latest_session_data():
    """Trouve le fichier page_comments.csv le plus récent dans le dossier sessions."""
    # Chercher tous les dossiers de session
    sessions_dir = "data/sessions"
    if not os.path.exists(sessions_dir):
        print(f"Le dossier {sessions_dir} n'existe pas.")
        return None
    
    # Trouver tous les fichiers page_comments.csv
    search_pattern = os.path.join(sessions_dir, "*", "raw", "page_comments.csv")
    files = glob.glob(search_pattern)
    
    if not files:
        print("Aucun fichier page_comments.csv trouvé dans data/sessions/")
        return None
        
    # Prendre le plus récent basé sur la date de modification du fichier
    latest_file = max(files, key=os.path.getmtime)
    print(f"Fichier le plus récent trouvé : {latest_file}")
    return latest_file

def clean_corpus(input_file, output_file):
    print(f"\n--- DÉBUT DU NETTOYAGE ---")
    
    # 1. Chargement des données
    # On utilise on_bad_lines='skip' et engine='python' pour ignorer les quelques lignes
    # qui pourraient avoir des erreurs de formatage (ex: sauts de ligne complexes dans les commentaires)
    try:
        df = pd.read_csv(input_file, on_bad_lines='skip', engine='python', encoding='utf-8')
    except Exception as e:
        print(f"Erreur de lecture, essai avec un autre encodage: {e}")
        df = pd.read_csv(input_file, on_bad_lines='skip', engine='python', encoding='latin1')
        
    initial_count = len(df)
    print(f"Lignes initiales : {initial_count}")
    
    # S'assurer que la colonne text est en string
    df['text'] = df['text'].astype(str)
    
    # 2. Suppression des doublons exacts sur le texte
    df = df.drop_duplicates(subset=['text'], keep='first')
    after_dedup = len(df)
    print(f"Après suppression des doublons : {after_dedup} (-{initial_count - after_dedup})")
    
    # 3. Suppression des commentaires trop courts (< 8 caractères)
    # On enlève les espaces au début et à la fin pour compter la vraie longueur
    df['text'] = df['text'].str.strip()
    df = df[df['text'].str.len() >= 8]
    after_length = len(df)
    print(f"Après suppression des commentaires courts (< 8 car.) : {after_length} (-{after_dedup - after_length})")
    
    # 4. Suppression du spam et des hors-sujets évidents
    BLACKLIST = [
        r"chat\.whatsapp\.com",
        r"rejoins-nous",
        r"whatsapp vip",
        r"groupe de copie",
        r"zénith formation",
        r"groupe whatsapp",
        r"préparation aux concours",
        r"laissez-nous un message directement",
    ]
    
    def is_spam(text):
        text_lower = text.lower()
        for pattern in BLACKLIST:
            if re.search(pattern, text_lower):
                return True
        return False
        
    df['is_spam'] = df['text'].apply(is_spam)
    df = df[~df['is_spam']]
    df = df.drop(columns=['is_spam']) # Nettoyer la colonne temporaire
    
    # 4b. Suppression des emojis/stickers et caractères spéciaux bizarres
    # On garde les lettres (y compris accentuées), chiffres, espaces et ponctuation basique
    df['text'] = df['text'].str.replace(r'[^\w\s.,!?\'"()\-:;]', '', regex=True)
    # Nettoyer les espaces multiples qui pourraient rester
    df['text'] = df['text'].str.replace(r'\s+', ' ', regex=True).str.strip()
    
    # Re-filtrer les commentaires devenus trop courts après suppression des emojis
    df = df[df['text'].str.len() >= 8]
    
    final_count = len(df)
    print(f"Après suppression du spam : {final_count} (-{after_length - final_count})")
    print(f"\n--- BILAN ---")
    print(f"Total conservé : {final_count} sur {initial_count} ({final_count/initial_count*100:.1f}%)")
    
    # 5. Préparation pour l'annotation
    # On ajoute une colonne 'sentiment' vide pour que tu puisses la remplir
    df['sentiment'] = ""
    
    # On réorganise les colonnes pour mettre le texte et le sentiment en premier
    # pour faciliter l'annotation manuelle
    cols = df.columns.tolist()
    # Retirer text et sentiment de la liste
    cols.remove('text')
    cols.remove('sentiment')
    # Les remettre au début
    new_cols = ['text', 'sentiment'] + cols
    df = df[new_cols]
    
    # 6. Sauvegarde
    os.makedirs(os.path.dirname(output_file), exist_ok=True)
    df.to_csv(output_file, index=False, encoding='utf-8')
    print(f"\n[OK] Fichier nettoyé sauvegardé : {output_file}")
    print(f"→ Tu peux maintenant ouvrir ce fichier dans Excel pour annoter la colonne 'sentiment'.")

if __name__ == "__main__":
    input_file = find_latest_session_data()
    if input_file:
        output_file = "data/processed/corpus_a_annoter.csv"
        clean_corpus(input_file, output_file)
