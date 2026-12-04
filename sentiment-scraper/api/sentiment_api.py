from flask import Flask, request, jsonify
from flask_cors import CORS
import joblib
import os
import re
import sys
import json
import time
import hashlib
import threading
from collections import OrderedDict
from datetime import datetime
from types import SimpleNamespace
from pathlib import Path

# Assurer que le dossier racine sentiment-scraper est dans sys.path
SCRAPER_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if SCRAPER_ROOT not in sys.path:
    sys.path.insert(0, SCRAPER_ROOT)

try:
    from dotenv import load_dotenv
    load_dotenv()
    load_dotenv(os.path.join(SCRAPER_ROOT, ".env"))
    load_dotenv(os.path.join(os.path.dirname(SCRAPER_ROOT), ".env"))
except Exception:
    pass

app = Flask(__name__)
# On autorise les requêtes provenant de notre futur tableau de bord (Frontend)
CORS(app)

# ─── État des runs Apify actifs en mémoire (Phase 3 sans fichier d'état) ─────
_collect_runs_lock = threading.Lock()
_active_collect_runs: dict[str, dict] = {}
_legacy_scrape_lock = threading.Lock()
_legacy_scrape_state = {
    "status": "IDLE",
    "message": "En attente.",
    "error": None,
}

# ─── Chargement des modèles NLP au démarrage ──────────────────────────────────
CAMEMBERT_DIR = os.path.join(SCRAPER_ROOT, "models", "camembert_econcours")
MODEL_PATH = os.path.join(SCRAPER_ROOT, "models", "sentiment_pipeline.pkl")

camembert_model = None
camembert_tokenizer = None
camembert_id2label = None
camembert_loaded = False
pipeline = None

# ─── Cache LRU in-memory (Phase 2 — évite de ré-analyser le même texte) ──────
# Clé = SHA1(texte nettoyé), Valeur = dict résultat
_PREDICTION_CACHE: OrderedDict = OrderedDict()
_CACHE_MAX_SIZE = 5000          # max entrées mémorisées
_cache_lock = threading.Lock()

# ─── Métriques de performance ─────────────────────────────────────────────────
_perf_stats = {
    "total_requests": 0,
    "cache_hits": 0,
    "prefilter_bypassed": 0,
    "camembert_calls": 0,
    "total_texts_processed": 0,
    "started_at": datetime.now().isoformat(),
}
_stats_lock = threading.Lock()

# 1. Tentative de chargement du modèle Deep Learning CamemBERT (Prioritaire)
if os.path.exists(os.path.join(CAMEMBERT_DIR, "config.json")):
    try:
        import torch
        from transformers import AutoTokenizer, AutoModelForSequenceClassification
        print(f"Chargement de CamemBERT depuis : {CAMEMBERT_DIR}")
        camembert_tokenizer = AutoTokenizer.from_pretrained(CAMEMBERT_DIR)
        camembert_model = AutoModelForSequenceClassification.from_pretrained(CAMEMBERT_DIR)
        camembert_model.eval()
        camembert_id2label = {int(k): v for k, v in camembert_model.config.id2label.items()}
        camembert_loaded = True
        print(f"[OK] CamemBERT chargé avec succès ! (Classes: {list(camembert_id2label.values())})")
    except Exception as e:
        print(f"[!] Erreur chargement CamemBERT : {e}")

# 2. Chargement de la baseline TF-IDF + LinearSVC (Secours)
try:
    if os.path.exists(MODEL_PATH):
        pipeline = joblib.load(MODEL_PATH)
        print(f"[OK] Modèle de secours TF-IDF/SVC chargé depuis : {MODEL_PATH}")
except Exception as e:
    print(f"[!] Erreur chargement pipeline TF-IDF : {e}")

ACTIVE_MODEL_NAME = "CamemBERT (e-Concours v3)" if camembert_loaded else ("TF-IDF + LinearSVC" if pipeline else "Aucun")
print(f"[NLP ENGINE] Modèle principal actif : {ACTIVE_MODEL_NAME}")

# ─── Chargement du pré-filtre rapide (Phase 2) ────────────────────────────────
try:
    from nlp.fast_prefilter import prefilter, split_for_inference
    PREFILTER_LOADED = True
    print("[OK] Pré-filtre ultra-rapide (Phase 2) chargé avec succès.")
except ImportError:
    PREFILTER_LOADED = False
    print("[!] Pré-filtre non disponible — toutes les inférences passeront par CamemBERT.")
    def prefilter(text):
        class _FallbackResult:
            bypassed = False; sentiment = None; confidence = 0.0
            reason = "no_prefilter"; off_topic = False; needs_camembert = True
        return _FallbackResult()
    def split_for_inference(texts):
        return list(range(len(texts))), texts, [prefilter(t) for t in texts]

# ─── Fonctions de nettoyage et prétraitement (alignées sur le fine-tuning) ───────
SKIN_TONES_RE = re.compile(r"[\U0001F3FB-\U0001F3FF]")
EMOJI_REPEAT_RE = re.compile(r"([\U0001F300-\U0001FAFF\u2600-\u27BF]\uFE0F?)(?:\s*\1)+")

EMOJI_FR_MAP = {
    "😂": " mdr rire ", "🤣": " mdr rire ", "😹": " mdr rire ",
    "😅": " sourire rire ", "😆": " rire content ", "😁": " grand sourire ",
    "👍": " bravo super ", "👏": " bravo félicitations ", "🙌": " bravo hourra ",
    "💪": " force courage ", "🎉": " fête félicitations ", "🎊": " félicitations fête ",
    "🏆": " champion victoire ", "🥇": " premier victoire ", "🔥": " génial super ",
    "💯": " parfait excellent ", "✨": " magnifique super ", "😎": " fier super ",
    "😊": " content heureux ", "🥰": " amour super ", "😍": " magnifique j'adore ",
    "🤩": " impressionnant génial ", "👌": " parfait excellent ",
    "❤️": " amour super ", "💖": " amour super ", "💕": " amour super ",
    "💙": " amour super ", "🤍": " paix amour ", "🖤": " amour respect ",
    "🙏": " merci prière s'il vous plaît ", "🤲": " prière bénédiction ",
    "😭": " pleure triste ", "😢": " triste larme ", "😥": " triste déçu ",
    "🥺": " supplie s'il vous plaît ", "💔": " cœur brisé triste déception ",
    "😞": " déçu triste ", "😔": " triste abattu ", "😣": " souffrance pénible ",
    "😓": " déception fatigue ",
    "😡": " colère fâché scandale ", "😠": " fâché mécontent ", "🤬": " rage furieux ",
    "👿": " méchant malhonnête ", "😤": " énervé agacé ",
    "🤢": " dégoût écœuré ", "🤮": " dégoût vomir ",
    "🤔": " doute réflexion bizarre ", "🧐": " doute observation ",
    "🤨": " doute suspect ", "🙄": " exaspéré lève les yeux ",
    "🤦": " catastrophe honte ", "🤷": " incompréhension impuissance ",
    "⚠️": " attention alerte problème ", "🚨": " urgence alerte problème ",
    "❌": " échec refus erreur ", "🚫": " interdit refus ", "🛑": " stop arrêt ",
}

def emojis_vers_francais(text: str) -> str:
    text = SKIN_TONES_RE.sub("", text)
    text = EMOJI_REPEAT_RE.sub(r"\1", text)
    for emo, mot in EMOJI_FR_MAP.items():
        if emo in text:
            text = text.replace(emo, mot)
    try:
        import emoji
        text = emoji.demojize(text, language="fr")
        text = re.sub(r":([a-z_]+):", r" \1 ", text).replace("_", " ")
    except Exception:
        pass
    return text

def clean_text_for_nlp(text) -> str:
    text = str(text)
    text = re.sub(r"http\S+|www\.\S+", " ", text)
    text = re.sub(r"#(\w+)", r"\1", text)
    text = emojis_vers_francais(text)
    text = re.sub(r"\b800\s*800\b|\b8008\b", "frais 800 fcfa", text, flags=re.IGNORECASE)
    text = re.sub(r"\brecipisse\b", "récépissé", text, flags=re.IGNORECASE)
    text = re.sub(r"([A-Za-zÀ-ÿ])\1{2,}", r"\1\1", text)
    return re.sub(r"\s+", " ", text).strip()

def clean_text(text):
    return clean_text_for_nlp(text)


# ─── Cache helpers ────────────────────────────────────────────────────────────

def _cache_key(cleaned_text: str) -> str:
    """SHA1 du texte nettoyé — clé de cache."""
    return hashlib.sha1(cleaned_text.encode("utf-8", errors="replace")).hexdigest()


def _cache_get(key: str):
    """Récupère depuis le cache (thread-safe). Retourne None si absent."""
    with _cache_lock:
        if key in _PREDICTION_CACHE:
            _PREDICTION_CACHE.move_to_end(key)   # LRU : déplacer en fin
            return _PREDICTION_CACHE[key]
    return None


def _cache_put(key: str, value: dict) -> None:
    """Insère dans le cache (thread-safe). Évicte le plus ancien si plein."""
    with _cache_lock:
        if key in _PREDICTION_CACHE:
            _PREDICTION_CACHE.move_to_end(key)
        _PREDICTION_CACHE[key] = value
        if len(_PREDICTION_CACHE) > _CACHE_MAX_SIZE:
            _PREDICTION_CACHE.popitem(last=False)   # Évicter le plus ancien


# ─── Inférence CamemBERT par micro-lots ──────────────────────────────────────
CAMEMBERT_BATCH_SIZE = 16    # Taille de micro-lot pour CamemBERT (optimal CPU)


def _run_camembert_batch(cleaned_texts: list) -> list:
    """
    Lance CamemBERT en micro-lots de CAMEMBERT_BATCH_SIZE.
    Retourne une liste de (raw_prediction, max_conf, confidences_dict) par texte.
    """
    import torch
    all_results = []
    for batch_start in range(0, len(cleaned_texts), CAMEMBERT_BATCH_SIZE):
        batch = cleaned_texts[batch_start:batch_start + CAMEMBERT_BATCH_SIZE]
        inputs = camembert_tokenizer(
            batch, return_tensors="pt",
            padding=True, truncation=True, max_length=128
        )
        with torch.no_grad():
            logits = camembert_model(**inputs).logits
            probs = torch.softmax(logits, dim=-1)
            best_ids = torch.argmax(logits, dim=-1).tolist()
            probs_list = probs.tolist()
        for best_id, p_row in zip(best_ids, probs_list):
            pred_label = camembert_id2label[best_id]
            conf = round(float(p_row[best_id]), 3)
            confs = {camembert_id2label[i]: round(float(p), 3) for i, p in enumerate(p_row)}
            all_results.append((pred_label, conf, confs))
    return all_results

# ─── Détection des aspects et causes d'insatisfaction ──────────────────────────
ASPECT_PATTERNS = {
    "PAIEMENT": {
        "label": "Paiement Mobile (792 F / Orange / Moov)",
        "keywords": [
            "792", "orange money", "moov money", "orange", "moov", "paiement", "payé", "payer",
            "débité", "debite", "débit", "debit", "quittance", "facture", "remboursement",
            "argent", "solde", "transaction", "otp", "code de validation", "montant"
        ]
    },
    "RECEPISSE": {
        "label": "Récépissé d'Inscription & Téléchargement",
        "keywords": [
            "récépissé", "recipisse", "récipissé", "recepisse", "télécharger", "telecharger",
            "téléchargement", "telechargement", "mon récépissé", "numéro de récépissé",
            "imprimer", "impression", "pdf", "aucun concours", "ne s'affiche", "code récépissé"
        ]
    },
    "SERVEUR_PERF": {
        "label": "Disponibilité & Lenteur du Serveur",
        "keywords": [
            "serveur", "site inaccessible", "connexion", "ça rame", "ca rame", "plante",
            "planté", "bug", "erreur 500", "erreur 504", "erreur 404", "chargement",
            "impossible d'accéder", "page blanche", "saturé", "saturation", "lent", "lenteur",
            "bloqué", "bloque", "maintenance", "recharger", "crash", "connexion interrompue"
        ]
    },
    "DOSSIER_CRITERES": {
        "label": "Dossiers, Diplômes & Critères d'Éligibilité",
        "keywords": [
            "diplôme", "diplome", "dossier", "bac", "licence", "master", "bepc", "rejeté",
            "rejete", "rejet", "invalide", "âge", "age", "age limite", "cnib", "casier",
            "photo", "pièce", "piece", "certificat", "nationalité", "authentification"
        ]
    },
    "INFORMATION_DATES": {
        "label": "Calendrier, Listes & Résultats des Concours",
        "keywords": [
            "calendrier", "date", "quand", "résultat", "resultat", "résultats", "resultats",
            "admissibilité", "admissibilite", "admis", "liste", "listes", "prolongation",
            "report", "lieu", "centre", "salle", "convocation", "jury", "session"
        ]
    }
}

# Expressions idiomatiques et fortes du contexte burkinabè
STRONG_NEGATIVE_PHRASES = [
    "ça ne passe pas", "ca ne passe pas", "impossible de", "ne marche pas",
    "ne fonctionne pas", "c'est du n'importe quoi", "on est fatigués", "on est fatigues",
    "toujours le même problème", "toujours la même chose", "site pourri", "arnaque",
    "voleurs", "calvaire", "souffrance", "zéro", "décevant", "déception", "incompétents",
    "perte de temps", "problème sans solution", "décourageant"
]

STRONG_POSITIVE_PHRASES = [
    "très fluide", "tres fluide", "merci pour la rapidité", "inscription réussie",
    "inscription reussie", "bravo à la dsi", "bravo a la dsi", "félicitations",
    "felicitations", "superbe initiative", "sans problème", "sans probleme", "bien reçu",
    "bien recu", "parfait", "très efficace", "tres efficace", "impeccable"
]

def detect_aspect(text: str) -> tuple[str, str, list[str]]:
    """
    Détecte la cause/sujet principal du commentaire.
    Retourne (code_sujet, label_sujet, mots_cles_trouves).
    """
    text_lower = text.lower()
    best_aspect = "GENERAL"
    best_label = "Avis général"
    best_score = 0
    matched_kws = []

    for aspect, data in ASPECT_PATTERNS.items():
        found = [kw for kw in data["keywords"] if kw in text_lower]
        if len(found) > best_score:
            best_score = len(found)
            best_aspect = aspect
            best_label = data["label"]
            matched_kws = found

    return best_aspect, best_label, matched_kws

def refine_sentiment(cleaned: str, pred: str, conf: float) -> tuple[str, float]:
    for neg in STRONG_NEGATIVE_PHRASES:
        if neg in cleaned:
            return "NEGATIF", max(conf, 0.92)
    for pos in STRONG_POSITIVE_PHRASES:
        if pos in cleaned:
            return "POSITIF", max(conf, 0.90)
    return pred, conf

# ─── Endpoints de l'API ────────────────────────────────────────────────────────

@app.route('/health', methods=['GET'])
def health_check():
    """Vérifie si l'API et les modèles sont prêts."""
    is_ready = camembert_loaded or (pipeline is not None)
    if not is_ready:
        return jsonify({"status": "error", "message": "Aucun modèle NLP chargé"}), 500
    return jsonify({
        "status": "ok",
        "message": "API opérationnelle",
        "model_loaded": True,
        "active_model": ACTIVE_MODEL_NAME,
        "camembert_loaded": camembert_loaded,
        "baseline_loaded": pipeline is not None
    }), 200


@app.route('/predict', methods=['POST'])
def predict_sentiment():
    """
    Analyse un commentaire (Phase 2 : pré-filtre + cache LRU).
    Format attendu (JSON) : {"text": "Le paiement de 792 par Orange Money a échoué"}
    """
    if not camembert_loaded and pipeline is None:
        return jsonify({"error": "Aucun modèle chargé sur le serveur"}), 500

    data = request.get_json()
    if not data or 'text' not in data:
        return jsonify({"error": "Veuillez fournir un champ 'text' dans le JSON"}), 400

    text = data['text']
    if not text.strip():
        return jsonify({"error": "Le texte est vide"}), 400

    with _stats_lock:
        _perf_stats["total_requests"] += 1
        _perf_stats["total_texts_processed"] += 1

    try:
        cleaned_text = clean_text_for_nlp(text)
        cache_key = _cache_key(cleaned_text)

        # ── 1. Vérification du cache ─────────────────────────────────────────
        cached = _cache_get(cache_key)
        if cached:
            with _stats_lock:
                _perf_stats["cache_hits"] += 1
            return jsonify(dict(cached, cache_hit=True)), 200

        # ── 2. Pré-filtre rapide ──────────────────────────────────────────────
        pf = prefilter(text)
        if pf.bypassed:
            with _stats_lock:
                _perf_stats["prefilter_bypassed"] += 1
            sujet_code, sujet_label, mots_cles = detect_aspect(text)
            result = {
                "text": text,
                "sentiment": pf.sentiment,
                "confidence": pf.confidence,
                "sujet": sujet_code,
                "sujet_label": sujet_label,
                "mots_cles": mots_cles,
                "all_probabilities": {pf.sentiment: pf.confidence},
                "model_used": f"prefilter({pf.reason})",
                "off_topic": pf.off_topic,
            }
            _cache_put(cache_key, result)
            return jsonify(dict(result, cache_hit=False)), 200

        # ── 3. Inférence CamemBERT / TF-IDF ─────────────────────────────────
        with _stats_lock:
            _perf_stats["camembert_calls"] += 1

        if camembert_loaded and camembert_model is not None:
            cam_results = _run_camembert_batch([cleaned_text])
            raw_prediction, max_conf, confidences = cam_results[0]
        else:
            raw_prediction = pipeline.predict([cleaned_text])[0]
            try:
                probabilities = pipeline.predict_proba([cleaned_text])[0]
                classes = pipeline.classes_
                confidences = {classes[i]: round(float(probabilities[i]), 3) for i in range(len(classes))}
                max_conf = max(confidences.values())
            except AttributeError:
                classes = pipeline.classes_
                confidences = {c: 0.85 if c == raw_prediction else 0.05 for c in classes}
                max_conf = 0.85

        final_sentiment, final_confidence = refine_sentiment(cleaned_text, raw_prediction, max_conf)
        sujet_code, sujet_label, mots_cles = detect_aspect(text)

        result = {
            "text": text,
            "sentiment": final_sentiment,
            "confidence": final_confidence,
            "sujet": sujet_code,
            "sujet_label": sujet_label,
            "mots_cles": mots_cles,
            "all_probabilities": confidences,
            "model_used": ACTIVE_MODEL_NAME,
            "off_topic": pf.off_topic,
        }
        _cache_put(cache_key, result)
        return jsonify(dict(result, cache_hit=False)), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/predict/batch', methods=['POST'])
def predict_batch():
    """
    Analyse plusieurs commentaires (Phase 2 : pré-filtre + cache + micro-lots de 16).
    Format attendu : {"texts": ["comm 1", "comm 2"]}

    Stratégie :
      1. Vérification du cache LRU pour chaque texte
      2. Pré-filtre rapide sur les textes non-cachés → NEUTRE/POSITIF/NEGATIF direct
      3. CamemBERT uniquement sur les textes substantiels restants (micro-lots de 16)
    """
    if not camembert_loaded and pipeline is None:
        return jsonify({"error": "Aucun modèle chargé"}), 500

    data = request.get_json()
    if not data or 'texts' not in data or not isinstance(data['texts'], list):
        return jsonify({"error": "Veuillez fournir une liste 'texts'"}), 400

    texts = data['texts']
    if not texts:
        return jsonify({"results": [], "stats": {}}), 200

    t_start = time.time()

    with _stats_lock:
        _perf_stats["total_requests"] += 1
        _perf_stats["total_texts_processed"] += len(texts)

    try:
        cleaned_texts = [clean_text_for_nlp(t) for t in texts]
        results = [None] * len(texts)  # Résultats dans le même ordre que l'entrée

        # ─ Statistiques du batch ──────────────────────────────────────────────
        n_cache_hit = 0
        n_prefiltered = 0
        n_camembert = 0

        # ── ÉTAPE 1 : Cache LRU ───────────────────────────────────────────────
        need_analysis_indices = []
        for i, (orig, cleaned) in enumerate(zip(texts, cleaned_texts)):
            cached = _cache_get(_cache_key(cleaned))
            if cached:
                sujet_code, sujet_label, kws = detect_aspect(orig)
                results[i] = {
                    "text": orig, "sentiment": cached["sentiment"],
                    "confidence": cached["confidence"],
                    "sujet": sujet_code, "sujet_label": sujet_label, "mots_cles": kws,
                    "model_used": cached.get("model_used", ACTIVE_MODEL_NAME),
                    "off_topic": cached.get("off_topic", False),
                    "source": "cache",
                }
                n_cache_hit += 1
            else:
                need_analysis_indices.append(i)

        # ── ÉTAPE 2 : Pré-filtre rapide sur les non-cachés ────────────────────
        camembert_indices_in_sub = []   # indices DANS need_analysis_indices
        camembert_cleaned_texts = []

        for sub_i, orig_i in enumerate(need_analysis_indices):
            orig = texts[orig_i]
            cleaned = cleaned_texts[orig_i]
            pf = prefilter(orig)

            if pf.bypassed:
                sujet_code, sujet_label, kws = detect_aspect(orig)
                result = {
                    "text": orig, "sentiment": pf.sentiment, "confidence": pf.confidence,
                    "sujet": sujet_code, "sujet_label": sujet_label, "mots_cles": kws,
                    "model_used": f"prefilter({pf.reason})",
                    "off_topic": pf.off_topic,
                    "source": "prefilter",
                }
                _cache_put(_cache_key(cleaned), result)
                results[orig_i] = result
                n_prefiltered += 1
            else:
                camembert_indices_in_sub.append(orig_i)
                camembert_cleaned_texts.append(cleaned)

        # ── ÉTAPE 3 : CamemBERT sur micro-lots ───────────────────────────────
        if camembert_indices_in_sub:
            n_camembert = len(camembert_indices_in_sub)
            with _stats_lock:
                _perf_stats["prefilter_bypassed"] += n_prefiltered
                _perf_stats["camembert_calls"] += n_camembert

            if camembert_loaded and camembert_model is not None:
                cam_results = _run_camembert_batch(camembert_cleaned_texts)
                for j, orig_i in enumerate(camembert_indices_in_sub):
                    orig = texts[orig_i]
                    cleaned = cleaned_texts[orig_i]
                    raw_pred, max_conf, confs = cam_results[j]
                    sent, final_conf = refine_sentiment(cleaned, raw_pred, max_conf)
                    sujet_code, sujet_label, kws = detect_aspect(orig)
                    result = {
                        "text": orig, "sentiment": sent, "confidence": final_conf,
                        "sujet": sujet_code, "sujet_label": sujet_label, "mots_cles": kws,
                        "model_used": ACTIVE_MODEL_NAME,
                        "off_topic": False,
                        "source": "camembert",
                    }
                    _cache_put(_cache_key(cleaned), result)
                    results[orig_i] = result
            else:
                # Fallback TF-IDF
                predictions = pipeline.predict(camembert_cleaned_texts)
                for j, orig_i in enumerate(camembert_indices_in_sub):
                    orig = texts[orig_i]
                    cleaned = cleaned_texts[orig_i]
                    sent, conf = refine_sentiment(cleaned, predictions[j], 0.85)
                    sujet_code, sujet_label, kws = detect_aspect(orig)
                    result = {
                        "text": orig, "sentiment": sent, "confidence": conf,
                        "sujet": sujet_code, "sujet_label": sujet_label, "mots_cles": kws,
                        "model_used": "TF-IDF + LinearSVC",
                        "off_topic": False,
                        "source": "tfidf",
                    }
                    _cache_put(_cache_key(cleaned), result)
                    results[orig_i] = result
        else:
            with _stats_lock:
                _perf_stats["prefilter_bypassed"] += n_prefiltered

        elapsed_ms = round((time.time() - t_start) * 1000, 1)
        with _stats_lock:
                _perf_stats["cache_hits"] += n_cache_hit

        return jsonify({
            "results": results,
            "model_used": ACTIVE_MODEL_NAME,
            "stats": {
                "total": len(texts),
                "cache_hits": n_cache_hit,
                "prefiltered": n_prefiltered,
                "camembert_calls": n_camembert,
                "elapsed_ms": elapsed_ms,
                "avg_ms_per_text": round(elapsed_ms / max(len(texts), 1), 1),
            }
        }), 200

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

@app.route('/stats', methods=['GET'])
def get_stats():
    """
    Retourne les métriques de performance du moteur NLP (Phase 2).
    Utile pour monitorer l'efficacité du pré-filtre et du cache.
    """
    with _stats_lock:
        stats = dict(_perf_stats)
    total = max(stats["total_texts_processed"], 1)
    stats["cache_hit_rate_pct"] = round(stats["cache_hits"] / total * 100, 1)
    stats["prefilter_bypass_rate_pct"] = round(stats["prefilter_bypassed"] / total * 100, 1)
    stats["camembert_rate_pct"] = round(stats["camembert_calls"] / total * 100, 1)
    stats["cache_size"] = len(_PREDICTION_CACHE)
    stats["prefilter_loaded"] = PREFILTER_LOADED
    stats["active_model"] = ACTIVE_MODEL_NAME
    return jsonify(stats), 200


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

def _create_stateless_collector():
    from scraper.page_comments_scraper import PageCommentsScraper
    return PageCommentsScraper()


def _register_active_run(run_id: str, cancel_event: threading.Event, collector) -> None:
    if not run_id:
        return
    with _collect_runs_lock:
        _active_collect_runs[run_id] = {
            "cancel_event": cancel_event,
            "collector": collector,
            "started_at": datetime.now().isoformat(),
        }


def _unregister_active_run(run_id: str | None) -> None:
    if not run_id:
        return
    with _collect_runs_lock:
        _active_collect_runs.pop(run_id, None)


def _abort_active_runs(target_run_ids: list[str] | None = None) -> list[str]:
    with _collect_runs_lock:
        ids = list(target_run_ids) if target_run_ids else list(_active_collect_runs.keys())
        entries = [(rid, _active_collect_runs.get(rid)) for rid in ids]

    aborted: list[str] = []
    for rid, info in entries:
        if not rid:
            continue
        collector = info.get("collector") if info else None
        if info and info.get("cancel_event"):
            info["cancel_event"].set()
        try:
            if collector is None:
                collector = _create_stateless_collector()
            if collector.abort_run(rid):
                aborted.append(rid)
        except Exception:
            pass
    return aborted


@app.route('/collect/posts', methods=['POST'])
def collect_posts_endpoint():
    """
    Endpoint sans mémoire Phase 3 : découvre les posts récents des sources actives
    sans cache local ni sélection métier (retourne tous les posts découverts + coût Apify).
    """
    data = request.get_json(silent=True) or {}
    sources = data.get("sources") or []
    depuis = data.get("depuis")
    results_limit = int(data.get("resultsLimit", 15))
    max_charge_usd = float(data.get("maxTotalChargeUsd", 0.30))

    cancel_event = threading.Event()
    started_run_ids: list[str] = []
    try:
        collector = _create_stateless_collector()

        def _on_start(rid: str) -> None:
            started_run_ids.append(rid)
            _register_active_run(rid, cancel_event, collector)

        result = collector.collect_posts(
            sources=sources,
            since_iso=depuis,
            results_limit=results_limit,
            max_charge_usd=max_charge_usd,
            cancel_event=cancel_event,
            on_run_started=_on_start,
        )
        return jsonify(result), 200
    except RuntimeError as e:
        return jsonify({"error": str(e), "apify_status": "QUOTA_EXCEEDED"}), 402
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        for rid in started_run_ids:
            _unregister_active_run(rid)


@app.route('/collect/comments', methods=['POST'])
def collect_comments_endpoint():
    """
    Endpoint sans mémoire Phase 3 : extrait en un run Apify les commentaires des posts
    sélectionnés par Spring Boot et renvoie les commentaires normalisés + coût réel.
    """
    data = request.get_json(silent=True) or {}
    post_urls = data.get("postUrls") or []
    results_limit = int(data.get("resultsLimit", 40))
    max_items = int(data.get("maxItems", 150))
    max_charge_usd = float(data.get("maxTotalChargeUsd", 0.30))
    depuis = data.get("depuis")
    use_date_addon = bool(data.get("useDateAddon", False))
    post_meta = data.get("postMeta") or {}

    cancel_event = threading.Event()
    started_run_ids: list[str] = []
    try:
        collector = _create_stateless_collector()

        def _on_start(rid: str) -> None:
            started_run_ids.append(rid)
            _register_active_run(rid, cancel_event, collector)

        result = collector.collect_comments(
            post_urls=post_urls,
            results_limit=results_limit,
            max_items=max_items,
            max_charge_usd=max_charge_usd,
            since_iso=depuis,
            use_date_addon=use_date_addon,
            post_meta=post_meta,
            cancel_event=cancel_event,
            on_run_started=_on_start,
        )
        return jsonify(result), 200
    except RuntimeError as e:
        return jsonify({"error": str(e), "apify_status": "QUOTA_EXCEEDED"}), 402
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        for rid in started_run_ids:
            _unregister_active_run(rid)


@app.route('/collect/abort', methods=['POST', 'DELETE'])
def collect_abort_endpoint():
    """
    Arrête réellement tout run Apify en cours via POST /v2/actor-runs/{runId}/abort.
    """
    data = request.get_json(silent=True) or {}
    run_ids = data.get("runIds")
    aborted = _abort_active_runs(run_ids if isinstance(run_ids, list) else None)
    return jsonify({
        "status": "ABORTED",
        "abortedRunIds": aborted,
    }), 200


@app.route('/collect/status', methods=['GET'])
def collect_status_endpoint():
    """
    Statut sans état disque des runs Apify en cours côté collecteur Python.
    """
    with _collect_runs_lock:
        active_ids = list(_active_collect_runs.keys())
    return jsonify({
        "activeRuns": len(active_ids),
        "runIds": active_ids,
        "status": "RUNNING" if active_ids else "IDLE",
    }), 200


@app.route('/scrape/status', methods=['GET'])
def scrape_status():
    """Statut léger sans lecture de progress.json."""
    with _collect_runs_lock:
        active_ids = list(_active_collect_runs.keys())
    with _legacy_scrape_lock:
        status = "RUNNING" if active_ids else _legacy_scrape_state.get("status", "IDLE")
        return jsonify({
            "status": status,
            "message": _legacy_scrape_state.get("message", ""),
            "error": _legacy_scrape_state.get("error"),
            "activeRuns": len(active_ids),
            "runIds": active_ids,
        }), 200


@app.route('/scrape/cancel', methods=['POST', 'DELETE'])
def scrape_cancel():
    """
    Route de compatibilité : déclenche un véritable abort Apify sur les runs en cours.
    """
    data = request.get_json(silent=True) or {}
    run_ids = data.get("runIds")
    aborted = _abort_active_runs(run_ids if isinstance(run_ids, list) else None)
    with _legacy_scrape_lock:
        _legacy_scrape_state["status"] = "CANCELLED"
        _legacy_scrape_state["message"] = "Collecte annulée."
    return jsonify({
        "status": "CANCELLED",
        "abortedRunIds": aborted,
        "message": "Collecte et run Apify arrêtés." if aborted else "Collecte annulée.",
    }), 200

# ─── Démarrage ────────────────────────────────────────────────────────────────
if __name__ == '__main__':
    # Eviter use_reloader=True (debug=True) qui charge CamemBERT deux fois en RAM et peut relancer
    # le worker Flask pendant une collecte en conteneur Docker.
    debug_mode = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    app.run(host='0.0.0.0', port=5000, debug=debug_mode, threaded=True)
