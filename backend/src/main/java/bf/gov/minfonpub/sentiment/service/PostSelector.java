package bf.gov.minfonpub.sentiment.service;

import bf.gov.minfonpub.sentiment.entity.PostCollecte;
import bf.gov.minfonpub.sentiment.entity.RegleFiltrage;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.util.*;
import java.util.regex.Pattern;

/**
 * Moteur métier sans état de filtrage (posts et commentaires via regle_filtrage)
 * et de sélection par delta des posts cibles avant interrogation Apify.
 */
@Slf4j
@Service
public class PostSelector {

    private static final List<String> EXPLICIT_DOMAINS = List.of(
        "econcours.gov.bf", "www.econcours.gov.bf", "econcours.bf", "e-concours", "econcours"
    );

    private static final Pattern RE_MENTIONS = Pattern.compile("@\\[[^\\]]+\\]|@\\w+");
    private static final Pattern RE_NON_ALNUM = Pattern.compile("[^\\p{L}\\p{N}\\s]");
    private static final List<Pattern> RE_COMMERCIAL_SIGNALS = List.of(
        Pattern.compile("\\bwhatsapp\\b", Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE),
        Pattern.compile("\\b(inbox|en pv|message priv[ée])\\b", Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE),
        Pattern.compile("\\b(vente de|tarif|prix|promo|promotion|livraison|commander|boutique)\\b", Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE),
        Pattern.compile("(?:\\+?226[\\s.-]?\\d{2}|\\b\\d{2}(?:[\\s.-]?\\d{2}){3}\\b)")
    );

    public record QualificationResult(boolean qualifie, String motifRejet) {}

    public record TargetPost(PostCollecte post, int observedCommentsCount, int delta) {}

    public record FilterCommentsResult(
        List<Map<String, Object>> accepted,
        int rejectedCount,
        Map<String, Integer> rejectionsByReason
    ) {}

    /**
     * Évalue si un post découvert relève de la plateforme e-Concours selon les règles actives en base (portée POST).
     * Retourne également le motif exact de rejet pour traçabilité dans post_collecte (T8).
     */
    public QualificationResult evaluatePostQualification(String rawText, List<RegleFiltrage> postRules) {
        if (rawText == null || rawText.isBlank()) {
            return new QualificationResult(false, "Texte vide");
        }

        String normalized = rawText.toLowerCase(Locale.ROOT)
            .replaceAll("[#_]+", " ")
            .replaceAll("\\s+", " ")
            .trim();

        boolean hasExplicitDomain = EXPLICIT_DOMAINS.stream().anyMatch(normalized::contains);

        List<RegleFiltrage> safeRules = postRules != null ? postRules : Collections.emptyList();
        if (!hasExplicitDomain) {
            for (RegleFiltrage rule : safeRules) {
                if (!Boolean.TRUE.equals(rule.getActif())) continue;
                if (!"EXCLURE".equalsIgnoreCase(rule.getAction())) continue;
                if (matchesRule(normalized, rawText, rule)) {
                    String label = rule.getLibelle() != null && !rule.getLibelle().isBlank()
                        ? rule.getLibelle() : "Hors sujet";
                    return new QualificationResult(false, label);
                }
            }
            if (normalized.contains("admissibilité")
                    || normalized.contains("admissibilite")
                    || normalized.contains("admission")) {
                return new QualificationResult(false, "Hors sujet : résultats");
            }
        }

        for (RegleFiltrage rule : safeRules) {
            if (!Boolean.TRUE.equals(rule.getActif())) continue;
            if (!"INCLURE".equalsIgnoreCase(rule.getAction())) continue;
            if (matchesRule(normalized, rawText, rule)) {
                return new QualificationResult(true, null);
            }
        }

        if (hasExplicitDomain) {
            return new QualificationResult(true, null);
        }

        return new QualificationResult(false, "Aucun mot-clé cible");
    }

    /**
     * Sélectionne les posts qualifiés à interroger pour leurs commentaires en ne retenant que ceux
     * ayant accumulé au moins deltaMinimum nouveaux commentaires (ou jamais vérifiés avec > 0 commentaire),
     * triés par delta décroissant et bornés à maxPostsParCollecte.
     */
    public List<TargetPost> selectTargets(
            List<PostCollecte> eligiblePosts,
            Map<String, Integer> observedCountsByUrl,
            int deltaMinimum,
            int maxPostsParCollecte,
            boolean includeNeverChecked) {

        if (eligiblePosts == null || eligiblePosts.isEmpty() || maxPostsParCollecte <= 0) {
            return Collections.emptyList();
        }

        int effectiveMinDelta = Math.max(1, deltaMinimum);
        Map<String, Integer> counts = observedCountsByUrl != null ? observedCountsByUrl : Collections.emptyMap();
        List<TargetPost> candidates = new ArrayList<>();

        for (PostCollecte post : eligiblePosts) {
            if (!Boolean.TRUE.equals(post.getQualifie()) || !Boolean.TRUE.equals(post.getActif())) {
                continue;
            }
            int previousCount = post.getCompteurFbDernier() != null ? post.getCompteurFbDernier() : 0;
            int observedCount = counts.getOrDefault(post.getUrl(), previousCount);
            if (observedCount < previousCount) {
                // Resynchronisation sans collecte lorsque des commentaires ont été supprimés sur Facebook
                continue;
            }
            int delta = observedCount - previousCount;
            boolean neverChecked = (post.getDerniereVerifLe() == null);
            boolean eligibleDelta = delta >= effectiveMinDelta
                || (includeNeverChecked && neverChecked && observedCount > 0);
            if (eligibleDelta) {
                int effectiveDelta = (delta == 0 && neverChecked) ? observedCount : delta;
                candidates.add(new TargetPost(post, observedCount, effectiveDelta));
            }
        }

        candidates.sort(
            Comparator.comparingInt(TargetPost::delta).reversed()
                .thenComparing(t -> t.post().getPublieLe(), Comparator.nullsLast(Comparator.reverseOrder()))
        );

        return candidates.size() > maxPostsParCollecte
            ? new ArrayList<>(candidates.subList(0, maxPostsParCollecte))
            : candidates;
    }

    /**
     * Calcule resultsLimit = min(ceil(sum(delta) * 1.3) + 5, maxCommentairesCollecte).
     */
    public int computeResultsLimit(List<TargetPost> targets, int maxCommentairesCollecte) {
        if (targets == null || targets.isEmpty()) {
            return 0;
        }
        int sumDelta = targets.stream().mapToInt(TargetPost::delta).sum();
        int estimated = (int) Math.ceil(sumDelta * 1.3) + 5;
        return Math.max(1, Math.min(estimated, Math.max(1, maxCommentairesCollecte)));
    }

    /**
     * Applique les règles actives de portée COMMENTAIRE (LONGUEUR_MIN, EXCLURE, SPAM + co-occurrence commerciale T9)
     * et retourne les commentaires retenus ainsi que les compteurs détaillés par motif de rejet.
     */
    public FilterCommentsResult filterComments(List<Map<String, Object>> comments, List<RegleFiltrage> commentRules) {
        if (comments == null || comments.isEmpty()) {
            return new FilterCommentsResult(Collections.emptyList(), 0, Collections.emptyMap());
        }

        int minLength = 8;
        String minLengthLabel = "Trop court";
        List<CompiledRule> excludeRules = new ArrayList<>();
        List<CompiledRule> spamRules = new ArrayList<>();

        if (commentRules != null) {
            for (RegleFiltrage rule : commentRules) {
                if (!Boolean.TRUE.equals(rule.getActif())) continue;
                String action = rule.getAction() != null ? rule.getAction().toUpperCase(Locale.ROOT) : "";
                String label = rule.getLibelle() != null && !rule.getLibelle().isBlank() ? rule.getLibelle() : action;
                switch (action) {
                    case "LONGUEUR_MIN" -> {
                        try {
                            minLength = Integer.parseInt(rule.getMotif().trim());
                            minLengthLabel = label;
                        } catch (Exception ignore) {}
                    }
                    case "EXCLURE" -> compileRule(rule, label).ifPresent(excludeRules::add);
                    case "SPAM" -> compileRule(rule, label).ifPresent(spamRules::add);
                    default -> {}
                }
            }
        }

        List<Map<String, Object>> accepted = new ArrayList<>();
        Map<String, Integer> rejectionsByReason = new LinkedHashMap<>();
        int rejected = 0;

        for (Map<String, Object> comment : comments) {
            if (comment == null) continue;
            Object rawObj = comment.get("text");
            String text = rawObj instanceof String s ? s.trim() : "";

            if (text.length() < minLength) {
                rejected++;
                rejectionsByReason.merge(minLengthLabel, 1, Integer::sum);
                continue;
            }

            String cleaned = RE_MENTIONS.matcher(text).replaceAll("").trim();
            String alnum = RE_NON_ALNUM.matcher(cleaned).replaceAll("").trim();
            if (alnum.length() < 6) {
                rejected++;
                rejectionsByReason.merge(minLengthLabel, 1, Integer::sum);
                continue;
            }

            String excludeLabel = findFirstMatchingLabel(alnum, excludeRules);
            if (excludeLabel == null) {
                excludeLabel = findFirstMatchingLabel(text, excludeRules);
            }
            if (excludeLabel != null) {
                rejected++;
                rejectionsByReason.merge(excludeLabel, 1, Integer::sum);
                continue;
            }

            String spamLabel = findFirstMatchingLabel(text, spamRules);
            if (spamLabel == null && isCommercialMultiSignalSpam(text)) {
                spamLabel = "Spam commercial";
            }
            if (spamLabel != null) {
                rejected++;
                rejectionsByReason.merge(spamLabel, 1, Integer::sum);
                continue;
            }

            accepted.add(comment);
        }

        return new FilterCommentsResult(accepted, rejected, rejectionsByReason);
    }

    private record CompiledRule(String label, boolean regex, Pattern pattern, String rawLower) {}

    private Optional<CompiledRule> compileRule(RegleFiltrage rule, String label) {
        if (rule.getMotif() == null || rule.getMotif().isBlank()) {
            return Optional.empty();
        }
        if (Boolean.TRUE.equals(rule.getEstRegex())) {
            try {
                Pattern p = Pattern.compile(rule.getMotif(), Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);
                return Optional.of(new CompiledRule(label, true, p, rule.getMotif().toLowerCase(Locale.ROOT)));
            } catch (Exception e) {
                log.warn("Regex invalide dans regle_filtrage (id={}, motif={}): {}", rule.getId(), rule.getMotif(), e.getMessage());
                return Optional.empty();
            }
        }
        return Optional.of(new CompiledRule(label, false, null, rule.getMotif().toLowerCase(Locale.ROOT)));
    }

    private static String findFirstMatchingLabel(String candidate, List<CompiledRule> rules) {
        String lower = candidate.toLowerCase(Locale.ROOT);
        for (CompiledRule rule : rules) {
            if (rule.regex()) {
                if (rule.pattern().matcher(candidate).find()) {
                    return rule.label();
                }
            } else if (lower.contains(rule.rawLower())) {
                return rule.label();
            }
        }
        return null;
    }

    private static boolean isCommercialMultiSignalSpam(String text) {
        int signals = 0;
        for (Pattern p : RE_COMMERCIAL_SIGNALS) {
            if (p.matcher(text).find()) {
                signals++;
                if (signals >= 2) {
                    return true;
                }
            }
        }
        return false;
    }

    private boolean matchesRule(String normalizedLower, String rawText, RegleFiltrage rule) {
        if (rule.getMotif() == null || rule.getMotif().isBlank()) {
            return false;
        }
        if (Boolean.TRUE.equals(rule.getEstRegex())) {
            try {
                return Pattern.compile(rule.getMotif(), Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE)
                    .matcher(rawText).find();
            } catch (Exception e) {
                log.warn("Regex POST invalide (id={}): {}", rule.getId(), e.getMessage());
                return false;
            }
        }
        return normalizedLower.contains(rule.getMotif().toLowerCase(Locale.ROOT));
    }
}
