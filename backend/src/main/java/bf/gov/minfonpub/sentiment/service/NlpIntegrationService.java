package bf.gov.minfonpub.sentiment.service;

import bf.gov.minfonpub.sentiment.entity.AnalyseSentiment;
import bf.gov.minfonpub.sentiment.entity.EService;
import bf.gov.minfonpub.sentiment.entity.Publication;
import bf.gov.minfonpub.sentiment.repository.EServiceRepository;
import bf.gov.minfonpub.sentiment.repository.PublicationRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestTemplate;
import java.time.LocalDateTime;
import java.util.*;

@Slf4j
@Service
@RequiredArgsConstructor
public class NlpIntegrationService {

    private final PublicationRepository publicationRepository;
    private final EServiceRepository eServiceRepository;
    private final RestTemplate restTemplate;

    @Value("${nlp.service.url}")
    private String nlpServiceUrl;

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
     * Importe les données du fichier CSV du scraper Python en base de données.
     * Utilise e-Concours par défaut si l'e-service n'est pas spécifié.
     */
    public int importFromCsv(String csvPath) {
        return importFromCsv(csvPath, "ALL");
    }

    /**
     * Délègue à importFromCsv avec le bon e-service.
     */
    public int importFromCsvWithEservice(String csvPath, String eserviceName) {
        return importFromCsv(csvPath, eserviceName);
    }

    /**
     * Importe les données du fichier CSV, en associant les publications à l'e-service spécifié.
     * Si eserviceName = "ALL" ou null, on utilise e-Concours par défaut.
     * Sinon, on recherche l'e-service par nom exact.
     */
    public int importFromCsv(String csvPath, String eserviceName) {
        int count = 0;
        // Structures temporaires pour le traitement en batch
        List<String> batchTexts    = new ArrayList<>();
        List<String> batchPlatform = new ArrayList<>();
        List<EService> batchEservice = new ArrayList<>();
        List<java.time.LocalDateTime> batchDates = new ArrayList<>();
        final int BATCH_SIZE = 50;

        try {
            java.io.BufferedReader reader = new java.io.BufferedReader(
                new java.io.InputStreamReader(new java.io.FileInputStream(csvPath), java.nio.charset.StandardCharsets.UTF_8));
            String line;
            boolean first = true;

            int textIdx = -1;
            int platformIdx = -1;
            int dateIdx = -1;
            String separator = ",";

            while ((line = reader.readLine()) != null) {
                if (first) {
                    if (line.contains(";") && line.split(";").length > line.split(",").length) {
                        separator = ";";
                    }
                    String[] parts = line.split(separator, -1);
                    for (int i = 0; i < parts.length; i++) {
                        String col = parts[i].replace("\"", "").trim().toLowerCase();
                        if (col.equals("text") || col.equals("contenu_brut")) textIdx = i;
                        if (col.equals("source") || col.equals("page") || col.equals("plateforme")) platformIdx = i;
                        if (col.equals("date") || col.equals("date_publication") || col.equals("post_date")) dateIdx = i;
                    }
                    first = false;
                    continue;
                }

                final String sep = separator;
                String[] parts = line.split(sep + "(?=(?:[^\"]*\"[^\"]*\")*[^\"]*$)", -1);

                if (textIdx == -1 || parts.length <= textIdx) continue;

                String text = parts[textIdx].replace("\"", "").trim();
                String platform = (platformIdx != -1 && parts.length > platformIdx)
                    ? parts[platformIdx].replace("\"", "").trim() : "facebook";

                if (platform.startsWith("facebook") || platform.isBlank()) platform = "facebook";
                
                java.time.LocalDateTime pubDate = null;
                if (dateIdx != -1 && parts.length > dateIdx) {
                    String dateStr = parts[dateIdx].replace("\"", "").trim();
                    try {
                        if (dateStr.endsWith("Z")) {
                            pubDate = java.time.ZonedDateTime.parse(dateStr).toLocalDateTime();
                        } else if (dateStr.length() >= 19) {
                            pubDate = java.time.LocalDateTime.parse(dateStr.substring(0, 19).replace(" ", "T"));
                        }
                    } catch (Exception ignore) {}
                }

                if (text.isEmpty() || text.length() < 5) continue;

                // Éviter les doublons en base
                if (publicationRepository.existsByContenuBrut(text)) continue;

                // Résoudre l'e-service
                EService eservice;
                if (eserviceName != null && !eserviceName.equals("ALL")) {
                    eservice = eServiceRepository.findByNomService(eserviceName)
                        .orElseGet(() -> eServiceRepository.findAll().isEmpty() ? null : eServiceRepository.findAll().get(0));
                } else {
                    eservice = detectEservice(text);
                }

                if (eservice == null) {
                    log.error("Aucun E-Service trouvé en base. Veuillez insérer les e-services.");
                    continue;
                }

                // Accumuler pour le traitement en batch
                batchTexts.add(text);
                batchPlatform.add(platform);
                batchEservice.add(eservice);
                batchDates.add(pubDate);

                // Traiter le batch quand il atteint BATCH_SIZE
                if (batchTexts.size() >= BATCH_SIZE) {
                    count += _processBatch(batchTexts, batchPlatform, batchEservice, batchDates);
                    batchTexts.clear();
                    batchPlatform.clear();
                    batchEservice.clear();
                    batchDates.clear();
                }
            }
            reader.close();

            // Traiter le dernier batch (incomplet)
            if (!batchTexts.isEmpty()) {
                count += _processBatch(batchTexts, batchPlatform, batchEservice, batchDates);
            }

        } catch (Exception e) {
            log.error("Erreur lors de l'import CSV : {}", e.getMessage(), e);
        }
        log.info("{} publications importées depuis le CSV (e-service: {})", count, eserviceName);
        return count;
    }

    /**
     * Traite un batch de textes en appelant /predict/batch (1 seul appel HTTP pour tout le lot).
     * Retourne le nombre de publications sauvegardées.
     */
    @SuppressWarnings("unchecked")
    private int _processBatch(List<String> texts, List<String> platforms, List<EService> eservices, List<java.time.LocalDateTime> dates) {
        int saved = 0;
        try {
            // Appel batch au micro-service NLP
            String url = nlpServiceUrl + "/predict/batch";
            Map<String, Object> request = Map.of("texts", texts);
            Map<String, Object> response = restTemplate.postForObject(url, request, Map.class);

            List<Map<String, Object>> results = Collections.emptyList();
            if (response != null && response.containsKey("results")) {
                results = (List<Map<String, Object>>) response.get("results");
            }

            for (int i = 0; i < texts.size(); i++) {
                String text = texts.get(i);
                String platform = platforms.get(i);
                EService eservice = eservices.get(i);

                String polarite = "NEUTRE";
                float confidence = 0.5f;

                if (i < results.size()) {
                    Map<String, Object> r = results.get(i);
                    polarite   = (String) r.getOrDefault("sentiment", "NEUTRE");
                    confidence = ((Number) r.getOrDefault("confidence", 0.5)).floatValue();
                }

                Publication pub = new Publication();
                pub.setContenuBrut(text);
                pub.setPlateforme(platform);
                pub.setDatePublication(dates.get(i) != null ? dates.get(i) : LocalDateTime.now());
                pub.setEservice(eservice);

                AnalyseSentiment analyse = new AnalyseSentiment();
                analyse.setPolarite(polarite);
                analyse.setScoreConfiance(confidence);
                analyse.setPublication(pub);
                pub.setAnalyseSentiment(analyse);

                publicationRepository.save(pub);
                saved++;
            }
        } catch (Exception e) {
            log.error("Erreur lors du traitement du batch NLP : {}", e.getMessage());
            // Fallback : traitement individuel si le batch échoue
            for (int i = 0; i < texts.size(); i++) {
                try {
                    Map<String, Object> nlpResult = analyzeText(texts.get(i));
                    Publication pub = new Publication();
                    pub.setContenuBrut(texts.get(i));
                    pub.setPlateforme(platforms.get(i));
                    pub.setDatePublication(dates.get(i) != null ? dates.get(i) : LocalDateTime.now());
                    pub.setEservice(eservices.get(i));

                    AnalyseSentiment analyse = new AnalyseSentiment();
                    analyse.setPolarite((String) nlpResult.getOrDefault("sentiment", "NEUTRE"));
                    analyse.setScoreConfiance(((Number) nlpResult.getOrDefault("confidence", 0.5)).floatValue());
                    analyse.setPublication(pub);
                    pub.setAnalyseSentiment(analyse);

                    publicationRepository.save(pub);
                    saved++;
                } catch (Exception ex) {
                    log.error("Erreur fallback individuel : {}", ex.getMessage());
                }
            }
        }
        return saved;
    }

    /**
     * Détecte automatiquement l'e-service ciblé à partir du contenu du commentaire.
     */
    private EService detectEservice(String text) {
        String targetName = "e-Concours"; // par défaut
        return eServiceRepository.findByNomService(targetName)
            .orElseGet(() -> eServiceRepository.findAll().isEmpty() ? null : eServiceRepository.findAll().get(0));
    }

    /**
     * Vérifie si le micro-service Python est disponible.
     */
    public boolean isNlpServiceAvailable() {
        try {
            String url = nlpServiceUrl + "/health";
            restTemplate.getForObject(url, Map.class);
            return true;
        } catch (Exception e) {
            return false;
        }
    }
}
