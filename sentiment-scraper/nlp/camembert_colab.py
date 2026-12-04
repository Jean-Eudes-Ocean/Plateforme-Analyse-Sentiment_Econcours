"""
camembert_colab_v3.py — Fine-tuning de CamemBERT pour econcours.gov.bf
=======================================================================

Données  : corpus_sentiment_camembert_v5.csv  (1 563 lignes, split pré-défini)
Classes  : NEUTRE (1 200), NEGATIF (228), INFOS (74), POSITIF (61)

─────────────────────────────────────────────────────────────────────────────
USAGE SUR GOOGLE COLAB (GPU T4 recommandé)
─────────────────────────────────────────────────────────────────────────────
  # Cellule 1 : installer les dépendances
  !pip install -q transformers datasets accelerate scikit-learn emoji

  # Cellule 2 : monter Google Drive (recommandé)
  from google.colab import drive
  drive.mount('/content/drive')
  # Copier le CSV dans : /content/drive/MyDrive/corpus_sentiment_camembert_v5.csv

  # Cellule 3 : lancer l'entraînement
  %run camembert_colab_v3.py

  # Cellule 4 (optionnel) : ré-entraîner avec une autre graine pour la robustesse
  %env SEED=2
  %run camembert_colab_v3.py

─────────────────────────────────────────────────────────────────────────────
CHANGEMENTS v3 par rapport à v2
─────────────────────────────────────────────────────────────────────────────
  - Cible corpus_sentiment_camembert_v5.csv (1 563 lignes, ré-annoté)
  - EXCLUDE_UNCERTAIN=True par défaut (retire les 121 lignes a_verifier=1)
  - Hyperparamètres adaptés au petit dataset :
      * EPOCHS = 10 (avec early stopping patience=4)
      * warmup 15 % des steps (vs 10 %) pour éviter le sur-apprentissage précoce
      * weight_decay = 0.02 (légère régularisation L2 supplémentaire)
  - Gestion du BOM character dans le nom de colonne 'text'
  - label2id recalculé depuis le corpus réel (pas hard-codé dans un ordre fixe)
  - Lissage des poids de classe puissance 0.4 (classes très rares POSITIF/INFOS)
  - Export automatique vers Google Drive si monté
  - Rapport final enrichi : F1 par classe avec barre de progression
"""

import json
import math
import os
import re
import warnings
warnings.filterwarnings("ignore", category=UserWarning)

import numpy as np
import pandas as pd
from sklearn.metrics import (accuracy_score, classification_report,
                             confusion_matrix, f1_score,
                             precision_recall_fscore_support)

# ============================================================
# 0. Configuration
# ============================================================
MODEL_NAME  = "camembert-base"
MAX_LENGTH  = 128       # 95 % des commentaires font moins de 40 mots
EPOCHS      = 10        # early stopping coupe avant si la val ne progresse plus
LEARNING_RATE = 2e-5
BATCH_SIZE  = 16
SEED        = int(os.environ.get("SEED", 42))

# Retire du TRAIN les lignes a_verifier=1 (annotations incertaines)
EXCLUDE_UNCERTAIN = True

# F1-macro de la baseline TF-IDF + LinearSVC (référence de comparaison)
BASELINE_F1_MACRO = 0.68

# Fichier CSV source (v8 harmonisé avec distinction stricte INFOS vs NÉGATIF)
CSV_NAME  = "corpus_sentiment_camembert_v8.csv"
DATA_PATHS = [
    CSV_NAME,
    f"nlp/{CSV_NAME}",
    f"/content/{CSV_NAME}",
    f"/content/drive/MyDrive/{CSV_NAME}",
    f"/content/drive/MyDrive/econcours/{CSV_NAME}",
    f"data/processed/{CSV_NAME}",
    f"/home/tougma/Téléchargements/{CSV_NAME}",
    f"/home/tougma/Bureau/{CSV_NAME}",
    "corpus_sentiment_camembert_v7.csv",
    "nlp/corpus_sentiment_camembert_v7.csv",
    "/content/corpus_sentiment_camembert_v7.csv",
]

# Dossier de sauvegarde du modèle fine-tuné
SAVE_DIR       = "./camembert_econcours_v5"
DRIVE_SAVE_DIR = "/content/drive/MyDrive/econcours/camembert_econcours_v5"

# Classes — ordre alphabétique stable
LABELS   = ["INFOS", "NEGATIF", "NEUTRE", "POSITIF"]
LABEL2ID = {l: i for i, l in enumerate(LABELS)}
ID2LABEL = {i: l for l, i in LABEL2ID.items()}


# ============================================================
# 1. Nettoyage du texte et conversion des emojis en français
# ============================================================
SKIN_TONES_RE   = re.compile(r"[\U0001F3FB-\U0001F3FF]")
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


FB_MENTION_RE = re.compile(r"^([A-ZÀ-ÿ][a-zà-ÿ]+)(?:\s+[A-ZÀ-ÿ][a-zà-ÿ]+){1,2}\s+")
COMMON_START_WORDS = {
    "bonjour", "merci", "félicitations", "felicitations", "svp", "agence", "bravo",
    "salut", "bonsoir", "ministère", "ministere", "dieu", "vraiment", "pourtant",
    "depuis", "pourquoi", "comment", "quand", "attention", "bonne", "chapeau"
}

def clean_text(text) -> str:
    text = str(text).strip()
    # 1. Retrait des tags de contacts au début de commentaire Facebook (ex: "Daouda Traore merci bien")
    m = FB_MENTION_RE.match(text)
    if m and m.group(1).lower() not in COMMON_START_WORDS:
        text = FB_MENTION_RE.sub("", text)

    text = re.sub(r"http\S+|www\.\S+", " ", text)
    text = re.sub(r"#(\w+)", r"\1", text)
    text = emojis_vers_francais(text)
    text = re.sub(r"\b800\s*800\b|\b8008\b", "frais 800 fcfa", text, flags=re.IGNORECASE)
    text = re.sub(r"\brecipisse\b", "récépissé", text, flags=re.IGNORECASE)
    text = re.sub(r"([A-Za-zÀ-ÿ])\1{2,}", r"\1\1", text)
    return re.sub(r"\s+", " ", text).strip()


# ============================================================
# 2. Chargement des données
# ============================================================
csv_file = next((p for p in DATA_PATHS if os.path.exists(p)), None)
if csv_file is None:
    try:
        from google.colab import files
        print(f"Fichier introuvable. Téléverse {CSV_NAME} :")
        csv_file = list(files.upload().keys())[0]
    except ImportError:
        raise FileNotFoundError(
            f"Place {CSV_NAME} à côté du script ou dans :\n"
            + "\n".join(f"  {p}" for p in DATA_PATHS)
        )

print(f"[OK] Chargement : {csv_file}")

# Lecture robuste : auto-détection du séparateur + gestion du BOM
df = pd.read_csv(csv_file, sep=None, engine="python", encoding="utf-8-sig")
df.columns = [c.lstrip("\ufeff").strip() for c in df.columns]

# Nettoyage de base
df = df.dropna(subset=["text", "sentiment"]).copy()
df["sentiment"] = df["sentiment"].astype(str).str.strip().str.upper()
df = df[df["sentiment"].isin(LABELS)].copy()
df["text"] = df["text"].map(clean_text)
df = df[df["text"].str.len() > 0].copy()

# Recalcul systématique des labels depuis LABEL2ID (garantit la cohérence)
df["label"] = df["sentiment"].map(LABEL2ID)

print("\n[OK] Mapping label -> classe :")
for k, v in LABEL2ID.items():
    n = (df["sentiment"] == k).sum()
    print(f"  {v} -> {k:<8}  ({n} exemples au total)")

# ============================================================
# 3. Split train / val / test
# ============================================================
if "split" in df.columns:
    train_df = df[df["split"] == "train"].copy()
    val_df   = df[df["split"] == "val"].copy()
    test_df  = df[df["split"] == "test"].copy()
    print(f"\n[OK] Split depuis la colonne 'split' du CSV")
else:
    from sklearn.model_selection import train_test_split as _split
    train_df, tmp = _split(df, test_size=0.2, random_state=SEED, stratify=df["label"])
    val_df, test_df = _split(tmp, test_size=0.5, random_state=SEED, stratify=tmp["label"])
    print(f"\n[OK] Split stratifié automatique 80/10/10")

# Exclusion des lignes incertaines du TRAIN seulement
if EXCLUDE_UNCERTAIN and "a_verifier" in train_df.columns:
    n_avant = len(train_df)
    train_df = train_df[train_df["a_verifier"] == 0].copy()
    print(f"[=] Lignes incertaines retirées du train : {n_avant - len(train_df)}")

print(f"    Train : {len(train_df)} | Val : {len(val_df)} | Test : {len(test_df)}")

print("\n--- Distribution du train (apres exclusions) ---")
for lbl in LABELS:
    n = (train_df["sentiment"] == lbl).sum()
    bar = "#" * int(n / max(len(train_df), 1) * 30)
    print(f"  {lbl:<8} : {n:>4}  {bar}")

# ============================================================
# 4. Poids de classe (lissage puissance 0.4)
# ============================================================
counts = (train_df["label"].value_counts()
          .reindex(range(len(LABELS))).fillna(1).values)
raw_weights   = len(train_df) / (len(LABELS) * counts)
smooth_weights = np.power(raw_weights, 0.4)
class_weights_np = smooth_weights / smooth_weights.mean()

print("\nPoids de classe (lissage puissance 0.4) :")
for lbl, w, n in zip(LABELS, class_weights_np, counts):
    print(f"  {lbl:<8} : poids={w:.2f}  (n_train={int(n)})")

# ============================================================
# 5. Imports lourds
# ============================================================
import torch
from torch import nn
from datasets import Dataset, DatasetDict
from transformers import (AutoModelForSequenceClassification, AutoTokenizer,
                          DataCollatorWithPadding, EarlyStoppingCallback,
                          Trainer, TrainingArguments, set_seed)

set_seed(SEED)
use_gpu = torch.cuda.is_available()
print(f"\nGPU : {'oui - ' + torch.cuda.get_device_name(0) if use_gpu else 'NON (entraînement lent sans GPU)'}")

# ============================================================
# 6. Tokenisation
# ============================================================
tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)


def to_dataset(d: pd.DataFrame) -> Dataset:
    return Dataset.from_pandas(d[["text", "label"]].reset_index(drop=True))


def tokenize(batch):
    return tokenizer(batch["text"], truncation=True, max_length=MAX_LENGTH)


tokenized = DatasetDict({
    "train"     : to_dataset(train_df),
    "validation": to_dataset(val_df),
    "test"      : to_dataset(test_df),
}).map(tokenize, batched=True)

n_tronques = sum(len(x) >= MAX_LENGTH for x in tokenized["train"]["input_ids"])
print(f"Textes tronques a {MAX_LENGTH} tokens (train) : {n_tronques}/{len(train_df)}")
tokenized = tokenized.remove_columns(["text"])

# ============================================================
# 7. Modèle + Trainer avec perte pondérée
# ============================================================
model = AutoModelForSequenceClassification.from_pretrained(
    MODEL_NAME, num_labels=len(LABELS), id2label=ID2LABEL, label2id=LABEL2ID
)


class WeightedLossTrainer(Trainer):
    """Trainer avec entropie croisée pondérée par classe."""

    def __init__(self, *args, class_weights=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.class_weights = class_weights

    def compute_loss(self, model, inputs, return_outputs=False, **kwargs):
        labels = inputs.pop("labels")
        outputs = model(**inputs)
        loss_fn = nn.CrossEntropyLoss(
            weight=self.class_weights.to(outputs.logits.device)
        )
        loss = loss_fn(outputs.logits, labels)
        return (loss, outputs) if return_outputs else loss


def compute_metrics(eval_pred):
    logits, labels = eval_pred
    preds = np.argmax(logits, axis=-1)
    p, r, f1, _ = precision_recall_fscore_support(
        labels, preds, average="macro", zero_division=0
    )
    return {
        "accuracy"       : accuracy_score(labels, preds),
        "f1_macro"       : f1,
        "precision_macro": p,
        "recall_macro"   : r,
    }


steps_per_epoch = math.ceil(len(train_df) / BATCH_SIZE)
total_steps     = steps_per_epoch * EPOCHS
warmup_steps    = int(0.15 * total_steps)   # 15 % pour éviter le sur-apprentissage précoce

args = TrainingArguments(
    output_dir                  = "./camembert-sentiment-v4",
    eval_strategy               = "epoch",
    save_strategy               = "epoch",
    logging_strategy            = "epoch",
    learning_rate               = LEARNING_RATE,
    per_device_train_batch_size = BATCH_SIZE,
    per_device_eval_batch_size  = 32,
    num_train_epochs            = EPOCHS,
    weight_decay                = 0.02,
    warmup_steps                = warmup_steps,
    lr_scheduler_type           = "cosine",
    load_best_model_at_end      = True,
    metric_for_best_model       = "f1_macro",
    greater_is_better           = True,
    save_total_limit            = 2,
    fp16                        = use_gpu,
    report_to                   = "none",
    seed                        = SEED,
)

trainer_kwargs = dict(
    model           = model,
    args            = args,
    train_dataset   = tokenized["train"],
    eval_dataset    = tokenized["validation"],
    data_collator   = DataCollatorWithPadding(
        tokenizer, pad_to_multiple_of=8 if use_gpu else None
    ),
    compute_metrics = compute_metrics,
    callbacks       = [EarlyStoppingCallback(early_stopping_patience=4)],
    class_weights   = torch.tensor(class_weights_np, dtype=torch.float),
)
try:
    trainer = WeightedLossTrainer(**trainer_kwargs, processing_class=tokenizer)
except TypeError:
    trainer = WeightedLossTrainer(**trainer_kwargs, tokenizer=tokenizer)

# ============================================================
# 8. Entraînement
# ============================================================
print("\n" + "=" * 60)
print(f"  FINE-TUNING CAMEMBERT v3 -- graine {SEED}")
print(f"  Dataset : {CSV_NAME}")
print(f"  Train   : {len(train_df)} | Val : {len(val_df)} | Test : {len(test_df)}")
print(f"  Epochs max : {EPOCHS}  |  Patience : 4  |  Warmup : {warmup_steps} steps")
print("=" * 60)
trainer.train()

# ============================================================
# 9. Évaluation finale
# ============================================================
val_out = trainer.predict(tokenized["validation"])
val_f1  = f1_score(val_out.label_ids,
                   np.argmax(val_out.predictions, axis=-1),
                   average="macro")

test_out = trainer.predict(tokenized["test"])
y_true   = test_out.label_ids
y_pred   = np.argmax(test_out.predictions, axis=-1)
test_f1  = f1_score(y_true, y_pred, average="macro")
test_acc = accuracy_score(y_true, y_pred)

print("\n" + "=" * 60)
print("  RESULTATS SUR LE JEU DE TEST")
print("=" * 60)
print(f"  F1 macro validation : {val_f1:.3f}")
print(f"  F1 macro test       : {test_f1:.3f}   | accuracy : {test_acc:.3f}")
print(f"  Baseline TF-IDF+SVC : {BASELINE_F1_MACRO:.3f}   => gain : {test_f1 - BASELINE_F1_MACRO:+.3f}")

print("\n  F1 par classe :")
per_class_f1 = f1_score(y_true, y_pred, average=None,
                        labels=range(len(LABELS)), zero_division=0)
for lbl, f in zip(LABELS, per_class_f1):
    bar = "#" * int(f * 20)
    print(f"    {lbl:<8} : {f:.3f}  {bar}")

print("\nMatrice de confusion (lignes = vrai, colonnes = predit) :")
cm = confusion_matrix(y_true, y_pred, labels=range(len(LABELS)))
print(pd.DataFrame(cm, index=LABELS, columns=LABELS).to_string())

print("\nRapport complet par classe :")
print(classification_report(y_true, y_pred, target_names=LABELS, zero_division=0))

# ============================================================
# 10. Export des prédictions du test (aide à corriger les annotations)
# ============================================================
proba = torch.softmax(torch.tensor(test_out.predictions), dim=-1).numpy()
errors_df = pd.DataFrame({
    "text"     : test_df["text"].values,
    "vrai"     : [ID2LABEL[i] for i in y_true],
    "predit"   : [ID2LABEL[i] for i in y_pred],
    "confiance": proba.max(axis=1).round(3),
    "correct"  : (y_true == y_pred).astype(int),
})
errors_df.sort_values(["correct", "confiance"], ascending=[True, False]) \
         .to_csv("predictions_test_v5.csv", sep=";", index=False, encoding="utf-8-sig")
print("[OK] predictions_test_v5.csv ecrit (erreurs haute confiance en tete)")
print("     => Ces erreurs confiantes sont souvent des annotations a corriger !")

# ============================================================
# 11. Résultats JSON
# ============================================================
with open(f"resultats_seed{SEED}.json", "w", encoding="utf-8") as f:
    json.dump({
        "seed"              : SEED,
        "corpus"            : CSV_NAME,
        "n_train"           : len(train_df),
        "n_val"             : len(val_df),
        "n_test"            : len(test_df),
        "exclude_uncertain" : EXCLUDE_UNCERTAIN,
        "val_f1_macro"      : round(val_f1, 4),
        "test_f1_macro"     : round(test_f1, 4),
        "test_accuracy"     : round(test_acc, 4),
        "baseline_f1"       : BASELINE_F1_MACRO,
        "gain_vs_baseline"  : round(test_f1 - BASELINE_F1_MACRO, 4),
        "f1_par_classe"     : {l: round(float(s), 4) for l, s in zip(LABELS, per_class_f1)},
        "poids_classes"     : {l: round(float(w), 4) for l, w in zip(LABELS, class_weights_np)},
    }, f, ensure_ascii=False, indent=2)
print(f"[OK] resultats_seed{SEED}.json ecrit")

# ============================================================
# 12. Sauvegarde du modèle (+ copie Drive si disponible)
# ============================================================
os.makedirs(SAVE_DIR, exist_ok=True)
trainer.save_model(SAVE_DIR)
tokenizer.save_pretrained(SAVE_DIR)
print(f"\n[OK] Modele sauvegarde dans : {SAVE_DIR}")

if os.path.exists("/content/drive/MyDrive"):
    import shutil
    os.makedirs(DRIVE_SAVE_DIR, exist_ok=True)
    shutil.copytree(SAVE_DIR, DRIVE_SAVE_DIR, dirs_exist_ok=True)
    shutil.copy(f"resultats_seed{SEED}.json",
                f"{DRIVE_SAVE_DIR}/resultats_seed{SEED}.json")
    shutil.copy("predictions_test_v5.csv",
                f"{DRIVE_SAVE_DIR}/predictions_test_v5.csv")
    print(f"[OK] Copie dans Google Drive : {DRIVE_SAVE_DIR}")

print("\n" + "=" * 60)
print("  DEPLOIEMENT : copier le dossier dans")
print("  sentiment-scraper/models/camembert_econcours/")
print("  L'API Flask lit id2label depuis model.config (pas de hard-code).")
print("=" * 60)
