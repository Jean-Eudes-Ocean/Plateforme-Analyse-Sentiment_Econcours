package bf.gov.minfonpub.sentiment.service;

import bf.gov.minfonpub.sentiment.entity.AnalyseSentiment;
import bf.gov.minfonpub.sentiment.entity.EService;
import bf.gov.minfonpub.sentiment.entity.PostCollecte;
import bf.gov.minfonpub.sentiment.entity.Publication;
import bf.gov.minfonpub.sentiment.repository.EServiceRepository;
import bf.gov.minfonpub.sentiment.repository.PublicationRepository;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestTemplate;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.LocalDateTime;
import java.time.ZonedDateTime;
import java.util.*;
import java.util.function.BooleanSupplier;

@Slf4j
@Service
@RequiredArgsConstructor
public class NlpIntegrationService {

    private static final int DEDUP_CHUNK_SIZE = 500;
    private static final int NLP_BATCH_SIZE = 50;
    private static final int MAX_EXTERNAL_ID_LENGTH = 150;
    private static final ObjectMapper OBJECT_MAPPER = new ObjectMapper();

    private final PublicationRepository publicationRepository;
    private final EServiceRepository eServiceRepository;
    private final RestTemplate restTemplate;

    @Value("${nlp.service.url}")
    private String nlpServiceUrl;

    public record ImportSummary(int totalChecked, int importedCount, int duplicateCount) {}

    private record ParsedComment(
        String text,
        String externalId,
        String platform,
        LocalDateTime datePublication,
        String author,
        int likes,
        String urlOrigine,
        boolean isReply,
        int repliesCount,
        PostCollecte postCollecte
    ) {}

    /**
     * Appelle le micro-service Python (Flask) pour analyser le sentiment d'un texte.
     */
    @SuppressWarnings("unchecked")
    public Map<String, Object> analyzeText(String text) {
        try {
            String url = nlpServiceUrl + "/predict";
            Map<String, String> request = Map.of("text", text);
            Map<String, Object> response = restTemplate.postForObject(url, request, Map.class);
            return response != null ? response : Map.of("sentiment", "NEUTRE", "confidence", 0.5);
        } catch (Exception e) {
            log.error("Erreur lors de l'appel au service NLP Python : {}", e.getMessage());
            return Map.of("sentiment", "NEUTRE", "confidence", 0.5);
        }
    }

    /**
     * Appelle le micro-service Python (Flask) pour générer le wordcloud à partir d'une liste de textes.
     */
    @SuppressWarnings("unchecked")
    public List<Map<String, Object>> getWordCloud(List<String> texts, int maxWords) {
        try {
            String url = nlpServiceUrl + "/wordcloud";
            Map<String, Object> request = Map.of("texts", texts, "max_words", maxWords);
            Map<String, Object> response = restTemplate.postForObject(url, request, Map.class);
            if (response != null && response.containsKey("words")) {
                return (List<Map<String, Object>>) response.get("words");
            }
            return Collections.emptyList();
        } catch (Exception e) {
            log.error("Erreur lors de l'appel wordcloud au service NLP Python : {}", e.getMessage());
            return Collections.emptyList();
        }
    }

    /**
     * Appelle l'endpoint sans mémoire /collect/posts du collecteur Python.
     */
    @SuppressWarnings("unchecked")
    public Map<String, Object> collectPostsRemote(
            List<Map<String, Object>> sources,
            String depuisIso,
            int resultsLimit,
            double maxChargeUsd) {
        String url = nlpServiceUrl + "/collect/posts";
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("sources", sources);
        if (depuisIso != null && !depuisIso.isBlank()) {
            body.put("depuis", depuisIso);
        }
        body.put("resultsLimit", resultsLimit);
        body.put("maxTotalChargeUsd", maxChargeUsd);
        Map<String, Object> response = restTemplate.postForObject(url, body, Map.class);
        return response != null ? response : Collections.emptyMap();
    }

    /**
     * Appelle l'endpoint sans mémoire /collect/comments du collecteur Python.
     */
    @SuppressWarnings("unchecked")
    public Map<String, Object> collectCommentsRemote(
            List<String> postUrls,
            int resultsLimit,
            int maxItems,
            double maxChargeUsd,
            String depuisIso,
            boolean useDateAddon,
            Map<String, Map<String, String>> postMeta) {
        String url = nlpServiceUrl + "/collect/comments";
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("postUrls", postUrls);
        body.put("resultsLimit", resultsLimit);
        body.put("maxItems", maxItems);
        body.put("maxTotalChargeUsd", maxChargeUsd);
        if (depuisIso != null && !depuisIso.isBlank()) {
            body.put("depuis", depuisIso);
        }
        body.put("useDateAddon", useDateAddon);
        if (postMeta != null && !postMeta.isEmpty()) {
            body.put("postMeta", postMeta);
        }
        Map<String, Object> response = restTemplate.postForObject(url, body, Map.class);
        return response != null ? response : Collections.emptyMap();
    }

    /**
     * Demande au collecteur Python d'arrêter réellement les runs Apify en cours.
     */
    @SuppressWarnings("unchecked")
    public Map<String, Object> abortCollectRemote(List<String> runIds) {
        try {
            String url = nlpServiceUrl + "/collect/abort";
            Map<String, Object> body = (runIds != null && !runIds.isEmpty())
                ? Map.of("runIds", runIds)
                : Collections.emptyMap();
            Map<String, Object> response = restTemplate.postForObject(url, body, Map.class);
            return response != null ? response : Collections.emptyMap();
        } catch (Exception e) {
            log.warn("Impossible de joindre /collect/abort sur le service Python : {}", e.getMessage());
            return Collections.emptyMap();
        }
    }

    /**
     * Normalise le nom de la plateforme d'origine pour un affichage propre dans les graphiques et stats.
     */
    public static String normalizePlatform(String rawSource, String rawPage) {
        String combined = ((rawSource != null ? rawSource : "") + " " + (rawPage != null ? rawPage : "")).toLowerCase();
        if (combined.contains("fonctionpublique")) {
            return "Facebook (Fonction Publique)";
        }
        if (combined.contains("agreburkina") || combined.contains("agre")) {
            return "Facebook (AGRE)";
        }
        if (combined.contains("groups") || combined.contains("groupe")) {
            return "Facebook (Groupes)";
        }
        if (combined.contains("twitter") || combined.contains("t.co") || combined.contains("x.com") || combined.contains("minfonpub_bf")) {
            return "Twitter / X";
        }
        return "Facebook (Fonction Publique)";
    }

    /**
     * Calcule un external_id déterministe conforme au schéma VARCHAR(150).
     */
    public static String resolveExternalId(String rawExternalId, String postUrl, String author, String rawDate, String text) {
        if (rawExternalId != null && !rawExternalId.isBlank()) {
            String trimmed = rawExternalId.trim();
            if (trimmed.length() <= MAX_EXTERNAL_ID_LENGTH) {
                return trimmed;
            }
            return "fb_" + sha256Hex(trimmed).substring(0, 24);
        }
        String safeUrl = postUrl != null ? postUrl.trim() : "";
        String safeAuthor = author != null ? author.trim() : "";
        String safeDate = rawDate != null ? rawDate.trim() : "";
        String safeText = text != null ? text.trim() : "";
        String prefix = safeText.length() > 60 ? safeText.substring(0, 60) : safeText;
        String composite = safeUrl + "_" + safeAuthor + "_" + safeDate + "_" + prefix;
        return "fb_" + sha256Hex(composite).substring(0, 24);
    }

    public int importFromCsv(String csvPath) {
        return importFromCsv(csvPath, "ALL");
    }

    public int importFromCsvWithEservice(String csvPath, String eserviceName) {
        return importResultFromCsvWithEservice(csvPath, eserviceName).importedCount();
    }

    public ImportSummary importResultFromCsvWithEservice(String csvPath, String eserviceName) {
        String jsonPath = csvPath.endsWith(".csv") ? csvPath.substring(0, csvPath.length() - 4) + ".json" : csvPath + ".json";
        File jsonFile = new File(jsonPath);
        if (jsonFile.exists()) {
            try {
                List<Map<String, Object>> comments = OBJECT_MAPPER.readValue(jsonFile, new TypeReference<>() {});
                log.info("Importation directe depuis JSON : {} ({} commentaires)", jsonPath, comments.size());
                return importResultFromComments(comments, eserviceName);
            } catch (Exception e) {
                log.warn("Repli sur le fichier CSV suite à erreur JSON : {}", e.getMessage());
            }
        }
        return importResultFromCsv(csvPath, eserviceName);
    }

    public int importFromCsv(String csvPath, String eserviceName) {
        return importResultFromCsv(csvPath, eserviceName).importedCount();
    }

    public ImportSummary importResultFromCsv(String csvPath, String eserviceName) {
        List<ParsedComment> parsed = parseCsvComments(csvPath);
        ImportSummary summary = importParsedComments(parsed, parsed.size(), eserviceName, null);
        log.info("{} nouvelles publications importées sans doublon sur {} vérifiées ({} doublons, e-service: {})",
            summary.importedCount(), summary.totalChecked(), summary.duplicateCount(), eserviceName);
        return summary;
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> triggerRemoteScraping(Map<String, Object> params) {
        String url = nlpServiceUrl + "/scrape/start";
        return restTemplate.postForObject(url, params, Map.class);
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> getRemoteScrapeStatus() {
        try {
            return restTemplate.getForObject(nlpServiceUrl + "/collect/status", Map.class);
        } catch (Exception e) {
            return Collections.emptyMap();
        }
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> cancelRemoteScraping() {
        return abortCollectRemote(Collections.emptyList());
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> getRemoteScrapeLogs() {
        return Collections.emptyMap();
    }

    @SuppressWarnings("unchecked")
    public List<Map<String, Object>> getRemoteLatestData() {
        return Collections.emptyList();
    }

    public int importFromComments(List<Map<String, Object>> comments, String eserviceName) {
        return importResultFromComments(comments, eserviceName).importedCount();
    }

    public ImportSummary importResultFromComments(List<Map<String, Object>> comments, String eserviceName) {
        return importResultFromComments(comments, eserviceName, Collections.emptyMap(), null);
    }

    /**
     * Importe une liste de commentaires avec rattachement à PostCollecte et arrêt propre entre lots si annulé.
     */
    public ImportSummary importResultFromComments(
            List<Map<String, Object>> comments,
            String eserviceName,
            Map<String, PostCollecte> postByUrl,
            BooleanSupplier isCancelled) {
        if (comments == null || comments.isEmpty()) {
            return new ImportSummary(0, 0, 0);
        }
        List<ParsedComment> parsed = parseMapComments(comments, postByUrl);
        ImportSummary summary = importParsedComments(parsed, comments.size(), eserviceName, isCancelled);
        log.info("{} nouvelles publications importées depuis les données distantes sur {} vérifiées ({} doublons, e-service: {})",
            summary.importedCount(), summary.totalChecked(), summary.duplicateCount(), eserviceName);
        return summary;
    }

    public boolean isNlpServiceAvailable() {
        try {
            restTemplate.getForObject(nlpServiceUrl + "/health", Map.class);
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    private ImportSummary importParsedComments(
            List<ParsedComment> candidates,
            int totalChecked,
            String eserviceName,
            BooleanSupplier isCancelled) {
        if (candidates.isEmpty()) {
            return new ImportSummary(totalChecked, 0, 0);
        }

        EService targetEservice = resolveEservice(eserviceName);
        if (targetEservice == null) {
            log.error("Aucun E-Service trouvé en base. Veuillez insérer les e-services.");
            return new ImportSummary(totalChecked, 0, 0);
        }

        int duplicates = 0;
        Set<String> seenIds = new HashSet<>(candidates.size());
        List<ParsedComment> uniqueInPayload = new ArrayList<>(candidates.size());
        for (ParsedComment item : candidates) {
            if (!seenIds.add(item.externalId())) {
                duplicates++;
            } else {
                uniqueInPayload.add(item);
            }
        }

        Set<String> existingIds = fetchExistingExternalIds(
            uniqueInPayload.stream().map(ParsedComment::externalId).toList()
        );

        List<ParsedComment> newComments = new ArrayList<>();
        for (ParsedComment item : uniqueInPayload) {
            if (existingIds.contains(item.externalId())) {
                duplicates++;
            } else {
                newComments.add(item);
            }
        }

        int imported = 0;
        for (int start = 0; start < newComments.size(); start += NLP_BATCH_SIZE) {
            if (isCancelled != null && isCancelled.getAsBoolean()) {
                log.info("Annulation détectée entre deux lots NLP : {} publications déjà enregistrées sont conservées.", imported);
                break;
            }
            int end = Math.min(start + NLP_BATCH_SIZE, newComments.size());
            imported += processBatch(newComments.subList(start, end), targetEservice);
        }

        return new ImportSummary(totalChecked, imported, duplicates);
    }

    private Set<String> fetchExistingExternalIds(List<String> externalIds) {
        if (externalIds.isEmpty()) {
            return Collections.emptySet();
        }
        Set<String> existing = new HashSet<>();
        for (int start = 0; start < externalIds.size(); start += DEDUP_CHUNK_SIZE) {
            int end = Math.min(start + DEDUP_CHUNK_SIZE, externalIds.size());
            List<String> found = publicationRepository.findExistingExternalIds(externalIds.subList(start, end));
            if (found != null) {
                existing.addAll(found);
            }
        }
        return existing;
    }

    @SuppressWarnings("unchecked")
    private int processBatch(List<ParsedComment> batch, EService eservice) {
        List<String> texts = batch.stream().map(ParsedComment::text).toList();
        List<Map<String, Object>> predictions = Collections.emptyList();
        boolean batchFailed = false;

        try {
            String url = nlpServiceUrl + "/predict/batch";
            Map<String, Object> response = restTemplate.postForObject(url, Map.of("texts", texts), Map.class);
            if (response != null && response.get("results") instanceof List<?> rawResults) {
                predictions = (List<Map<String, Object>>) rawResults;
            }
        } catch (Exception e) {
            log.error("Erreur lors du traitement du batch NLP : {}", e.getMessage());
            batchFailed = true;
        }

        List<Publication> entities = new ArrayList<>(batch.size());
        for (int i = 0; i < batch.size(); i++) {
            Map<String, Object> nlpResult;
            if (!batchFailed && i < predictions.size()) {
                nlpResult = predictions.get(i);
            } else if (batchFailed) {
                nlpResult = analyzeText(batch.get(i).text());
            } else {
                nlpResult = Map.of("sentiment", "NEUTRE", "confidence", 0.5, "sujet", "GENERAL");
            }
            entities.add(buildPublication(batch.get(i), eservice, nlpResult));
        }

        try {
            return publicationRepository.saveAll(entities).size();
        } catch (DataIntegrityViolationException e) {
            log.warn("Conflit d'unicité dans le batch, bascule en sauvegarde individuelle : {}", e.getMessage());
            int saved = 0;
            for (Publication pub : entities) {
                try {
                    publicationRepository.save(pub);
                    saved++;
                } catch (DataIntegrityViolationException dupEx) {
                    log.debug("Doublon ignoré lors du repli individuel (externalId={})", pub.getExternalId());
                }
            }
            return saved;
        }
    }

    private Publication buildPublication(ParsedComment item, EService eservice, Map<String, Object> nlpResult) {
        String polarite = truncate(stringOrDefault(nlpResult.get("sentiment"), "NEUTRE"), 20);
        float confidence = nlpResult.get("confidence") instanceof Number num ? num.floatValue() : 0.5f;
        String sujet = truncate(stringOrDefault(nlpResult.get("sujet"), "GENERAL"), 50);

        Publication pub = new Publication();
        pub.setContenuBrut(item.text());
        pub.setPlateforme(truncate(item.platform(), 50));
        pub.setDatePublication(item.datePublication() != null ? item.datePublication() : LocalDateTime.now());
        pub.setEservice(eservice);
        pub.setPostCollecte(item.postCollecte());
        pub.setExternalId(item.externalId());
        pub.setAuteur(truncate(item.author(), 150));
        pub.setLikes(item.likes());
        pub.setUrlOrigine(item.urlOrigine());
        pub.setIsReply(item.isReply());
        pub.setRepliesCount(item.repliesCount());

        AnalyseSentiment analyse = new AnalyseSentiment();
        analyse.setPolarite(polarite);
        analyse.setScoreConfiance(confidence);
        analyse.setSujet(sujet);
        analyse.setPublication(pub);
        pub.setAnalyseSentiment(analyse);
        return pub;
    }

    private List<ParsedComment> parseCsvComments(String csvPath) {
        List<ParsedComment> parsed = new ArrayList<>();
        try (BufferedReader reader = new BufferedReader(
            new InputStreamReader(new FileInputStream(csvPath), StandardCharsets.UTF_8))) {

            String line;
            boolean first = true;
            int idIdx = -1, textIdx = -1, sourceIdx = -1, pageIdx = -1, dateIdx = -1;
            int authorIdx = -1, likesIdx = -1, urlIdx = -1, isReplyIdx = -1, repliesCountIdx = -1;
            String separator = ",";
            StringBuilder recordBuilder = new StringBuilder();

            while ((line = reader.readLine()) != null) {
                if (recordBuilder.length() > 0) recordBuilder.append("\n");
                recordBuilder.append(line);

                long quotes = recordBuilder.chars().filter(ch -> ch == '"').count();
                if (quotes % 2 != 0) {
                    continue;
                }

                String currentRecord = recordBuilder.toString();
                recordBuilder.setLength(0);

                if (first) {
                    if (currentRecord.contains(";") && currentRecord.split(";").length > currentRecord.split(",").length) {
                        separator = ";";
                    }
                    String[] headers = currentRecord.split(separator, -1);
                    for (int i = 0; i < headers.length; i++) {
                        String col = headers[i].replace("\"", "").trim().toLowerCase();
                        switch (col) {
                            case "id", "external_id", "uid" -> idIdx = i;
                            case "text", "contenu_brut", "content" -> textIdx = i;
                            case "source", "plateforme" -> sourceIdx = i;
                            case "page" -> pageIdx = i;
                            case "date", "date_publication", "post_date" -> dateIdx = i;
                            case "author", "auteur", "profilename" -> authorIdx = i;
                            case "likes", "likes_count" -> likesIdx = i;
                            case "post_url", "url" -> urlIdx = i;
                            case "is_reply" -> isReplyIdx = i;
                            case "replies_count" -> repliesCountIdx = i;
                            default -> {}
                        }
                    }
                    first = false;
                    continue;
                }

                String[] parts = currentRecord.split(separator + "(?=(?:[^\"]*\"[^\"]*\")*[^\"]*$)", -1);
                if (textIdx == -1 || parts.length <= textIdx) continue;

                String text = cleanCsvField(parts[textIdx]);
                if (text.length() < 5) continue;

                String rawId = csvField(parts, idIdx, null);
                String rawSource = csvField(parts, sourceIdx, "");
                String rawPage = csvField(parts, pageIdx, "");
                String author = csvField(parts, authorIdx, "Anonyme");
                String postUrl = csvField(parts, urlIdx, "");
                String rawDate = csvField(parts, dateIdx, "");

                int likes = parseIntSafe(csvField(parts, likesIdx, "0"));
                String rVal = csvField(parts, isReplyIdx, "").toLowerCase();
                boolean isReply = "true".equals(rVal) || "1".equals(rVal);
                int repliesCount = parseIntSafe(csvField(parts, repliesCountIdx, "0"));

                parsed.add(new ParsedComment(
                    text,
                    resolveExternalId(rawId, postUrl, author, rawDate, text),
                    normalizePlatform(rawSource, rawPage),
                    parseDateOrNull(rawDate),
                    author,
                    likes,
                    postUrl,
                    isReply,
                    repliesCount,
                    null
                ));
            }
        } catch (Exception e) {
            log.error("Erreur lors de l'import CSV : {}", e.getMessage(), e);
        }
        return parsed;
    }

    private List<ParsedComment> parseMapComments(
            List<Map<String, Object>> comments,
            Map<String, PostCollecte> postByUrl) {
        List<ParsedComment> parsed = new ArrayList<>(comments.size());
        for (Map<String, Object> comment : comments) {
            if (comment == null) continue;
            Object rawText = comment.get("text");
            if (!(rawText instanceof String textStr)) continue;
            String text = textStr.trim();
            if (text.length() < 5) continue;

            String rawId = stringOrDefault(comment.get("id"), null);
            if (rawId == null || rawId.isBlank()) {
                rawId = stringOrDefault(comment.get("external_id"), null);
            }

            String rawSource = stringOrDefault(comment.get("source"), "facebook");
            String rawPage = stringOrDefault(comment.get("page"), "");
            String author = stringOrDefault(comment.get("author"), "Anonyme");
            String postUrl = stringOrDefault(comment.get("post_url"), "");
            String rawDate = stringOrDefault(comment.get("date"), "");

            LocalDateTime pubDate = parseDateOrNull(rawDate);
            if (pubDate == null) {
                pubDate = LocalDateTime.now();
            }

            PostCollecte linkedPost = resolvePostCollecte(postUrl, postByUrl);

            parsed.add(new ParsedComment(
                text,
                resolveExternalId(rawId, postUrl, author, rawDate, text),
                normalizePlatform(rawSource, rawPage),
                pubDate,
                author,
                extractInt(comment.get("likes")),
                postUrl,
                extractBoolean(comment.get("is_reply")),
                extractInt(comment.get("replies_count")),
                linkedPost
            ));
        }
        return parsed;
    }

    private static PostCollecte resolvePostCollecte(String postUrl, Map<String, PostCollecte> postByUrl) {
        if (postUrl == null || postUrl.isBlank() || postByUrl == null || postByUrl.isEmpty()) {
            return null;
        }
        PostCollecte exact = postByUrl.get(postUrl);
        if (exact != null) {
            return exact;
        }
        for (Map.Entry<String, PostCollecte> entry : postByUrl.entrySet()) {
            String key = entry.getKey();
            if (key != null && (postUrl.contains(key) || key.contains(postUrl))) {
                return entry.getValue();
            }
        }
        return null;
    }

    private EService resolveEservice(String eserviceName) {
        String target = (eserviceName != null && !eserviceName.equals("ALL")) ? eserviceName : "e-Concours";
        return eServiceRepository.findByNomService(target)
            .orElseGet(() -> {
                List<EService> all = eServiceRepository.findAll();
                return all.isEmpty() ? null : all.get(0);
            });
    }

    private static String csvField(String[] parts, int idx, String fallback) {
        if (idx == -1 || parts.length <= idx) return fallback;
        return cleanCsvField(parts[idx]);
    }

    private static String cleanCsvField(String raw) {
        return raw == null ? "" : raw.replace("\"", "").trim();
    }

    private static LocalDateTime parseDateOrNull(String dateStr) {
        if (dateStr == null || dateStr.isBlank()) return null;
        try {
            if (dateStr.endsWith("Z")) {
                return ZonedDateTime.parse(dateStr).toLocalDateTime();
            }
            if (dateStr.length() >= 19) {
                return LocalDateTime.parse(dateStr.substring(0, 19).replace(" ", "T"));
            }
        } catch (Exception ignore) {}
        return null;
    }

    private static int parseIntSafe(String raw) {
        if (raw == null || raw.isBlank()) return 0;
        try {
            return Integer.parseInt(raw.trim());
        } catch (NumberFormatException ignore) {
            return 0;
        }
    }

    private static int extractInt(Object val) {
        if (val instanceof Number n) return n.intValue();
        if (val instanceof String s) return parseIntSafe(s);
        return 0;
    }

    private static boolean extractBoolean(Object val) {
        if (val instanceof Boolean b) return b;
        if (val instanceof String s) return Boolean.parseBoolean(s.trim());
        return false;
    }

    private static String stringOrDefault(Object val, String fallback) {
        return val instanceof String s && !s.isBlank() ? s : fallback;
    }

    private static String truncate(String val, int maxLength) {
        if (val == null || val.length() <= maxLength) return val;
        return val.substring(0, maxLength);
    }

    private static String sha256Hex(String input) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] digest = md.digest(input.getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(digest);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 unavailable", e);
        }
    }
}
