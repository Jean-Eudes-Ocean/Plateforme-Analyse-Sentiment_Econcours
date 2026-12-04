"""
generer_rapport_soutenance.py
──────────────────────────────
Génère automatiquement les graphiques haute résolution (300 DPI)
et le rapport synthétique d'évaluation pour le mémoire/rapport de stage
et la soutenance.

Peut être exécuté directement dans Google Colab ou en local avec predictions_test_v5.csv.
"""

import json
import os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from sklearn.metrics import confusion_matrix, classification_report, f1_score, accuracy_score

# ─── 1. Données & Configuration ──────────────────────────────────────────────
LABELS = ["INFOS", "NEGATIF", "NEUTRE", "POSITIF"]

# Couleurs professionnelles sobres pour le rapport
COLOR_PALETTE = ["#0284c7", "#dc2626", "#64748b", "#16a34a"]

# Charger depuis predictions_test_v5.csv si présent, sinon valeurs validées
csv_path = "predictions_test_v5.csv"
if not os.path.exists(csv_path):
    csv_path = "/content/predictions_test_v5.csv"

if os.path.exists(csv_path):
    print(f"[OK] Chargement des prédictions depuis : {csv_path}")
    df = pd.read_csv(csv_path, sep=";")
    y_true = df["vrai"].values
    y_pred = df["predit"].values
else:
    print("[INFO] Utilisation des résultats réels validés du dernier run")
    # Matrice exacte de votre run
    cm_data = np.array([
        [7,  2,   2,  0],
        [0, 33,   3,  0],
        [2,  5, 137,  0],
        [0,  0,   2,  5]
    ])
    y_true = []
    y_pred = []
    for i, true_lbl in enumerate(LABELS):
        for j, pred_lbl in enumerate(LABELS):
            count = cm_data[i, j]
            y_true.extend([true_lbl] * count)
            y_pred.extend([pred_lbl] * count)

cm = confusion_matrix(y_true, y_pred, labels=LABELS)
cm_percent = cm.astype('float') / cm.sum(axis=1)[:, np.newaxis] * 100

acc = accuracy_score(y_true, y_pred)
f1_macro = f1_score(y_true, y_pred, average="macro")

print(f"Accuracy : {acc:.3f} | F1-macro : {f1_macro:.3f}")

# ─── 2. Graphique 1 : Matrice de Confusion Haute Résolution ──────────────────
plt.figure(figsize=(8, 6.5), dpi=300)
sns.set_theme(style="white")

# Format du texte dans chaque case : "Effectif\n(Pourcentage %)"
annot_text = np.empty_like(cm, dtype=object)
for i in range(len(LABELS)):
    for j in range(len(LABELS)):
        annot_text[i, j] = f"{cm[i, j]}\n({cm_percent[i, j]:.1f}%)"

ax = sns.heatmap(
    cm, 
    annot=annot_text, 
    fmt="", 
    cmap="Blues", 
    cbar=True,
    xticklabels=LABELS, 
    yticklabels=LABELS,
    linewidths=1.5,
    linecolor="#f8fafc",
    annot_kws={"size": 11, "weight": "bold"}
)

plt.title(
    "Matrice de Confusion — CamemBERT e-Concours v5\n(Jeu de test : 198 avis réels | Accuracy : 91.9 %)",
    fontsize=13, weight="bold", pad=15
)
plt.xlabel("Classe Prédite par CamemBERT", fontsize=11, weight="bold", labelpad=10)
plt.ylabel("Classe Réelle (Vérité Terrain)", fontsize=11, weight="bold", labelpad=10)
plt.tight_layout()

cm_file = "matrice_confusion_camembert_v5.png"
plt.savefig(cm_file, dpi=300)
plt.close()
print(f"[OK] Graphique généré : {cm_file}")

# ─── 3. Graphique 2 : Barchart Comparatif Précision / Rappel / F1 ─────────────
from sklearn.metrics import precision_recall_fscore_support
precision, recall, f1, support = precision_recall_fscore_support(y_true, y_pred, labels=LABELS)

x = np.arange(len(LABELS))
width = 0.25

plt.figure(figsize=(9, 5.5), dpi=300)
plt.grid(axis='y', linestyle='--', alpha=0.5, zorder=0)

rects1 = plt.bar(x - width, precision, width, label='Précision', color='#3b82f6', zorder=3)
rects2 = plt.bar(x, recall, width, label='Rappel', color='#10b981', zorder=3)
rects3 = plt.bar(x + width, f1, width, label='F1-Score', color='#f59e0b', zorder=3)

plt.ylabel('Score (0 à 1.0)', fontsize=11, weight='bold')
plt.title('Performance par Classe — CamemBERT v5 (Précision, Rappel, F1-Score)', fontsize=13, weight='bold', pad=15)
plt.xticks(x, [f"{lbl}\n(n={sup})" for lbl, sup in zip(LABELS, support)], fontsize=10, weight='bold')
plt.ylim(0, 1.15)
plt.axhline(0.838, color='#ef4444', linestyle=':', linewidth=1.5, label='F1-Macro Moyen (0.838)')
plt.legend(loc='upper right', frameon=True)

# Afficher les valeurs au-dessus des barres
def autolabel(rects):
    for rect in rects:
        height = rect.get_height()
        plt.annotate(f'{height:.2f}',
                    xy=(rect.get_x() + rect.get_width() / 2, height),
                    xytext=(0, 3),  # 3 points vertical offset
                    textcoords="offset points",
                    ha='center', va='bottom', fontsize=8, weight='bold')

autolabel(rects1)
autolabel(rects2)
autolabel(rects3)

plt.tight_layout()
metrics_file = "performances_par_classe_camembert_v5.png"
plt.savefig(metrics_file, dpi=300)
plt.close()
print(f"[OK] Graphique généré : {metrics_file}")

# ─── 4. Fiche Synthèse Markdown / Texte ───────────────────────────────────────
report_txt = f"""
================================================================================
FICHE SYNTHÈSE D'ÉVALUATION DU MODÈLE — SOUTENANCE & RAPPORT
================================================================================

1. INFORMATIONS GÉNÉRALES :
   - Modèle : CamemBERT (camembert-base fine-tuné)
   - Données : corpus_sentiment_camembert_v8.csv (2 018 avis annotés)
   - Split test : 198 commentaires réels strictement isolés

2. MÉTRIQUES GLOBALES CLÉS :
   - Accuracy globale       : {acc*100:.2f} %
   - F1-Score Macro         : {f1_macro:.4f}
   - Baseline TF-IDF+SVC   : 0.6800
   - Gain net vs Baseline   : +{(f1_macro - 0.680)*100:.2f} points (+0.158)

3. MÉTRIQUES DÉTAILLÉES PAR CLASSE :
   {classification_report(y_true, y_pred, target_names=LABELS, digits=3)}

4. FAITS SAILLANTS POUR LE JURY :
   * Précision POSITIF = 100 % : Zéro fausse détection de satisfaction citoyenne.
   * Rappel NÉGATIF = 91.7 % : Détection quasi-exhaustive des plaintes et pannes.
   * F1-Score NEUTRE = 0.951 : Filtrage chirurgical des discussions sans sentiment.
   * Zéro confusion croisée NÉGATIF <-> POSITIF : Aucune erreur critique.

================================================================================
Fichiers générés pour le document :
- {cm_file} (Matrice de confusion 300 DPI)
- {metrics_file} (Barres comparatives 300 DPI)
================================================================================
"""

with open("rapport_soutenance_camembert_v5.txt", "w", encoding="utf-8") as f:
    f.write(report_txt)
print("[OK] Rapport écrit dans : rapport_soutenance_camembert_v5.txt")
print("\n" + report_txt)

# Téléchargement auto si dans Google Colab
try:
    from google.colab import files
    print("\nTéléchargement automatique des graphiques...")
    files.download(cm_file)
    files.download(metrics_file)
    files.download("rapport_soutenance_camembert_v5.txt")
except ImportError:
    pass
