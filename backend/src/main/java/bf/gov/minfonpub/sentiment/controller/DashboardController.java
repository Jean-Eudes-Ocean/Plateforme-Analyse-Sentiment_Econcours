package bf.gov.minfonpub.sentiment.controller;

import bf.gov.minfonpub.sentiment.repository.CollecteJobRepository;
import bf.gov.minfonpub.sentiment.repository.EServiceRepository;
import bf.gov.minfonpub.sentiment.repository.PublicationRepository;
import bf.gov.minfonpub.sentiment.service.NlpIntegrationService;
import bf.gov.minfonpub.sentiment.service.SseBroadcastService;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;
import java.util.*;

@RestController
@RequestMapping("/api")
@RequiredArgsConstructor
@CrossOrigin(origins = {"http://localhost:4200", "http://localhost", "http://localhost:80", "http://127.0.0.1:4200", "http://127.0.0.1", "http://127.0.0.1:80"})
public class DashboardController {

    private final PublicationRepository publicationRepository;
    private final EServiceRepository eServiceRepository;
    private final CollecteJobRepository collecteJobRepository;
    private final NlpIntegrationService nlpService;
    private final SseBroadcastService sseBroadcastService;

    @Value("${scraper.dir}")
    private String SCRAPER_DIR;

    /**
     * Flux d'événements temps réel SSE (Server-Sent Events) pour le Dashboard et l'Admin.
     */
    @GetMapping(value = "/stream/events", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter streamEvents() {
        String currentStatus = collecteJobRepository.findFirstByStatutOrderByDebutLeDesc("EN_COURS")
            .isPresent() ? "RUNNING" : "IDLE";
        return sseBroadcastService.register(publicationRepository.count(), currentStatus);
    }

    private void broadcastSseEvent(String eventName, Object data) {
        sseBroadcastService.broadcast(eventName, data);
    }

    /**
     * KPI globaux : nombre total d'avis, statut de l'IA, etc.
     */
    @GetMapping("/stats")
    public ResponseEntity<Map<String, Object>> getStats() {
        Map<String, Object> stats = new LinkedHashMap<>();
        stats.put("totalPublications", publicationRepository.count());
        stats.put("totalAnalyses", publicationRepository.countByAnalyseSentimentIsNotNull());
        stats.put("nlpServiceUp", nlpService.isNlpServiceAvailable());
        stats.put("lastUpdated", resolveLastUpdatedTimestamp());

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

        // Répartition par source (plateforme normalisée)
        List<Object[]> sourceCounts = publicationRepository.countByPlateforme();
        Map<String, Long> volumeBySource = new LinkedHashMap<>();
        for (Object[] row : sourceCounts) {
            String rawPlatform = (String) row[0];
            String cleanPlatform = NlpIntegrationService.normalizePlatform(rawPlatform, rawPlatform);
            long count = ((Number) row[1]).longValue();
            volumeBySource.put(cleanPlatform, volumeBySource.getOrDefault(cleanPlatform, 0L) + count);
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

        // Causes d'insatisfaction (aspects négatifs détectés par l'IA)
        List<Object[]> negativeAspects = publicationRepository.countNegativeAspects();
        List<Map<String, Object>> causesList = new ArrayList<>();
        long totalNeg = sentimentGlobal.getOrDefault("NEGATIF", 0L);
        for (Object[] row : negativeAspects) {
            String sujet = (String) row[0];
            long count = ((Number) row[1]).longValue();
            Map<String, Object> c = new LinkedHashMap<>();
            c.put("sujet", sujet);
            c.put("label", formatAspectLabel(sujet));
            c.put("count", count);
            c.put("percentage", totalNeg > 0 ? Math.round((count * 100.0) / totalNeg) : 0);
            causesList.add(c);
        }
        stats.put("causesInsatisfaction", causesList);

        return ResponseEntity.ok(stats);
    }

    private java.time.LocalDateTime resolveLastUpdatedTimestamp() {
        return collecteJobRepository.findFirstByStatutOrderByDebutLeDesc("TERMINEE")
            .map(job -> job.getFinLe() != null ? job.getFinLe() : job.getDebutLe())
            .orElseGet(() -> {
                List<bf.gov.minfonpub.sentiment.entity.Publication> top =
                    publicationRepository.findAllByOrderByDateCollecteDesc(PageRequest.of(0, 1)).getContent();
                return top.isEmpty() ? null : top.get(0).getDateCollecte();
            });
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
     * Analyse des causes d'insatisfaction (aspect-based sentiment mining).
     */
    @GetMapping("/stats/causes")
    public ResponseEntity<List<Map<String, Object>>> getCausesStats() {
        List<Object[]> negativeAspects = publicationRepository.countNegativeAspects();
        long totalNeg = 0;
        for (Object[] r : negativeAspects) {
            totalNeg += ((Number) r[1]).longValue();
        }
        List<Map<String, Object>> result = new ArrayList<>();
        for (Object[] row : negativeAspects) {
            String sujet = (String) row[0];
            long count = ((Number) row[1]).longValue();
            Map<String, Object> entry = new LinkedHashMap<>();
            entry.put("sujet", sujet);
            entry.put("label", formatAspectLabel(sujet));
            entry.put("count", count);
            entry.put("percentage", totalNeg > 0 ? Math.round((count * 100.0) / totalNeg) : 0);
            result.add(entry);
        }
        return ResponseEntity.ok(result);
    }

    private String formatAspectLabel(String code) {
        if (code == null) return "Général";
        return switch (code) {
            case "PAIEMENT" -> "Paiement Mobile (Orange/Moov 792F)";
            case "RECEPISSE" -> "Récépissé & Téléchargement";
            case "SERVEUR_PERF" -> "Lenteur / Crash Serveur";
            case "DOSSIER_CRITERES" -> "Critères & Validation Dossiers";
            case "INFORMATION_DATES" -> "Dates & Communiqués Officiels";
            default -> "Général / Autre";
        };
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
            entry.put("externalId", pub.getExternalId());
            entry.put("contenu", pub.getContenuBrut().substring(0, Math.min(200, pub.getContenuBrut().length())));
            entry.put("plateforme", pub.getPlateforme());
            entry.put("auteur", pub.getAuteur() != null ? pub.getAuteur() : "Anonyme");
            entry.put("likes", pub.getLikes() != null ? pub.getLikes() : 0);
            entry.put("urlOrigine", pub.getUrlOrigine() != null ? pub.getUrlOrigine() : "");
            entry.put("service", pub.getEservice().getNomService());
            entry.put("dateCollecte", pub.getDateCollecte());
            entry.put("datePublication", pub.getDatePublication());
            // Badge NOUVEAU : vrai si importé il y a moins de 15 minutes
            boolean isNew = pub.getDateCollecte() != null && pub.getDateCollecte().isAfter(newThreshold);
            entry.put("isNew", isNew);
            if (pub.getAnalyseSentiment() != null) {
                entry.put("polarite", pub.getAnalyseSentiment().getPolarite());
                entry.put("scoreConfiance", pub.getAnalyseSentiment().getScoreConfiance());
                entry.put("sujet", pub.getAnalyseSentiment().getSujet() != null ? pub.getAnalyseSentiment().getSujet() : "GENERAL");
            } else {
                entry.put("polarite", "N/A");
                entry.put("scoreConfiance", 0);
                entry.put("sujet", "GENERAL");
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
     * Exporter les dernières publications collectées depuis PostgreSQL dans le format
     * du corpus d'entraînement (Corpus_note_final.csv) avec la colonne sentiment vide.
     * Encodage : Windows-1252 (cp1252) pour compatibilité avec Excel.
     */
    @GetMapping("/export/annotation")
    public ResponseEntity<byte[]> exportForAnnotation() {
        java.io.StringWriter sw = new java.io.StringWriter();
        sw.write("text;sentiment;id;source;page;post_url;post_date;keyword;author;date;likes;replies_count;is_reply;scraped_at\n");

        List<bf.gov.minfonpub.sentiment.entity.Publication> recent =
            publicationRepository.findAllByOrderByDateCollecteDesc(PageRequest.of(0, 500)).getContent();
        if (recent.isEmpty()) {
            return ResponseEntity.status(404).build();
        }

        java.util.function.Function<String, String> sanitize =
            v -> v != null ? v.replace(";", ",").replace("\r", " ").replace("\n", " ").trim() : "";

        for (var pub : recent) {
            String text = sanitize.apply(pub.getContenuBrut());
            if (text.length() < 5) continue;
            sw.write(text + ";"
                + ";" // sentiment vide à annoter
                + sanitize.apply(pub.getExternalId()) + ";"
                + "facebook_page_comment;"
                + sanitize.apply(pub.getPlateforme()) + ";"
                + sanitize.apply(pub.getUrlOrigine()) + ";"
                + ";"
                + "econcours;"
                + sanitize.apply(pub.getAuteur()) + ";"
                + (pub.getDatePublication() != null ? pub.getDatePublication().toString() : "") + ";"
                + (pub.getLikes() != null ? pub.getLikes() : 0) + ";"
                + (pub.getRepliesCount() != null ? pub.getRepliesCount() : 0) + ";"
                + Boolean.TRUE.equals(pub.getIsReply()) + ";"
                + (pub.getDateCollecte() != null ? pub.getDateCollecte().toString() : "") + "\n");
        }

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
        String defaultCsvPath = SCRAPER_DIR + "/data/processed/latest_scrape.csv";
        String csvPath = body.getOrDefault("csvPath", defaultCsvPath);
        int count = nlpService.importFromCsv(csvPath);
        broadcastSseEvent("data_updated", Map.of("imported", count, "total", publicationRepository.count()));
        return ResponseEntity.ok(Map.of("imported", count, "message", count + " publications importées avec succès"));
    }

    /**
     * Importer directement le corpus annoté (corpus_note.csv) — pour démo et test.
     */
    @PostMapping("/scrape/import-corpus")
    public ResponseEntity<Map<String, Object>> importCorpus() {
        String corpusPath = SCRAPER_DIR + "/data/processed/corpus_note.csv";
        java.io.File f = new java.io.File(corpusPath);
        if (!f.exists()) {
            return ResponseEntity.status(404).body(Map.of("error", "Fichier corpus_note.csv introuvable."));
        }
        int count = nlpService.importFromCsv(corpusPath);
        broadcastSseEvent("data_updated", Map.of("imported", count, "total", publicationRepository.count()));
        return ResponseEntity.ok(Map.of(
            "imported", count,
            "message", count + " commentaires du corpus importés et analysés."
        ));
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
        csvBuilder.append("ID,Date Publication,Date Collecte,E-Service,Plateforme,Verbatim,Polarite,Score Confiance,Sujet Detecte\n");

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
            String sujet = "GENERAL";
            if (pub.getAnalyseSentiment() != null) {
                polarite = pub.getAnalyseSentiment().getPolarite();
                score = String.valueOf(pub.getAnalyseSentiment().getScoreConfiance());
                if (pub.getAnalyseSentiment().getSujet() != null) {
                    sujet = pub.getAnalyseSentiment().getSujet();
                }
            }

            csvBuilder.append(String.format("%s,%s,%s,\"%s\",\"%s\",\"%s\",\"%s\",%s,\"%s\"\n",
                    id, datePub, dateCol, srv, plat, texte, polarite, score, sujet));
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
