import pandas as pd
import random
import os

# Phrases typiques des usagers burkinabè sur les plateformes du ministère
SENTENCES = {
        "J'ai pu m'inscrire sur la plateforme e-concours sans problème cette année, bravo !",
        "Très bonne initiative le dépôt en ligne pour e-concours, ça nous évite les rangs.",
        "Merci au ministère pour e-concours, la plateforme est très fluide.",
        "Excellente plateforme, j'ai postulé à 3 concours directs en ligne facilement."
    ],
    "NEGATIF": [
        "Le site e-concours est indisponible depuis ce matin, impossible de payer.",
        "Pourquoi e-concours n'accepte pas mon numéro de téléphone ? Franchement c'est fatiguant.",
        "Impossible de valider mon inscription sur e-concours, le serveur plante tout le temps.",
        "La plateforme e-concours est saturée, impossible de se connecter la nuit."
    ],
    "NEUTRE": [
        "Comment faire pour réinitialiser mon mot de passe sur e-concours ?",
        "J'ai créé mon compte e-concours, j'attends l'ouverture des inscriptions.",
        "Est-ce que le paiement Orange Money est déjà actif sur e-concours ?",
        "Partagez le lien de la plateforme e-concours s'il vous plaît."
    ]
}

def generate_dataset(num_samples=200):
    print("Génération du corpus d'entraînement académique...")
    data = []
    
    for _ in range(num_samples):
        # Choisir aléatoirement un sentiment
        sentiment = random.choice(["POSITIF", "NEGATIF", "NEUTRE"])
        
        # Choisir une phrase de base et introduire de petites variations pour le réalisme
        base_text = random.choice(SENTENCES[sentiment])
        
        # Variation du texte
        text = base_text
        if random.random() > 0.7: text = text.lower()
        if random.random() > 0.8: text = text.replace("e-concours", "econcours")
        if random.random() > 0.8: text = text + " 🙏" if sentiment == "POSITIF" else text + " 😡"
        
        # Plateforme concernée
        platform = "e-Concours"
        
        data.append({
            "text": text,
            "platform": platform,
            "sentiment": sentiment,
            "source": random.choice(["facebook", "twitter"])
        })
    
    df = pd.DataFrame(data)
    
    # Création du dossier si nécessaire
    os.makedirs("data/processed", exist_ok=True)
    
    # Sauvegarde
    output_path = "data/processed/training_dataset.csv"
    df.to_csv(output_path, index=False, encoding="utf-8")
    
    print(f"[OK] Génération terminée : {num_samples} avis simulés.")
    print(f"[Stats] Répartition :\n{df['sentiment'].value_counts()}")
    print(f"[Save] Fichier sauvegardé : {output_path}")

if __name__ == "__main__":
    generate_dataset(300)
