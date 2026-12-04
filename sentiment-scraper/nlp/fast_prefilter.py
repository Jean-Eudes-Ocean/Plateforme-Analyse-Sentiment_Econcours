"""
nlp/fast_prefilter.py
──────────────────────
Pré-filtre ultra-rapide (regex + heuristiques) pour court-circuiter CamemBERT
sur les textes triviaux ou hors-sujet e-Concours.

Objectif : éliminer ~40-60 % des textes AVANT l'inférence (0ms vs 780ms/texte).

Résultats attendus :
  - Textes TRIVIAUX → classifiés directement en NEUTRE (confiance 0.80)
  - Textes POSITIF fort (regex) → classifiés sans CamemBERT (confiance 0.92)
  - Textes NEGATIF fort (regex) → classifiés sans CamemBERT (confiance 0.93)
  - Textes AMBIGU ou SUBSTANTIEL → passent par CamemBERT (full inference)

Phase 2 — Optimisation des performances du pipeline d'ingestion.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional


# ─── Seuils ──────────────────────────────────────────────────────────────────
MIN_CAMEMBERT_LENGTH   = 6    # Textes < 6 chars (après nettoyage) → NEUTRE


# ─── Regex TRIVIAUX (→ NEUTRE, pas de valeur NLP) ────────────────────────────

RE_TRIVIAL_PRAYER = re.compile(
    r"^[\s\W]*(amen|amine|ameen|alhamdoulilah|alhamdulillah|"
    r"allahu\s*akbar|sous\s*allah|que\s*dieu|gloire\s*[àa]\s*dieu|"
    r"insha?allah|inch?allah|bismillah|subhanallah|"
    r"merci\s*seigneur|dieu\s*merci|dieu\s*est\s*bon|"
    r"que\s*le\s*bon\s*dieu|baraka\s*allah|"
    r"bonne\s*chance\s*(?:[àa]\s*(?:tous|toutes|vous))?|"
    r"bon\s*courage\s*(?:[àa]\s*(?:tous\s*les\s*candidats?|vous|tout\s*le\s*monde))?)[\s\W]*$",
    re.IGNORECASE,
)

RE_TRIVIAL_CONGRATS = re.compile(
    r"^[\s\W]*(f[ée]licitations?|félicitation|bravo|congratulations?|"
    r"bien\s*joué|chapeau|super\s*(?:bien)?|excellent(?:e)?|"
    r"très\s*bien|tres\s*bien|"
    r"(?:f[ée]licitations?\s+)?(?:mon\s+fr[eè]re|ma\s+soeur|mon\s+ami|mes\s+amis|"
    r"les?\s+gars?|[àa]\s+tous?|aux\s+admis?|adjudant|docteur|capitaine))[\s\W]*$",
    re.IGNORECASE,
)

RE_TRIVIAL_AGREEMENT = re.compile(
    r"^[\s\W]*(ok|okay|d'accord|dacord|oui|non|si|"
    r"merci\s*(?:beaucoup|infiniment|mille\s*fois)?|"
    r"de\s*rien|avec\s*plaisir|"
    r"j'aime\s*(?:ça|ca|bien)?|"
    r"bonsoir?|bonjour|salut|bonne\s*soirée?)[\s\W]*$",
    re.IGNORECASE,
)

RE_TRIVIAL_TAG_ONLY = re.compile(
    r"^[\s@\[\]]*(@[\w\s\[\]]+)(\s+@[\w\s\[\]]+)*[\s\W]*$",
    re.IGNORECASE,
)

RE_TRIVIAL_EMOJI_ONLY = re.compile(
    r"^[\s\U0001F000-\U0001FAFF\u2600-\u27BF\uFE00-\uFE0F\u200D\u20E3!?,.\-]*$",
)


# ─── Regex POSITIF FORT ───────────────────────────────────────────────────────

RE_STRONG_POSITIVE = re.compile(
    r"inscription\s+(?:r[ée]ussie|effectu[ée]e|valid[ée]e)|"
    r"paiement\s+(?:effectu[ée]|r[ée]ussi|valid[ée]|re[çc]u)|"
    r"r[ée]c[ée]piss[ée]\s+(?:re[çc]u|t[ée]l[ée]charg[ée]|obtenu|disponible)|"
    r"[çc]a\s+(?:marche|fonctionne)\s+(?:bien|parfaitement|maintenant)|"
    r"merci\s+(?:pour\s+)?(?:la\s+)?rapidit[ée]|"
    r"tr[eè]s\s+(?:fluide|rapide|pratique)|"
    r"sans\s+(?:probl[eè]me|souci|difficult[ée])|"
    r"(?:bravo|f[ée]licitations)\s+(?:[àa]\s+la\s+)?dsi|"
    r"(?:super|excellent|impeccable|parfait)\s+(?:service|application|site|plateforme)|"
    r"tout\s+(?:est\s+)?(?:rentr[ée]\s+dans\s+l'ordre|r[ée]solu|r[ée]gl[ée])|"
    r"probl[eè]me\s+(?:r[ée]solu|r[ée]gl[ée]|solutionn[ée])|"
    r"(?:inscription|compte|paiement)\s+(?:valid[ée]|confirm[ée]|r[ée]ussi)",
    re.IGNORECASE,
)


# ─── Regex NÉGATIF FORT ───────────────────────────────────────────────────────

RE_STRONG_NEGATIVE = re.compile(
    r"(?:impossible|incapable)\s+d[e']\s+(?:payer|télécharger|accéder|se\s+connecter|s'inscrire)|"
    r"[çc]a\s+ne\s+(?:marche|fonctionne|passe)\s+pas|"
    r"ne\s+(?:marche|fonctionne)\s+(?:toujours\s+)?pas|"
    r"le\s+site\s+(?:est\s+)?(?:en\s+panne|inaccessible|planté|bloqué|tombé)|"
    r"paiement\s+(?:échoué|refusé|bloqué|non\s+abouti)|"
    r"débité\s+(?:mais|sans)\s+(?:pas\s+de\s+)?récépissé|"
    r"argent\s+(?:pris|prélevé|débité)\s+(?:mais|et)\s+pas\s+de\s+récépissé|"
    r"c'est\s+(?:du\s+)?(?:n'importe\s+quoi|une\s+arnaque|honteux|scandaleux)|"
    r"(?:on\s+est\s+|je\s+suis\s+)?fatigués?\s+(?:de\s+ce\s+site)?|"
    r"(?:toujours\s+)?(?:le\s+même|les\s+mêmes)\s+(?:problème|bug|erreur)|"
    r"site\s+(?:pourri|nul|catastrophique|inutile)|"
    r"(?:zéro|zero)\s+(?:de\s+conduite)?|perte\s+de\s+temps|"
    r"erreur\s+\d{3}|"
    r"mon\s+(?:inscription|compte|récépissé)\s+(?:n'apparaît|ne\s+s'affiche|introuvable|a\s+disparu)",
    re.IGNORECASE,
)


# ─── Regex HORS-SUJET e-Concours ──────────────────────────────────────────────

RE_OFF_TOPIC = re.compile(
    r"épreuves?\s+(?:physiques?|orales?|écrites?)|"
    r"résultats?\s+(?:définitifs?|d'admissibilité|d'admission)|"
    r"convocation\s+(?:aux\s+épreuves|au\s+centre)|"
    r"liste\s+des?\s+(?:admis|admissibles|lauréats?)|"
    r"(?:discours|allocution)\s+du?\s+(?:ministre|directeur)|"
    r"(?:décorés?|médaille(?:s)?)\s+(?:par\s+)?le\s+ministre|"
    r"arbre\s+de\s+noël|journée\s+culturelle",
    re.IGNORECASE,
)


# ─── Résultats du pré-filtre ──────────────────────────────────────────────────

@dataclass
class PrefilterResult:
    """Résultat d'un pré-filtrage sur un texte unique."""
    text: str
    bypassed: bool
    sentiment: Optional[str]
    confidence: float
    reason: str
    off_topic: bool = False
    needs_camembert: bool = True


def prefilter(text: str) -> PrefilterResult:
    """
    Applique le pré-filtre rapide sur un texte.
    Retourne un PrefilterResult indiquant si CamemBERT est nécessaire.
    """
    if not text or not text.strip():
        return PrefilterResult(
            text=text, bypassed=True, sentiment="NEUTRE", confidence=0.75,
            reason="texte_vide", needs_camembert=False
        )

    raw = text.strip()

    # Longueur réelle sans tags ni ponctuation
    alnum = re.sub(r"@[\w\s\[\]]+|[^\w\s]", "", raw).strip()
    if len(alnum) < MIN_CAMEMBERT_LENGTH:
        return PrefilterResult(
            text=text, bypassed=True, sentiment="NEUTRE", confidence=0.75,
            reason="trop_court", needs_camembert=False
        )

    # Tags seuls
    if RE_TRIVIAL_TAG_ONLY.match(raw):
        return PrefilterResult(
            text=text, bypassed=True, sentiment="NEUTRE", confidence=0.80,
            reason="tag_only", needs_camembert=False
        )

    # Emojis seuls
    if RE_TRIVIAL_EMOJI_ONLY.match(raw):
        return PrefilterResult(
            text=text, bypassed=True, sentiment="NEUTRE", confidence=0.75,
            reason="emoji_only", needs_camembert=False
        )

    # Prières isolées
    if RE_TRIVIAL_PRAYER.match(alnum):
        return PrefilterResult(
            text=text, bypassed=True, sentiment="NEUTRE", confidence=0.82,
            reason="prayer_trivial", needs_camembert=False
        )

    # Félicitations génériques
    if RE_TRIVIAL_CONGRATS.match(alnum):
        return PrefilterResult(
            text=text, bypassed=True, sentiment="NEUTRE", confidence=0.80,
            reason="congrats_trivial", needs_camembert=False
        )

    # Acquiescement / salutation
    if RE_TRIVIAL_AGREEMENT.match(raw):
        return PrefilterResult(
            text=text, bypassed=True, sentiment="NEUTRE", confidence=0.78,
            reason="agreement_trivial", needs_camembert=False
        )

    # Détection hors-sujet (ne court-circuite pas mais marque off_topic)
    off_topic = bool(RE_OFF_TOPIC.search(raw))

    # NÉGATIF FORT
    if RE_STRONG_NEGATIVE.search(raw):
        return PrefilterResult(
            text=text, bypassed=True, sentiment="NEGATIF", confidence=0.93,
            reason="strong_negative_regex", off_topic=off_topic, needs_camembert=False
        )

    # POSITIF FORT
    if RE_STRONG_POSITIVE.search(raw):
        return PrefilterResult(
            text=text, bypassed=True, sentiment="POSITIF", confidence=0.92,
            reason="strong_positive_regex", off_topic=off_topic, needs_camembert=False
        )

    # Texte substantiel → CamemBERT
    return PrefilterResult(
        text=text, bypassed=False, sentiment=None, confidence=0.0,
        reason="needs_camembert", off_topic=off_topic, needs_camembert=True
    )


def prefilter_batch(texts: list) -> list:
    """Applique le pré-filtre sur une liste de textes."""
    return [prefilter(t) for t in texts]


def split_for_inference(texts: list) -> tuple:
    """
    Partitionne une liste de textes :
      - camembert_indices : indices des textes qui nécessitent CamemBERT
      - camembert_texts   : sous-liste correspondante
      - all_results       : résultats pour TOUS les textes
    """
    all_results = prefilter_batch(texts)
    camembert_indices = [i for i, r in enumerate(all_results) if r.needs_camembert]
    camembert_texts = [texts[i] for i in camembert_indices]
    return camembert_indices, camembert_texts, all_results


if __name__ == "__main__":
    samples = [
        "Amen que Dieu vous bénisse",
        "Félicitations mon frère!",
        "ok",
        "Impossible de payer avec Orange Money, ca ne marche pas depuis hier matin!",
        "Mon inscription est réussie, merci pour la rapidité!",
        "Le site est en panne depuis ce matin.",
        "Mon argent a été prélevé mais je n'ai reçu aucun récépissé, c'est une arnaque!",
        "Liste des admissibles au concours de gendarmerie 2024",
        "Quelqu'un peut m'aider avec le récépissé? je n'arrive pas à le télécharger",
    ]
    print(f"{'Texte[:50]':<52} {'Bypass':^7} {'Sentiment':<10} {'Conf':^6} Raison")
    print("-" * 100)
    for s in samples:
        r = prefilter(s)
        flag = "✓" if r.bypassed else "→NLP"
        ot = " [OT]" if r.off_topic else ""
        print(f"{s[:50]:<52} {flag:^7} {(r.sentiment or '—'):<10} {r.confidence:^6.2f} {r.reason}{ot}")
