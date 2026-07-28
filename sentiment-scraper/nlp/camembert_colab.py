import pandas as pd
import numpy as np
import re
import torch
from datasets import Dataset, DatasetDict
from transformers import (
    AutoTokenizer, AutoModelForSequenceClassification,
    Trainer, TrainingArguments, EarlyStoppingCallback, set_seed
)
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, precision_recall_fscore_support, confusion_matrix, classification_report
from torch import nn

set_seed(42)

# ============================================================
# 1. Montage Google Drive & Chargement des Données
# ============================================================
from google.colab import drive
print("Connexion à Google Drive...")
drive.mount('/content/drive')

print("Chargement des données depuis Drive...")
# Assurez-vous d'avoir placé Corpus_note_final.csv à la racine de votre Google Drive
df = pd.read_csv('/content/drive/MyDrive/Corpus_note_final.csv', sep=';', encoding='latin1', on_bad_lines='skip')

df = df[['text', 'sentiment']].dropna()
df['sentiment'] = df['sentiment'].astype(str).str.strip().str.upper()

def clean_text(text):
    text = str(text)
    text = re.sub(r'http\S+|www\S+', '', text)
    text = re.sub(r'@\w+', '', text)
    text = re.sub(r'#(\w+)', r'\1', text)
    text = re.sub(r'(.)\1{2,}', r'\1\1', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text

df['text'] = df['text'].apply(clean_text)

corrections = {"POSITF": "POSITIF", "POISITIF": "POSITIF", "POSTIIF": "POSITIF", "NEGATF": "NEGATIF"}
df['sentiment'] = df['sentiment'].replace(corrections)
valid_labels = ["POSITIF", "NEGATIF", "NEUTRE", "INFOS"]
df = df[df['sentiment'].isin(valid_labels)]

# Supprimer les doublons (même logique que les modèles classiques)
df = df.drop_duplicates(subset=["text"])

# Sous-échantillonnage de NEUTRE
neutre = df[df["sentiment"] == "NEUTRE"]
autres = df[df["sentiment"] != "NEUTRE"]
if len(neutre) > 600:
    neutre = neutre.sample(n=600, random_state=42)
df = pd.concat([autres, neutre]).sample(frac=1, random_state=42).reset_index(drop=True)

print("Distribution des classes :")
print(df['sentiment'].value_counts())

# ============================================================
# 2. Encodage des labels
# ============================================================
labels_list = ["NEUTRE", "POSITIF", "NEGATIF", "INFOS"]
label2id = {label: i for i, label in enumerate(labels_list)}
id2label = {i: label for i, label in enumerate(labels_list)}
df['label'] = df['sentiment'].map(label2id)

# ============================================================
# 3. Split Train / Validation / Test (meilleure pratique académique)
#    80% entraînement, 10% validation, 10% test final
# ============================================================
train_df, temp_df = train_test_split(df, test_size=0.2, random_state=42, stratify=df['label'])
val_df, test_df = train_test_split(temp_df, test_size=0.5, random_state=42, stratify=temp_df['label'])
print(f"Train : {len(train_df)} | Validation : {len(val_df)} | Test final : {len(test_df)}")

dataset = DatasetDict({
    "train": Dataset.from_pandas(train_df),
    "validation": Dataset.from_pandas(val_df),
    "test": Dataset.from_pandas(test_df)
})

# ============================================================
# 4. Tokenization (CamemBERT)
#    max_length=256 pour ne pas couper les phrases longues
# ============================================================
print("Téléchargement du tokenizer CamemBERT...")
model_name = "camembert-base"
tokenizer = AutoTokenizer.from_pretrained(model_name)

def tokenize_function(examples):
    return tokenizer(examples["text"], padding="max_length", truncation=True, max_length=256)

tokenized_datasets = dataset.map(tokenize_function, batched=True)

# ============================================================
# 5. Calcul des poids de classe (class_weights)
#    Pénalise le modèle s'il ignore les classes rares (POSITIF, INFOS)
# ============================================================
class_counts = df['label'].value_counts().sort_index()
total = len(df)
class_weights = torch.tensor(
    [total / (len(labels_list) * count) for count in class_counts],
    dtype=torch.float
)
print(f"\nPoids de classe (class_weights) : {class_weights.tolist()}")

# ============================================================
# 6. Chargement du Modèle
# ============================================================
print("Téléchargement du modèle CamemBERT...")
model = AutoModelForSequenceClassification.from_pretrained(
    model_name,
    num_labels=len(labels_list),
    id2label=id2label,
    label2id=label2id
)

# ============================================================
# 7. Trainer avec perte pondérée (WeightedLossTrainer)
# ============================================================
class WeightedLossTrainer(Trainer):
    def compute_loss(self, model, inputs, return_outputs=False, **kwargs):
        labels = inputs.pop("labels")
        outputs = model(**inputs)
        logits = outputs.logits
        weights = class_weights.to(logits.device)
        loss_fn = nn.CrossEntropyLoss(weight=weights)
        loss = loss_fn(logits, labels)
        return (loss, outputs) if return_outputs else loss

# ============================================================
# 8. Configuration de l'Entraînement
# ============================================================
training_args = TrainingArguments(
    output_dir="./camembert-sentiment",
    eval_strategy="epoch",
    save_strategy="epoch",
    logging_strategy="epoch",
    learning_rate=2e-5,
    per_device_train_batch_size=16,
    per_device_eval_batch_size=16,
    num_train_epochs=10,               # Plus d'époques, EarlyStop arrêtera si nécessaire
    weight_decay=0.01,
    warmup_ratio=0.1,
    lr_scheduler_type="cosine",        # Meilleur planning du taux d'apprentissage
    load_best_model_at_end=True,
    metric_for_best_model="f1_macro",
)

def compute_metrics(eval_pred):
    logits, labels = eval_pred
    predictions = np.argmax(logits, axis=-1)
    acc = accuracy_score(labels, predictions)
    precision, recall, f1, _ = precision_recall_fscore_support(
        labels, predictions, average="macro", zero_division=0
    )
    return {
        "accuracy": acc,
        "f1_macro": f1,
        "precision_macro": precision,
        "recall_macro": recall,
    }

trainer = WeightedLossTrainer(
    model=model,
    args=training_args,
    train_dataset=tokenized_datasets["train"],
    eval_dataset=tokenized_datasets["validation"],
    processing_class=tokenizer,
    compute_metrics=compute_metrics,
    callbacks=[EarlyStoppingCallback(early_stopping_patience=3)],
)

# ============================================================
# 9. Entraînement !
# ============================================================
print("\nDébut du Fine-Tuning sur GPU...")
trainer.train()

# ============================================================
# 10. Évaluation Finale sur le jeu de TEST (données jamais vues)
# ============================================================
print("\nÉvaluation finale sur le jeu de test :")
results = trainer.evaluate(tokenized_datasets["test"])
print(results)

preds_output = trainer.predict(tokenized_datasets["test"])
preds = np.argmax(preds_output.predictions, axis=-1)

print("\nMatrice de confusion (lignes = vrai, colonnes = prédit) :")
print(pd.DataFrame(
    confusion_matrix(preds_output.label_ids, preds),
    index=labels_list, columns=labels_list
))

print("\nRapport détaillé par classe :")
print(classification_report(preds_output.label_ids, preds, target_names=labels_list, zero_division=0))

# ============================================================
# 11. Sauvegarde sur Google Drive
# ============================================================
from google.colab import drive
drive.mount('/content/drive')

save_path = "/content/drive/MyDrive/mon_modele_camembert_final"
trainer.save_model(save_path)
tokenizer.save_pretrained(save_path)
print(f"Modèle sauvegardé sur Google Drive : {save_path}")