from flask import Flask, request, jsonify
from flask_cors import CORS
import joblib
import os
import re

app = Flask(__name__)
# On autorise les requêtes provenant de notre futur tableau de bord (Frontend)
CORS(app)

# ─── Chargement du modèle au démarrage ─────────────────────────────────────────
MODEL_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "models", "sentiment_pipeline.pkl")
pipeline = None

try:
    print(f"Chargement du modèle depuis : {MODEL_PATH}")
    pipeline = joblib.load(MODEL_PATH)
    print("[OK] Modèle chargé avec succès.")
except Exception as e:
    print(f"[Erreur] Erreur lors du chargement du modèle : {e}")

# ─── Fonction de nettoyage (doit être identique à l'entraînement) ─────────────
def clean_text(text):
    text = str(text).lower()
    text = re.sub(r'http\S+|www\S+|https\S+', '', text, flags=re.MULTILINE)
    text = re.sub(r'[^\w\s]', '', text)
    return text

# ─── Endpoints de l'API ────────────────────────────────────────────────────────

@app.route('/health', methods=['GET'])
def health_check():
    """Vérifie si l'API et le modèle sont prêts."""
    if pipeline is None:
        return jsonify({"status": "error", "message": "Modèle non chargé"}), 500
    return jsonify({
        "status": "ok",
        "message": "API opérationnelle",
        "model_loaded": True
    }), 200


@app.route('/predict', methods=['POST'])
def predict_sentiment():
    """
    Analyse un commentaire et renvoie son sentiment.
    Format attendu (JSON) : {"text": "Le site est fluide merci"}
    """
    if pipeline is None:
        return jsonify({"error": "Modèle non chargé sur le serveur"}), 500

    data = request.get_json()
    
    if not data or 'text' not in data:
        return jsonify({"error": "Veuillez fournir un champ 'text' dans le JSON"}), 400
        
    text = data['text']
    
    if not text.strip():
        return jsonify({"error": "Le texte est vide"}), 400

    try:
        # Nettoyage
        cleaned_text = clean_text(text)
        
        # Prédiction (classe)
        prediction = pipeline.predict([cleaned_text])[0]
        
        # Probabilités (confiance du modèle)
        try:
            probabilities = pipeline.predict_proba([cleaned_text])[0]
            classes = pipeline.classes_
            confidences = {classes[i]: round(float(probabilities[i]), 3) for i in range(len(classes))}
            max_confidence = max(confidences.values())
        except AttributeError:
            # Si le modèle (ex: SVM/SGD) ne supporte pas predict_proba
            classes = pipeline.classes_
            if hasattr(pipeline, "decision_function"):
                dist = pipeline.decision_function([cleaned_text])[0]
                import numpy as np
                dist_val = float(np.max(dist)) if isinstance(dist, (list, tuple, np.ndarray)) else float(abs(dist))
                # On map la distance à une confiance approximative (sigmoid-like)
                max_confidence = min(0.5 + (dist_val * 0.15), 0.99)
                max_confidence = round(max_confidence, 3)
            else:
                max_confidence = 0.85
                
            confidences = {c: (max_confidence if c == prediction else round((1.0 - max_confidence) / max(1, len(classes)-1), 3)) for c in classes}

        return jsonify({
            "text": text,
            "sentiment": prediction,
            "confidence": max_confidence,
            "all_probabilities": confidences
        }), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/predict/batch', methods=['POST'])
def predict_batch():
    """
    Analyse plusieurs commentaires d'un coup (utile pour le scraper).
    Format attendu : {"texts": ["comm 1", "comm 2"]}
    """
    if pipeline is None:
        return jsonify({"error": "Modèle non chargé"}), 500

    data = request.get_json()
    
    if not data or 'texts' not in data or not isinstance(data['texts'], list):
        return jsonify({"error": "Veuillez fournir une liste 'texts'"}), 400

    try:
        cleaned_texts = [clean_text(t) for t in data['texts']]
        predictions = pipeline.predict(cleaned_texts)
        
        results = [
            {"text": original, "sentiment": pred}
            for original, pred in zip(data['texts'], predictions)
        ]
        
        return jsonify({"results": results}), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/wordcloud', methods=['POST'])
def generate_wordcloud():
    """
    Extrait les mots les plus fréquents d'une liste de textes.
    Format attendu : {"texts": ["comm 1", "comm 2"], "max_words": 50}
    """
    data = request.get_json()
    if not data or 'texts' not in data or not isinstance(data['texts'], list):
        return jsonify({"error": "Veuillez fournir une liste 'texts'"}), 400

    texts = data['texts']
    max_words = data.get('max_words', 50)
    
    if not texts:
        return jsonify({"words": []}), 200

    try:
        from sklearn.feature_extraction.text import CountVectorizer
        
        # Stop words français de base + spécifiques au domaine
        french_stop_words = [
            "le", "la", "les", "l", "de", "des", "d", "un", "une", "et", "ou", "mais", "donc",
            "car", "ni", "or", "pour", "dans", "par", "sur", "avec", "sans", "sous", "en", "vers",
            "ce", "cet", "cette", "ces", "mon", "ton", "son", "ma", "ta", "sa", "mes", "tes", "ses",
            "qui", "que", "quoi", "dont", "où", "au", "aux", "du", "je", "tu", "il", "elle", "nous",
            "vous", "ils", "elles", "est", "sont", "a", "ont", "suis", "es", "ne", "pas", "plus",
            "c", "s", "n", "qu", "m", "t", "y", "on", "se", "fait", "faire", "comme", "tout", "tous",
            "très", "bien", "bon", "oui", "non", "merci", "bonjour", "salut", "ça", "ca",
            # Mots spécifiques qui n'apportent pas d'info sur le sentiment
            "econcours", "concours", "plateforme", "site", "service",
            "ministere", "fonction", "publique", "burkina", "faso"
        ]
        
        # Nettoyage basique
        cleaned_texts = [clean_text(t) for t in texts]
        
        vectorizer = CountVectorizer(stop_words=french_stop_words, max_features=max_words)
        X = vectorizer.fit_transform(cleaned_texts)
        
        # Somme des fréquences pour chaque mot
        word_counts = X.sum(axis=0).A1
        words = vectorizer.get_feature_names_out()
        
        # Créer une liste de dictionnaires [{text: "mot", weight: 15}, ...]
        word_freq = [{"text": words[i], "weight": int(word_counts[i])} for i in range(len(words))]
        
        # Trier par poids décroissant
        word_freq = sorted(word_freq, key=lambda x: x['weight'], reverse=True)
        
        return jsonify({"words": word_freq}), 200

    except Exception as e:
        # Si erreur (ex: pas assez de mots, textes vides)
        print(f"Erreur wordcloud: {e}")
        return jsonify({"words": [], "error": str(e)}), 200

@app.route('/retrain', methods=['POST'])
def retrain_model():
    """
    Relance l'entraînement du modèle NLP en fusionnant les nouvelles données.
    """
    global pipeline
    try:
        from nlp.model_training import train_sentiment_model
        # Lancer l'entraînement (bloquant)
        train_sentiment_model()
        
        # Recharger le modèle en mémoire
        if os.path.exists(MODEL_PATH):
            pipeline = joblib.load(MODEL_PATH)
            return jsonify({"status": "ok", "message": "Modèle ré-entraîné et chargé avec succès."}), 200
        else:
            return jsonify({"status": "error", "message": "L'entraînement a terminé mais le modèle n'a pas été trouvé."}), 500
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

# ─── Démarrage ────────────────────────────────────────────────────────────────
if __name__ == '__main__':
    # Lance le serveur sur le port 5000 (accessible en local)
    app.run(host='0.0.0.0', port=5000, debug=True)
