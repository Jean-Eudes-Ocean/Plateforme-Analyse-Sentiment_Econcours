package bf.gov.minfonpub.sentiment.controller;

import bf.gov.minfonpub.sentiment.repository.EServiceRepository;
import bf.gov.minfonpub.sentiment.repository.PublicationRepository;
import bf.gov.minfonpub.sentiment.service.NlpIntegrationService;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import java.util.*;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicReference;

@RestController
@RequestMapping("/api")
@RequiredArgsConstructor
@CrossOrigin(origins = "http://localhost:4200")
public class DashboardController {

    private final PublicationRepository publicationRepository;
    private final EServiceRepository eServiceRepository;
    private final NlpIntegrationService nlpService;
    private final ObjectMapper objectMapper = new ObjectMapper();

    /** Chemins configurés dans application.properties */
    @Value("${scraper.python.exe}")
    private String PYTHON_EXE;

    @Value("${scraper.dir}")
    private String SCRAPER_DIR;

    /** État partagé du scraping asynchrone */
    private final AtomicReference<String> scrapeStatus  = new AtomicReference<>("IDLE");
    private final AtomicReference<String> scrapeMessage = new AtomicReference<>("");
    private int lastImportedCount = 0;

    /** Référence au processus Python en cours (pour pouvoir l'annuler) */
    private volatile Process currentProcess = null;

    private final ExecutorService executor = Executors.newSingleThreadExecutor();

    /**
     * KPI globaux : nombre total d'avis, statut de l'IA, etc.
     */
    @GetMapping("/stats")
    public ResponseEntity<Map<String, Object>> getStats() {
        Map<String, Object> stats = new LinkedHashMap<>();
        stats.put("totalPublications", publicationRepository.count());
        stats.put("totalAnalyses", publicationRepository.countByAnalyseSentimentIsNotNull());
        stats.put("nlpServiceUp", nlpService.isNlpServiceAvailable());

        // Répartition globale des sentiments
        List<Object[]> globalCounts = publicationRepository.countGlobalSentiment();
        Map<String, Long> sentimentGlobal = new LinkedHashMap<>();
        sentimentGlobal.put("POSITIF", 0L);
        sentimentGlobal.put("NEUTRE", 0L);
        sentimentGlobal.put("NEGATIF", 0L);
        sentimentGlobal.put("INFOS", 0L);
        for (Object[] row : globalCounts) {
            sentimentGlobal.put((String) row[0], ((Number) row[1]).longValue());
        }
        stats.put("sentimentGlobal", sentimentGlobal);

        // NOUVEAU : Répartition par source (plateforme)
        List<Object[]> sourceCounts = publicationRepository.countByPlateforme();
        Map<String, Long> volumeBySource = new LinkedHashMap<>();
        for (Object[] row : sourceCounts) {
            volumeBySource.put((String) row[0], ((Number) row[1]).longValue());
        }
        stats.put("volumeBySource", volumeBySource);

        // NOUVEAU : Évolution temporelle
        List<Object[]> dateCounts = publicationRepository.countByDateCollecte();
        Map<String, Long> volumeByDate = new LinkedHashMap<>();
        for (Object[] row : dateCounts) {
            if (row[0] != null) {
                volumeByDate.put(row[0].toString(), ((Number) row[1]).longValue());
            }
        }
        stats.put("volumeByDate", volumeByDate);

        // Évolution des sentiments par date (pour le graphique décideur)
        List<Object[]> sentDateCounts = publicationRepository.countSentimentByDate();
        // Structure: { "2025-01-01": { POSITIF: x, NEUTRE: y, NEGATIF: z }, ... }
        Map<String, Map<String, Long>> sentimentByDate = new LinkedHashMap<>();
        for (Object[] row : sentDateCounts) {
            if (row[0] == null) continue;
            String date = row[0].toString();
            String polarite = (String) row[1];
            Long count = ((Number) row[2]).longValue();
            sentimentByDate.computeIfAbsent(date, k -> {
                Map<String, Long> m = new LinkedHashMap<>();
                m.put("POSITIF", 0L); m.put("NEUTRE", 0L); m.put("NEGATIF", 0L); m.put("INFOS", 0L);
                return m;
            }).put(polarite, count);
        }
        stats.put("sentimentByDate", sentimentByDate);

        return ResponseEntity.ok(stats);
    }

    /**
     * Statistiques par e-service (pour les graphiques par plateforme).
     */
    @GetMapping("/stats/by-service")
    public ResponseEntity<List<Map<String, Object>>> getStatsByService() {
        List<Object[]> rawData = publicationRepository.countSentimentByEService();
        Map<String, Map<String, Long>> result = new LinkedHashMap<>();

        for (Object[] row : rawData) {
            String service = (String) row[0];
            String polarite = (String) row[1];
            Long count = ((Number) row[2]).longValue();

            result.computeIfAbsent(service, k -> {
                Map<String, Long> m = new LinkedHashMap<>();
                m.put("POSITIF", 0L); m.put("NEUTRE", 0L); m.put("NEGATIF", 0L); m.put("INFOS", 0L);
                return m;
            }).put(polarite, count);
        }

        List<Map<String, Object>> response = new ArrayList<>();
        result.forEach((service, sentiments) -> {
            Map<String, Object> entry = new LinkedHashMap<>();
            entry.put("service", service);
            entry.putAll(sentiments);
            response.add(entry);
        });

        return ResponseEntity.ok(response);
    }

    /**
     * Données pour le nuage de mots.
     */
    @GetMapping("/stats/wordcloud")
    public ResponseEntity<List<Map<String, Object>>> getWordCloudData(
            @RequestParam(defaultValue = "ALL") String service,
            @RequestParam(defaultValue = "NEGATIF") String polarite,
            @RequestParam(defaultValue = "500") int limit,
            @RequestParam(defaultValue = "50") int maxWords) {
            
        List<String> texts = publicationRepository.findTextsForWordCloud(service, polarite, PageRequest.of(0, limit));
        if (texts.isEmpty()) {
            return ResponseEntity.ok(Collections.emptyList());
        }
        
        List<Map<String, Object>> wordCloud = nlpService.getWordCloud(texts, maxWords);
        return ResponseEntity.ok(wordCloud);
    }


    /**
     * Liste paginée des publications avec leur analyse.
     * @param page  Numéro de page (0-based, défaut: 0)
     * @param size  Taille de la page (défaut: 20)
     */
    @GetMapping("/publications/recent")
    public ResponseEntity<Map<String, Object>> getRecentPublications(
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "20") int size,
            @RequestParam(defaultValue = "ALL") String service,
            @RequestParam(defaultValue = "ALL") String sentiment,
            @RequestParam(defaultValue = "ALL") String period,
            @RequestParam(required = false) String dateDebut,
            @RequestParam(required = false) String dateFin) {

        java.time.LocalDateTime startDate = null;
        if ("7D".equalsIgnoreCase(period) || "7".equals(period)) {
            startDate = java.time.LocalDateTime.now().minusDays(7);
        } else if ("30D".equalsIgnoreCase(period) || "30".equals(period)) {
            startDate = java.time.LocalDateTime.now().minusDays(30);
        } else if ("90D".equalsIgnoreCase(period)) {
            startDate = java.time.LocalDateTime.now().minusDays(90);
        } else if (dateDebut != null && !dateDebut.isBlank()) {
            try {
                startDate = java.time.LocalDate.parse(dateDebut).atStartOfDay();
            } catch (Exception ignore) {}
        }

        Pageable pageable = PageRequest.of(page, size);
        Page<bf.gov.minfonpub.sentiment.entity.Publication> pubPage =
            publicationRepository.findWithFiltersPageable(service, sentiment, startDate, pageable);

        // Seuil "NOUVEAU" : publications importées dans les 15 dernières minutes
        java.time.LocalDateTime newThreshold = java.time.LocalDateTime.now().minusMinutes(15);

        List<Map<String, Object>> result = new ArrayList<>();
        for (var pub : pubPage.getContent()) {
            Map<String, Object> entry = new LinkedHashMap<>();
            entry.put("id", pub.getId());
            entry.put("contenu", pub.getContenuBrut().substring(0, Math.min(200, pub.getContenuBrut().length())));
            entry.put("plateforme", pub.getPlateforme());
            entry.put("service", pub.getEservice().getNomService());
            entry.put("dateCollecte", pub.getDateCollecte());
            entry.put("datePublication", pub.getDatePublication());
            // Badge NOUVEAU : vrai si importé il y a moins de 15 minutes
            boolean isNew = pub.getDateCollecte() != null && pub.getDateCollecte().isAfter(newThreshold);
            entry.put("isNew", isNew);
            if (pub.getAnalyseSentiment() != null) {
                entry.put("polarite", pub.getAnalyseSentiment().getPolarite());
                entry.put("scoreConfiance", pub.getAnalyseSentiment().getScoreConfiance());
            } else {
                entry.put("polarite", "N/A");
                entry.put("scoreConfiance", 0);
            }
            result.add(entry);
        }

        Map<String, Object> response = new LinkedHashMap<>();
        response.put("content", result);
        response.put("currentPage", pubPage.getNumber());
        response.put("totalPages", pubPage.getTotalPages());
        response.put("totalElements", pubPage.getTotalElements());
        response.put("hasNext", pubPage.hasNext());
        return ResponseEntity.ok(response);
    }

    /**
     * Déclencher manuellement une analyse d'un texte.
     */
    @PostMapping("/analyze")
    public ResponseEntity<Map<String, Object>> analyzeText(@RequestBody Map<String, String> body) {
        String text = body.getOrDefault("text", "");
        if (text.isBlank()) {
            return ResponseEntity.badRequest().body(Map.of("error", "Le texte est vide"));
        }
        Map<String, Object> result = nlpService.analyzeText(text);
        return ResponseEntity.ok(result);
    }

    /**
     * Exporter les données de la dernière collecte (latest_scrape.csv) dans le format
     * du corpus d'entraînement (Corpus_note_final.csv) avec la colonne sentiment vide.
     *
     * Format de sortie :
     *   text;sentiment;id;source;page;post_url;post_date;keyword;author;date;likes;replies_count;is_reply;scraped_at
     *
     * Encodage : Windows-1252 (cp1252) pour compatibilité avec Excel.
     */
    @GetMapping("/export/annotation")
    public ResponseEntity<byte[]> exportForAnnotation() {
        String csvPath = "C:/Users/roile/.gemini/antigravity-ide/scratch/Plateforme-Analyse-Sentiment/sentiment-scraper/data/processed/latest_scrape.csv";
        java.io.File f = new java.io.File(csvPath);
        if (!f.exists()) {
            return ResponseEntity.status(404).build();
        }

        java.io.StringWriter sw = new java.io.StringWriter();

        // En-tête identique à Corpus_note_final.csv
        sw.write("text;sentiment;id;source;page;post_url;post_date;keyword;author;date;likes;replies_count;is_reply;scraped_at\n");

        try (java.io.BufferedReader reader = new java.io.BufferedReader(
                new java.io.InputStreamReader(new java.io.FileInputStream(f), java.nio.charset.StandardCharsets.UTF_8))) {

            String line;
            boolean first = true;
            int textIdx = -1, idIdx = -1, sourceIdx = -1, pageIdx = -1,
                postUrlIdx = -1, postDateIdx = -1, keywordIdx = -1, authorIdx = -1,
                dateIdx = -1, likesIdx = -1, repliesIdx = -1, isReplyIdx = -1, scrapedAtIdx = -1;

            while ((line = reader.readLine()) != null) {
                String[] parts = line.split(",(?=(?:[^\"]*\"[^\"]*\")*[^\"]*$)", -1);
                if (first) {
                    for (int i = 0; i < parts.length; i++) {
                        String col = parts[i].replace("\"", "").trim().toLowerCase();
                        switch (col) {
                            case "text"          -> textIdx     = i;
                            case "id"            -> idIdx       = i;
                            case "source"        -> sourceIdx   = i;
                            case "page"          -> pageIdx     = i;
                            case "post_url"      -> postUrlIdx  = i;
                            case "post_date"     -> postDateIdx = i;
                            case "keyword"       -> keywordIdx  = i;
                            case "author"        -> authorIdx   = i;
                            case "date"          -> dateIdx     = i;
                            case "likes"         -> likesIdx    = i;
                            case "replies_count" -> repliesIdx  = i;
                            case "is_reply"      -> isReplyIdx  = i;
                            case "scraped_at"    -> scrapedAtIdx= i;
                        }
                    }
                    first = false;
                    continue;
                }

                if (textIdx == -1 || parts.length <= textIdx) continue;
                String text = parts[textIdx].replace("\"", "").trim();
                if (text.isEmpty() || text.length() < 5) continue;

                // Echapper les points-virgules dans le texte pour ne pas casser le CSV
                text = text.replace(";", ",");

                // Helper pour extraire une valeur depuis le tableau de colonnes
                final String[] p = parts;
                java.util.function.IntFunction<String> val = idx ->
                    (idx != -1 && idx < p.length) ? p[idx].replace("\"", "").replace(";", ",").trim() : "";

                sw.write(text + ";"
                    + ";"                              // sentiment VIDE (a annoter)
                    + val.apply(idIdx) + ";"
                    + val.apply(sourceIdx) + ";"
                    + val.apply(pageIdx) + ";"
                    + val.apply(postUrlIdx) + ";"
                    + val.apply(postDateIdx) + ";"
                    + val.apply(keywordIdx) + ";"
                    + val.apply(authorIdx) + ";"
                    + val.apply(dateIdx) + ";"
                    + val.apply(likesIdx) + ";"
                    + val.apply(repliesIdx) + ";"
                    + val.apply(isReplyIdx) + ";"
                    + val.apply(scrapedAtIdx) + "\n");
            }
        } catch (Exception e) {
            e.printStackTrace();
            return ResponseEntity.status(500).build();
        }

        // Encodage cp1252 pour compatibilité Excel Windows
        byte[] bytes;
        try {
            bytes = sw.toString().getBytes(java.nio.charset.Charset.forName("windows-1252"));
        } catch (Exception e) {
            bytes = sw.toString().getBytes(java.nio.charset.StandardCharsets.UTF_8);
        }

        String filename = "annotation_" + java.time.LocalDate.now().toString() + ".csv";
        return ResponseEntity.ok()
            .header("Content-Disposition", "attachment; filename=\"" + filename + "\"")
            .header("Content-Type", "text/csv; charset=windows-1252")
            .body(bytes);
    }

    /**
     * Importer les données du CSV Python en base (déclenchement manuel ou auto).

     */
    @PostMapping("/scrape/import")
    public ResponseEntity<Map<String, Object>> importData(@RequestBody Map<String, String> body) {
        String csvPath = body.getOrDefault("csvPath",
            "C:/Users/roile/.gemini/antigravity-ide/scratch/Plateforme-Analyse-Sentiment/sentiment-scraper/data/processed/latest_scrape.csv");
        int count = nlpService.importFromCsv(csvPath);
        return ResponseEntity.ok(Map.of("imported", count, "message", count + " publications importées avec succès"));
    }

    /**
     * Importer directement le corpus annoté (corpus_note.csv) — pour démo et test.
     */
    @PostMapping("/scrape/import-corpus")
    public ResponseEntity<Map<String, Object>> importCorpus() {
        String corpusPath = "C:/Users/roile/.gemini/antigravity-ide/scratch/Plateforme-Analyse-Sentiment/sentiment-scraper/data/processed/corpus_note.csv";
        java.io.File f = new java.io.File(corpusPath);
        if (!f.exists()) {
            return ResponseEntity.status(404).body(Map.of("error", "Fichier corpus_note.csv introuvable."));
        }
        int count = nlpService.importFromCsv(corpusPath);
        return ResponseEntity.ok(Map.of(
            "imported", count,
            "message", count + " commentaires du corpus importés et analysés."
        ));
    }

    /**
     * Interroger l'état du scraping en cours.
     * Renvoie également la progression depuis le fichier progress.json écrit par le scraper.
     */
    @GetMapping("/scrape/status")
    public ResponseEntity<Map<String, Object>> getScrapeStatus() {
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("status", scrapeStatus.get());
        result.put("message", scrapeMessage.get());
        result.put("lastImported", lastImportedCount);

        // Lire la progression depuis progress.json via Jackson
        int progress = 0;
        int collected = 0;
        int target = 0;
        String step = "";
        java.io.File progressFile = new java.io.File(SCRAPER_DIR + "/data/logs/progress.json");
        if (progressFile.exists()) {
            try {
                JsonNode node = objectMapper.readTree(progressFile);
                progress  = node.path("progress").asInt(0);
                collected = node.path("collected").asInt(0);
                target    = node.path("target").asInt(0);
                step      = node.path("step").asText("");
            } catch (Exception ignore) {}
        }
        result.put("progress",  progress);
        result.put("collected", collected);
        result.put("target",    target);
        result.put("step",      step);

        return ResponseEntity.ok(result);
    }

    /**
     * Récupère le contenu complet des logs du scraper.
     */
    @GetMapping("/scrape/logs")
    public ResponseEntity<Map<String, String>> getScrapeLogs() {
        java.io.File logFile = new java.io.File(SCRAPER_DIR + "/data/logs/scraper.log");
        if (!logFile.exists()) {
            return ResponseEntity.ok(Map.of("logs", "Aucun log disponible."));
        }
        try {
            String logs = new String(java.nio.file.Files.readAllBytes(logFile.toPath()), java.nio.charset.StandardCharsets.UTF_8);
            return ResponseEntity.ok(Map.of("logs", logs));
        } catch (Exception e) {
            return ResponseEntity.ok(Map.of("logs", "Erreur lors de la lecture des logs : " + e.getMessage()));
        }
    }

    // Les méthodes extractJsonInt/extractJsonStr ont été supprimées.
    // Le parsing de progress.json est maintenant fait via Jackson ObjectMapper (cf. getScrapeStatus).

    /**
     * Annuler le scraping en cours (détruit le processus Python).
     */
    @DeleteMapping("/scrape/cancel")
    public ResponseEntity<Map<String, Object>> cancelScraping() {
        Process proc = currentProcess;
        if (proc != null && proc.isAlive()) {
            proc.destroyForcibly();
            currentProcess = null;
            scrapeStatus.set("IDLE");
            scrapeMessage.set("Collecte annulée par l'administrateur.");
            // Réinitialiser le fichier de progression
            try {
                java.io.File progressFile = new java.io.File(SCRAPER_DIR + "/data/logs/progress.json");
                if (progressFile.exists()) progressFile.delete();
            } catch (Exception ignore) {}
            return ResponseEntity.ok(Map.of("status", "CANCELLED", "message", "Collecte annulée avec succès."));
        }
        return ResponseEntity.ok(Map.of("status", "IDLE", "message", "Aucune collecte en cours."));
    }

    /**
     * Réinitialiser toutes les publications et analyses de la base.
     * Uniquement accessible par un ADMIN (sécurisé par Spring Security).
     */
    @DeleteMapping("/scrape/reset")
    public ResponseEntity<Map<String, Object>> resetData() {
        long countBefore = publicationRepository.count();
        publicationRepository.deleteAll();
        return ResponseEntity.ok(Map.of(
            "status", "ok",
            "deleted", countBefore,
            "message", countBefore + " publications et leurs analyses supprimées avec succès."
        ));
    }

    /**
     * Déclencher manuellement le scraping de manière ASYNCHRONE.
     *
     *   - target      : objectif de commentaires (défaut: 500)
     *   - maxPosts    : max de posts par page (défaut: 200)
     *   - maxComments : max de commentaires par post (défaut: 200)
     *   - eservice    : e-service cible (ALL, e-Concours) — pour l'import
     *   - sinceDays   : filtre de date (0 = tout, 30 = mois passé, 365 = an passé)
     */
    @PostMapping("/scrape/trigger")
    public ResponseEntity<Map<String, Object>> triggerScraping(@RequestBody(required = false) Map<String, Object> params) {

        if ("RUNNING".equals(scrapeStatus.get())) {
            return ResponseEntity.status(409).body(Map.of(
                "error", "Une collecte est déjà en cours. Attendez qu'elle se termine.",
                "status", "RUNNING"
            ));
        }

        // Lire les paramètres de la requête
        int target      = params != null && params.containsKey("target")      ? ((Number) params.get("target")).intValue()      : 500;
        int maxPosts    = params != null && params.containsKey("maxPosts")    ? ((Number) params.get("maxPosts")).intValue()    : 200;
        int maxComments = params != null && params.containsKey("maxComments") ? ((Number) params.get("maxComments")).intValue() : 200;
        int sinceDays   = params != null && params.containsKey("sinceDays")   ? ((Number) params.get("sinceDays")).intValue()   : 0;
        String eservice = params != null && params.containsKey("eservice")   ? (String) params.get("eservice")                : "ALL";

        scrapeStatus.set("RUNNING");
        scrapeMessage.set("Démarrage de la collecte... (cible: " + target + " commentaires)");
        lastImportedCount = 0;

        final String latestCsv = SCRAPER_DIR + "/data/processed/latest_scrape.csv";
        final String eserviceFinal = eservice;

        executor.submit(() -> {
            try {
                scrapeMessage.set("Étape 1/2 : Collecte des commentaires Facebook en cours...");

                // Construire la commande Python avec les paramètres
                List<String> cmd = new ArrayList<>(Arrays.asList(
                    PYTHON_EXE.replace("/", "\\\\"),
                    "main.py",
                    "--target",       String.valueOf(target),
                    "--max",          String.valueOf(maxPosts),
                    "--max-comments", String.valueOf(maxComments)
                ));

                // Filtre de date : 0 = toute la période, >0 = N derniers jours
                if (sinceDays > 0) {
                    cmd.add("--since-days");
                    cmd.add(String.valueOf(sinceDays));
                }

                ProcessBuilder pb = new ProcessBuilder(cmd);
                pb.directory(new java.io.File(SCRAPER_DIR));
                pb.redirectErrorStream(true);

                // Hériter de l'environnement + ajouter le token Apify depuis le .env
                Map<String, String> env = pb.environment();
                java.io.File dotEnv = new java.io.File(SCRAPER_DIR + "/.env");
                if (dotEnv.exists()) {
                    try (java.io.BufferedReader r = new java.io.BufferedReader(new java.io.FileReader(dotEnv))) {
                        String l;
                        while ((l = r.readLine()) != null) {
                            if (l.trim().isEmpty() || l.startsWith("#")) continue;
                            int eq = l.indexOf('=');
                            if (eq > 0) env.put(l.substring(0, eq).trim(), l.substring(eq + 1).trim());
                        }
                    } catch (Exception ignore) {}
                }

                Process process = pb.start();
                currentProcess = process;

                // Lire la sortie en temps réel
                StringBuilder output = new StringBuilder();
                try (java.io.BufferedReader reader = new java.io.BufferedReader(
                        new java.io.InputStreamReader(process.getInputStream(), java.nio.charset.StandardCharsets.UTF_8))) {
                    String line;
                    while ((line = reader.readLine()) != null) {
                        output.append(line).append("\n");
                        // Mettre à jour le message avec la dernière ligne lisible
                        if (!line.isBlank()) {
                            scrapeMessage.set("[Scraper] " + line.trim());
                        }
                    }
                }

                // Attendre la fin (max 60 minutes)
                boolean finished = process.waitFor(60, java.util.concurrent.TimeUnit.MINUTES);
                if (!finished) {
                    process.destroyForcibly();
                    scrapeStatus.set("ERROR");
                    scrapeMessage.set("Erreur : le scraper a dépassé le délai de 60 minutes.");
                    return;
                }

                int exitCode = process.exitValue();
                if (exitCode != 0) {
                    scrapeStatus.set("ERROR");
                    scrapeMessage.set("Erreur : le scraper a échoué (code " + exitCode + "). Détail: " + output.toString().lines().reduce((a, b) -> b).orElse(""));
                    return;
                }

                // Étape 2 : Import
                java.io.File csvFile = new java.io.File(latestCsv);
                if (!csvFile.exists()) {
                    scrapeStatus.set("DONE");
                    scrapeMessage.set("Le scraper a terminé mais aucune donnée collectée. Vérifiez le token Apify et les cookies.");
                    return;
                }

                scrapeMessage.set("Étape 2/2 : Analyse des sentiments et import en base de données...");

                // Filtrer par e-service si spécifié
                int imported = nlpService.importFromCsvWithEservice(latestCsv, eserviceFinal);
                lastImportedCount = imported;

                scrapeStatus.set("DONE");
                scrapeMessage.set("✅ Collecte terminée ! " + imported + " nouvelles publications importées et analysées.");

            } catch (Exception e) {
                scrapeStatus.set("ERROR");
                scrapeMessage.set("Erreur inattendue : " + e.getMessage());
            }
        });

        return ResponseEntity.accepted().body(Map.of(
            "status", "RUNNING",
            "message", "Collecte démarrée en arrière-plan. Interrogez /api/scrape/status pour suivre la progression.",
            "params", Map.of("target", target, "maxPosts", maxPosts, "maxComments", maxComments, "eservice", eservice)
        ));
    }

    /**
     * Exporter les publications au format CSV.
     * Supporte period: 7D, 30D, 90D, ALL
     * Supporte dateDebut/dateFin pour période personnalisée (format: yyyy-MM-dd)
     */
    @GetMapping("/dashboard/export")
    public ResponseEntity<byte[]> exportCSV(
            @RequestParam(defaultValue = "ALL") String service,
            @RequestParam(defaultValue = "ALL") String period,
            @RequestParam(defaultValue = "ALL") String sentiment,
            @RequestParam(required = false) String dateDebut,
            @RequestParam(required = false) String dateFin) {

        java.time.LocalDateTime startDate = null;
        java.time.LocalDateTime endDate   = null;

        if ("7D".equalsIgnoreCase(period) || "7".equals(period)) {
            startDate = java.time.LocalDateTime.now().minusDays(7);
        } else if ("30D".equalsIgnoreCase(period) || "30".equals(period)) {
            startDate = java.time.LocalDateTime.now().minusDays(30);
        } else if ("90D".equalsIgnoreCase(period)) {
            startDate = java.time.LocalDateTime.now().minusDays(90);
        } else if (dateDebut != null && !dateDebut.isBlank()) {
            try {
                startDate = java.time.LocalDate.parse(dateDebut).atStartOfDay();
            } catch (Exception ignore) {}
        }
        if (dateFin != null && !dateFin.isBlank()) {
            try {
                endDate = java.time.LocalDate.parse(dateFin).atTime(23, 59, 59);
            } catch (Exception ignore) {}
        }

        List<bf.gov.minfonpub.sentiment.entity.Publication> pubs = publicationRepository.findWithFilters(service, startDate, sentiment);
        // Filtre de fin de date si spécifié
        if (endDate != null) {
            final java.time.LocalDateTime endDateFinal = endDate;
            pubs = pubs.stream()
                .filter(p -> p.getDatePublication() == null || !p.getDatePublication().isAfter(endDateFinal))
                .toList();
        }

        StringBuilder csvBuilder = new StringBuilder();
        // En-tête CSV
        csvBuilder.append("ID,Date Publication,Date Collecte,E-Service,Plateforme,Verbatim,Polarite,Score Confiance\n");

        for (var pub : pubs) {
            String id = String.valueOf(pub.getId());
            String datePub = pub.getDatePublication() != null ? pub.getDatePublication().toString() : "";
            String dateCol = pub.getDateCollecte() != null ? pub.getDateCollecte().toString() : "";
            String srv = pub.getEservice() != null ? pub.getEservice().getNomService() : "";
            String plat = pub.getPlateforme() != null ? pub.getPlateforme() : "";
            // Échapper les guillemets et sauts de ligne dans le texte brut
            String texte = pub.getContenuBrut() != null ? pub.getContenuBrut().replace("\"", "\"\"").replace("\n", " ").replace("\r", "") : "";
            
            String polarite = "";
            String score = "";
            if (pub.getAnalyseSentiment() != null) {
                polarite = pub.getAnalyseSentiment().getPolarite();
                score = String.valueOf(pub.getAnalyseSentiment().getScoreConfiance());
            }

            csvBuilder.append(String.format("%s,%s,%s,\"%s\",\"%s\",\"%s\",\"%s\",%s\n",
                    id, datePub, dateCol, srv, plat, texte, polarite, score));
        }

        byte[] csvBytes = csvBuilder.toString().getBytes(java.nio.charset.StandardCharsets.UTF_8);
        // Ajouter le BOM UTF-8 pour Excel
        byte[] csvWithBom = new byte[csvBytes.length + 3];
        csvWithBom[0] = (byte) 0xEF;
        csvWithBom[1] = (byte) 0xBB;
        csvWithBom[2] = (byte) 0xBF;
        System.arraycopy(csvBytes, 0, csvWithBom, 3, csvBytes.length);

        // Nom de fichier dynamique
        String fname = "export_sentiments_" + service.replace(" ","_") + "_" + sentiment;
        if (!"ALL".equalsIgnoreCase(period) && dateDebut == null) fname += "_" + period;
        else if (dateDebut != null) fname += "_" + dateDebut + "_au_" + (dateFin != null ? dateFin : "fin");
        fname += ".csv";

        org.springframework.http.HttpHeaders headers = new org.springframework.http.HttpHeaders();
        headers.set(org.springframework.http.HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=" + fname);
        headers.set(org.springframework.http.HttpHeaders.CONTENT_TYPE, "text/csv; charset=UTF-8");

        return ResponseEntity.ok()
                .headers(headers)
                .body(csvWithBom);
    }
}
