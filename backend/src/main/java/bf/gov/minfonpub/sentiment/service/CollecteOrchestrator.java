package bf.gov.minfonpub.sentiment.service;

import bf.gov.minfonpub.sentiment.entity.*;
import bf.gov.minfonpub.sentiment.repository.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.annotation.PreDestroy;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.context.event.EventListener;
import org.springframework.core.annotation.Order;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZonedDateTime;
import java.util.*;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Orchestrateur Phase 3 sans fichier d'état local :
 * pilote le cycle complet en base (collecte_job, post_collecte, source_collecte, regle_filtrage)
 * et coordonne les appels sans mémoire vers le collecteur Python (/collect/posts, /collect/comments, /collect/abort).
 */
@Slf4j
@Service
public class CollecteOrchestrator {

    private static final ObjectMapper OBJECT_MAPPER = new ObjectMapper();
    private static final int DEFAULT_DISCOVERY_RESULTS_LIMIT = 15;

    private final CollecteJobRepository collecteJobRepository;
    private final SourceCollecteRepository sourceCollecteRepository;
    private final RegleFiltrageRepository regleFiltrageRepository;
    private final PostCollecteRepository postCollecteRepository;
    private final ConfigurationRepository configurationRepository;
    private final EServiceRepository eServiceRepository;
    private final PublicationRepository publicationRepository;
    private final PostSelector postSelector;
    private final NlpIntegrationService nlpService;
    private final SseBroadcastService sseBroadcastService;
    private final ExecutorService executor;

    @Autowired(required = false)
    private ApplicationEventPublisher eventPublisher;

    private final ConcurrentHashMap<Long, AtomicBoolean> cancelFlags = new ConcurrentHashMap<>();

    public record TriggerRequest(String mode, LocalDateTime depuis, BigDecimal plafondUsd, String eservice) {}
    public record CollecteEndedEvent(Long jobId, String statut, boolean scheduleSuspended) {}

    @Autowired
    public CollecteOrchestrator(
            CollecteJobRepository collecteJobRepository,
            SourceCollecteRepository sourceCollecteRepository,
            RegleFiltrageRepository regleFiltrageRepository,
            PostCollecteRepository postCollecteRepository,
            ConfigurationRepository configurationRepository,
            EServiceRepository eServiceRepository,
            PublicationRepository publicationRepository,
            PostSelector postSelector,
            NlpIntegrationService nlpService,
            SseBroadcastService sseBroadcastService) {
        this(
            collecteJobRepository,
            sourceCollecteRepository,
            regleFiltrageRepository,
            postCollecteRepository,
            configurationRepository,
            eServiceRepository,
            publicationRepository,
            postSelector,
            nlpService,
            sseBroadcastService,
            Executors.newSingleThreadExecutor()
        );
    }

    public CollecteOrchestrator(
            CollecteJobRepository collecteJobRepository,
            SourceCollecteRepository sourceCollecteRepository,
            RegleFiltrageRepository regleFiltrageRepository,
            PostCollecteRepository postCollecteRepository,
            ConfigurationRepository configurationRepository,
            EServiceRepository eServiceRepository,
            PublicationRepository publicationRepository,
            PostSelector postSelector,
            NlpIntegrationService nlpService,
            SseBroadcastService sseBroadcastService,
            ExecutorService executor) {
        this.collecteJobRepository = collecteJobRepository;
        this.sourceCollecteRepository = sourceCollecteRepository;
        this.regleFiltrageRepository = regleFiltrageRepository;
        this.postCollecteRepository = postCollecteRepository;
        this.configurationRepository = configurationRepository;
        this.eServiceRepository = eServiceRepository;
        this.publicationRepository = publicationRepository;
        this.postSelector = postSelector;
        this.nlpService = nlpService;
        this.sseBroadcastService = sseBroadcastService;
        this.executor = executor;
    }

    /**
     * T6 : Au démarrage de Spring Boot, tout job resté EN_COURS passe à INTERROMPUE,
     * libérant immédiatement le verrou unique un_seul_job_en_cours.
     */
    @EventListener(ApplicationReadyEvent.class)
    @Order(1)
    public void recoverInterruptedJobs() {
        try {
            int recovered = collecteJobRepository.markInterruptedJobs(
                LocalDateTime.now(),
                "Collecte interrompue par le redémarrage du serveur."
            );
            if (recovered > 0) {
                log.warn("[Reprise au démarrage] {} job(s) EN_COURS passé(s) à INTERROMPUE.", recovered);
            }
        } catch (Exception e) {
            log.error("Erreur lors du nettoyage des jobs EN_COURS au démarrage : {}", e.getMessage());
        }
    }

    @PreDestroy
    public void shutdown() {
        executor.shutdownNow();
    }

    /**
     * Démarre une collecte asynchrone si aucun job EN_COURS n'existe (verrou applicatif + contrainte DB).
     */
    public Optional<CollecteJob> lancerCollecte(Map<String, Object> rawParams, String declencheur) {
        if (collecteJobRepository.findFirstByStatutOrderByDebutLeDesc("EN_COURS").isPresent()) {
            return Optional.empty();
        }

        TriggerRequest req = parseTriggerRequest(rawParams);
        EService eservice = resolveEService(req.eservice());

        CollecteJob job = new CollecteJob();
        job.setEservice(eservice);
        job.setMode(req.mode());
        job.setDeclencheur(declencheur != null ? declencheur : "MANUEL");
        job.setStatut("EN_COURS");
        job.setEtape("DECOUVERTE");
        job.setDebutLe(LocalDateTime.now());
        job.setMessage("Démarrage de la collecte (" + req.mode() + ")...");

        CollecteJob saved;
        try {
            saved = collecteJobRepository.saveAndFlush(job);
        } catch (DataIntegrityViolationException lockEx) {
            log.warn("Verrou un_seul_job_en_cours déclenché : collecte concurrente rejetée.");
            return Optional.empty();
        }

        cancelFlags.put(saved.getId(), new AtomicBoolean(false));
        broadcastStatus(saved, 5);
        executor.submit(() -> executeJob(saved, req));
        return Optional.of(saved);
    }

    /**
     * Exécute le workflow v2 complet d'un CollecteJob (exposé pour exécution synchrone en tests).
     */
    public void executeJob(CollecteJob job, TriggerRequest req) {
        AtomicBoolean cancelFlag = cancelFlags.computeIfAbsent(job.getId(), k -> new AtomicBoolean(false));
        LocalDateTime now = LocalDateTime.now();

        try {
            Configuration config = loadActiveConfig();
            LocalDateTime depuis = resolveDepuis(req, config, now);
            job.setDepuisUtilise(depuis);

            BigDecimal budgetMensuel = config.getBudgetMensuelUsd() != null ? config.getBudgetMensuelUsd() : BigDecimal.ZERO;
            LocalDateTime monthStart = LocalDate.now().withDayOfMonth(1).atStartOfDay();
            BigDecimal spentMonth = Optional.ofNullable(collecteJobRepository.sumCostSince(monthStart)).orElse(BigDecimal.ZERO);

            if (budgetMensuel.compareTo(BigDecimal.ZERO) > 0
                    && spentMonth.compareTo(budgetMensuel) >= 0) {
                failJob(job, "Budget mensuel épuisé (" + spentMonth + " $ / " + budgetMensuel + " $).");
                return;
            }

            BigDecimal plafondRun = req.plafondUsd() != null ? req.plafondUsd() : config.getBudgetParCollecteUsd();
            if (budgetMensuel.compareTo(BigDecimal.ZERO) > 0) {
                BigDecimal remainingMonth = budgetMensuel.subtract(spentMonth);
                if (plafondRun.compareTo(remainingMonth) > 0) {
                    plafondRun = remainingMonth.max(new BigDecimal("0.01"));
                }
            }

            List<SourceCollecte> activeSources = resolveActiveSources(req.eservice());
            if (activeSources.isEmpty()) {
                completeJob(job, "Aucune source active configurée.", 100);
                return;
            }

            // ── ÉTAPE 1 : DÉCOUVERTE ─────────────────────────────────────────────
            job.setEtape("DECOUVERTE");
            job.setMessage("Découverte des posts récents sur " + activeSources.size() + " source(s)...");
            collecteJobRepository.save(job);
            broadcastStatus(job, 10);

            List<Map<String, Object>> sourcePayload = activeSources.stream()
                .map(s -> Map.<String, Object>of("url", s.getUrl(), "type", s.getType(), "nom", s.getNom()))
                .toList();

            Map<String, Object> discoveryResp = nlpService.collectPostsRemote(
                sourcePayload,
                depuis.toLocalDate().toString(),
                DEFAULT_DISCOVERY_RESULTS_LIMIT,
                plafondRun.doubleValue()
            );

            appendRunCostAndId(job, discoveryResp);
            if (cancelFlag.get() || Boolean.TRUE.equals(discoveryResp.get("aborted"))) {
                cancelJob(job, "Collecte annulée pendant la phase de découverte.");
                return;
            }

            @SuppressWarnings("unchecked")
            List<Map<String, Object>> discoveredRaw = discoveryResp.get("posts") instanceof List<?> list
                ? (List<Map<String, Object>>) list
                : Collections.emptyList();

            List<RegleFiltrage> postRules = regleFiltrageRepository.findByPorteeAndActifTrue("POST");
            Map<String, Integer> observedCountsByUrl = new LinkedHashMap<>();
            Map<String, PostCollecte> postByUrl = new LinkedHashMap<>();
            Map<String, String> sourceUrlByPostUrl = new LinkedHashMap<>();

            for (Map<String, Object> rawPost : discoveredRaw) {
                String url = stringVal(rawPost.get("url"));
                if (url.isBlank() || postByUrl.containsKey(url)) continue;

                String text = stringVal(rawPost.get("text"));
                String sourceUrl = stringVal(rawPost.get("source_url"));
                if (sourceUrl.isBlank()) sourceUrl = stringVal(rawPost.get("page"));
                String extPostId = stringVal(rawPost.get("external_post_id"));
                int commentsCount = intVal(rawPost.get("comments_count"));
                LocalDateTime publieLe = parseDateTime(stringVal(rawPost.get("publie_le")));

                SourceCollecte matchedSource = matchSource(sourceUrl, url, activeSources);
                PostCollecte entity = upsertDiscoveredPost(url, extPostId, text, publieLe, commentsCount, matchedSource, postRules, now);

                observedCountsByUrl.put(url, commentsCount);
                postByUrl.put(url, entity);
                sourceUrlByPostUrl.put(url, matchedSource.getUrl());
            }
            job.setPostsVus(postByUrl.size());
            collecteJobRepository.save(job);

            // Mode INIT : étapes 0 à 2 uniquement — pose les compteurs de référence sans collecter de commentaires
            if ("INIT".equalsIgnoreCase(job.getMode())) {
                for (PostCollecte post : postByUrl.values()) {
                    if (!Boolean.TRUE.equals(post.getQualifie())) continue;
                    int cnt = observedCountsByUrl.getOrDefault(post.getUrl(), 0);
                    post.setCompteurFbDernier(cnt);
                    post.setDerniereVerifLe(now);
                    post.setProchaineVerifLe(now);
                    post.setIntervalleJours(1);
                    postCollecteRepository.save(post);
                }
                completeJob(job, "Initialisation terminée : " + postByUrl.size() + " post(s) référencé(s) sans collecte de commentaires.", 100);
                return;
            }

            // ── ÉTAPE 2 : SÉLECTION PAR DELTA ────────────────────────────────────
            job.setEtape("SELECTION");
            job.setMessage("Sélection des posts avec nouveaux commentaires...");
            collecteJobRepository.save(job);
            broadcastStatus(job, 30);

            Map<Long, PostCollecte> eligibleMap = new LinkedHashMap<>();
            for (PostCollecte p : postCollecteRepository.findEligibleForCheck(now)) {
                eligibleMap.put(p.getId(), p);
            }
            for (PostCollecte p : postByUrl.values()) {
                if (!Boolean.TRUE.equals(p.getQualifie()) || !Boolean.TRUE.equals(p.getActif())) {
                    continue;
                }
                int freshCount = observedCountsByUrl.getOrDefault(p.getUrl(), 0);
                int prevCount = p.getCompteurFbDernier() != null ? p.getCompteurFbDernier() : 0;
                boolean hasDelta = (freshCount - prevCount) >= Math.max(1, config.getDeltaMinimum());
                if (hasDelta || p.getProchaineVerifLe() == null || !p.getProchaineVerifLe().isAfter(now)) {
                    eligibleMap.putIfAbsent(p.getId(), p);
                }
            }

            List<PostSelector.TargetPost> targets = postSelector.selectTargets(
                new ArrayList<>(eligibleMap.values()),
                observedCountsByUrl,
                config.getDeltaMinimum(),
                config.getMaxPostsParCollecte(),
                true
            );

            // Backoff adaptatif pour les posts qualifiés vérifiés sans nouveau commentaire (delta == 0)
            Set<Long> selectedIds = new HashSet<>();
            for (PostSelector.TargetPost t : targets) {
                selectedIds.add(t.post().getId());
            }
            for (PostCollecte eligible : eligibleMap.values()) {
                if (selectedIds.contains(eligible.getId())) continue;
                Integer freshCount = observedCountsByUrl.get(eligible.getUrl());
                if (freshCount != null && freshCount.equals(eligible.getCompteurFbDernier())) {
                    int nextInterval = eligible.getDerniereVerifLe() == null ? 1
                        : Math.min(30, Math.max(1, eligible.getIntervalleJours()) * 2);
                    eligible.setIntervalleJours(nextInterval);
                    eligible.setDerniereVerifLe(now);
                    eligible.setProchaineVerifLe(now.plusDays(nextInterval));
                    postCollecteRepository.save(eligible);
                }
            }

            if (targets.isEmpty()) {
                long qualifiedDiscovered = postByUrl.values().stream()
                    .filter(p -> Boolean.TRUE.equals(p.getQualifie()))
                    .count();
                String emptyMsg = (!postByUrl.isEmpty() && qualifiedDiscovered == 0)
                    ? "Collecte terminée : " + postByUrl.size() + " post(s) inspecté(s), aucun post e-Concours qualifié."
                    : "Collecte terminée : aucun nouveau commentaire à collecter.";
                completeJob(job, emptyMsg, 100);
                return;
            }

            // ── ÉTAPE 3 : COLLECTE DES COMMENTAIRES ──────────────────────────────
            if (cancelFlag.get()) {
                cancelJob(job, "Collecte annulée avant interrogation des commentaires.");
                return;
            }

            job.setEtape("COMMENTAIRES");
            job.setPostsInterroges(targets.size());
            job.setMessage("Collecte des commentaires sur " + targets.size() + " post(s) cible(s)...");
            collecteJobRepository.save(job);
            broadcastStatus(job, 45);

            int resultsLimit = postSelector.computeResultsLimit(targets, config.getMaxCommentairesCollecte());
            double remainingBudget = Math.max(0.05d, plafondRun.subtract(job.getCoutUsd()).doubleValue());
            List<String> targetUrls = targets.stream().map(t -> t.post().getUrl()).toList();

            Map<String, Map<String, String>> postMeta = new LinkedHashMap<>();
            for (PostSelector.TargetPost target : targets) {
                PostCollecte p = target.post();
                String pageUrl = sourceUrlByPostUrl.getOrDefault(
                    p.getUrl(),
                    matchSource("", p.getUrl(), activeSources).getUrl()
                );
                postMeta.put(p.getUrl(), Map.of(
                    "page", pageUrl,
                    "date", p.getPublieLe() != null ? p.getPublieLe().toString() : ""
                ));
            }

            boolean useDateAddon = "HISTORIQUE".equalsIgnoreCase(job.getMode());
            Map<String, Object> commentsResp = nlpService.collectCommentsRemote(
                targetUrls,
                resultsLimit,
                resultsLimit,
                remainingBudget,
                useDateAddon ? depuis.toLocalDate().toString() : null,
                useDateAddon,
                postMeta
            );

            appendRunCostAndId(job, commentsResp);
            boolean commentsAborted = Boolean.TRUE.equals(commentsResp.get("aborted"));

            @SuppressWarnings("unchecked")
            List<Map<String, Object>> rawComments = commentsResp.get("comments") instanceof List<?> list
                ? (List<Map<String, Object>>) list
                : Collections.emptyList();

            job.setCommentairesRecus(rawComments.size());

            // ── ÉTAPE 4 : FILTRAGE QUALITÉ + DÉDOUBLONNAGE + ANALYSE NLP ─────────
            List<RegleFiltrage> commentRules = regleFiltrageRepository.findByPorteeAndActifTrue("COMMENTAIRE");
            PostSelector.FilterCommentsResult filtered = postSelector.filterComments(rawComments, commentRules);
            job.setRejetes(filtered.rejectedCount());
            try {
                job.setRejetsParMotif(OBJECT_MAPPER.writeValueAsString(filtered.rejectionsByReason()));
            } catch (Exception ignore) {}

            if (cancelFlag.get() || commentsAborted) {
                collecteJobRepository.save(job);
                cancelJob(job, "Collecte annulée pendant l'extraction des commentaires.");
                return;
            }

            job.setEtape("ANALYSE");
            job.setMessage("Analyse NLP et enregistrement de " + filtered.accepted().size() + " commentaire(s) retenus...");
            collecteJobRepository.save(job);
            broadcastStatus(job, 75);

            EService targetEservice = resolveEService(req.eservice());
            String eserviceName = targetEservice != null ? targetEservice.getNomService() : "e-Concours";
            NlpIntegrationService.ImportSummary summary = nlpService.importResultFromComments(
                filtered.accepted(),
                eserviceName,
                postByUrl,
                cancelFlag::get
            );

            job.setImportes(summary.importedCount());
            job.setDoublons(summary.duplicateCount());

            if (cancelFlag.get()) {
                collecteJobRepository.save(job);
                cancelJob(job, "Collecte annulée : " + summary.importedCount() + " publication(s) déjà importée(s) conservée(s).");
                return;
            }

            // ── ÉTAPE 5 : CLÔTURE & MISE À JOUR DES COMPTEURS POSTS ──────────────
            job.setEtape("ENREGISTREMENT");
            for (PostSelector.TargetPost target : targets) {
                PostCollecte p = target.post();
                int prev = p.getCompteurFbDernier() != null ? p.getCompteurFbDernier() : 0;
                int observed = target.observedCommentsCount();
                int nextInterval = (observed <= prev)
                    ? Math.min(30, Math.max(1, p.getIntervalleJours()) * 2)
                    : 1;
                p.setCompteurFbDernier(observed);
                p.setDerniereVerifLe(now);
                p.setProchaineVerifLe(now.plusDays(nextInterval));
                p.setIntervalleJours(nextInterval);
                postCollecteRepository.save(p);
            }

            String doneMsg;
            if (summary.importedCount() > 0) {
                doneMsg = "✅ Collecte terminée ! " + summary.importedCount() + " nouvelles publications importées (sur " + summary.totalChecked() + " retenues).";
            } else if (summary.totalChecked() > 0) {
                doneMsg = "✅ Collecte terminée ! Les " + summary.totalChecked() + " commentaires retenus sont déjà enregistrés (aucun doublon créé).";
            } else {
                doneMsg = "✅ Collecte terminée ! Aucun nouveau commentaire qualifié.";
            }
            completeJob(job, doneMsg, 100);

            sseBroadcastService.broadcast("data_updated", Map.of(
                "imported", summary.importedCount(),
                "totalScraped", summary.totalChecked(),
                "total", publicationRepository.count(),
                "status", "DONE",
                "message", doneMsg
            ));

        } catch (Exception e) {
            log.error("Erreur durant la collecte jobId={} : {}", job.getId(), e.getMessage(), e);
            failJob(job, "Erreur : " + e.getMessage());
        } finally {
            cancelFlags.remove(job.getId());
        }
    }

    /**
     * T5 : Annule le job EN_COURS et déclenche l'abort Apify réel côté collecteur Python.
     */
    public Map<String, Object> annulerCollecteCourante() {
        Optional<CollecteJob> activeOpt = collecteJobRepository.findFirstByStatutOrderByDebutLeDesc("EN_COURS");
        cancelFlags.values().forEach(flag -> flag.set(true));

        List<String> runIdsToAbort = new ArrayList<>();
        if (activeOpt.isPresent()) {
            CollecteJob job = activeOpt.get();
            if (job.getApifyRunIds() != null && !job.getApifyRunIds().isBlank()) {
                for (String rid : job.getApifyRunIds().split(",")) {
                    if (!rid.isBlank()) runIdsToAbort.add(rid.trim());
                }
            }
            job.setStatut("ANNULEE");
            job.setFinLe(LocalDateTime.now());
            job.setMessage("Collecte annulée par l'administrateur.");
            collecteJobRepository.save(job);
            sseBroadcastService.broadcast("scrape_status", Map.of(
                "jobId", job.getId(),
                "status", "IDLE",
                "statut", "ANNULEE",
                "message", job.getMessage(),
                "step", job.getMessage()
            ));
        }

        Map<String, Object> abortResp = nlpService.abortCollectRemote(runIdsToAbort);
        Object abortedRunIds = abortResp.getOrDefault("abortedRunIds", runIdsToAbort);
        return Map.of(
            "status", "CANCELLED",
            "abortedRunIds", abortedRunIds,
            "message", "Collecte et runs Apify annulés avec succès."
        );
    }

    /**
     * Retourne l'état du dernier job depuis PostgreSQL (format compatible Angular existant + métriques v2).
     */
    public Map<String, Object> getStatutCourant() {
        Optional<CollecteJob> latestOpt = collecteJobRepository.findFirstByStatutOrderByDebutLeDesc("EN_COURS")
            .or(collecteJobRepository::findTopByOrderByDebutLeDesc);

        Configuration config = loadActiveConfig();
        LocalDateTime monthStart = LocalDate.now().withDayOfMonth(1).atStartOfDay();
        BigDecimal budgetMois = Optional.ofNullable(collecteJobRepository.sumCostSince(monthStart)).orElse(BigDecimal.ZERO);
        boolean budgetEpuise = config.getBudgetMensuelUsd() != null
            && config.getBudgetMensuelUsd().compareTo(BigDecimal.ZERO) > 0
            && budgetMois.compareTo(config.getBudgetMensuelUsd()) >= 0;
        int echecsConsecutifs = config.getEchecsConsecutifs() != null ? config.getEchecsConsecutifs() : 0;
        boolean planificationSuspendue = echecsConsecutifs >= 3 && !Boolean.TRUE.equals(config.getActif());

        Map<String, Object> res = new LinkedHashMap<>();
        res.put("budgetMensuelUsd", config.getBudgetMensuelUsd());
        res.put("budgetConsommeMoisUsd", budgetMois);
        res.put("budgetEpuise", budgetEpuise);
        res.put("echecsConsecutifs", echecsConsecutifs);
        res.put("planificationSuspendue", planificationSuspendue);
        res.put("actif", Boolean.TRUE.equals(config.getActif()));
        res.put("expressionCron", config.getExpressionCron());
        res.put("derniereExecution", config.getDerniereExecution());

        Map<String, Long> postsRejetsParMotif = new LinkedHashMap<>();
        long postsRejetesTotal = 0L;
        for (Object[] row : postCollecteRepository.countRejectedPostsByReason()) {
            String motif = row[0] != null ? row[0].toString() : "Non qualifié";
            long count = row[1] instanceof Number n ? n.longValue() : 0L;
            if (count > 0) {
                postsRejetsParMotif.put(motif, count);
                postsRejetesTotal += count;
            }
        }
        res.put("postsQualifiesActifs", postCollecteRepository.countByQualifieTrueAndActifTrue());
        res.put("postsRejetesTotal", postsRejetesTotal);
        res.put("postsRejetsParMotif", postsRejetsParMotif);

        if (latestOpt.isEmpty()) {
            res.put("status", "IDLE");
            res.put("statut", "IDLE");
            res.put("message", "En attente.");
            res.put("lastImported", 0);
            res.put("progress", 0);
            res.put("collected", 0);
            res.put("target", 0);
            res.put("step", "");
            return res;
        }

        CollecteJob job = latestOpt.get();
        String legacyStatus = switch (job.getStatut()) {
            case "EN_COURS" -> "RUNNING";
            case "TERMINEE" -> "DONE";
            case "ECHEC" -> "ERROR";
            default -> "IDLE";
        };
        int progress = switch (job.getStatut()) {
            case "TERMINEE" -> 100;
            case "EN_COURS" -> switch (Optional.ofNullable(job.getEtape()).orElse("")) {
                case "DECOUVERTE" -> 15;
                case "SELECTION" -> 30;
                case "COMMENTAIRES" -> 50;
                case "ANALYSE" -> 80;
                case "ENREGISTREMENT" -> 95;
                default -> 5;
            };
            default -> 0;
        };

        res.put("jobId", job.getId());
        res.put("mode", job.getMode());
        res.put("declencheur", job.getDeclencheur());
        res.put("statut", job.getStatut());
        res.put("status", legacyStatus);
        res.put("etape", job.getEtape());
        res.put("message", job.getMessage() != null ? job.getMessage() : "");
        res.put("step", job.getMessage() != null ? job.getMessage() : "");
        res.put("progress", progress);
        res.put("collected", job.getCommentairesRecus());
        res.put("target", config.getMaxCommentairesCollecte());
        res.put("lastImported", job.getImportes());
        res.put("postsVus", job.getPostsVus());
        res.put("postsInterroges", job.getPostsInterroges());
        res.put("commentairesRecus", job.getCommentairesRecus());
        res.put("rejetes", job.getRejetes());
        res.put("rejetsParMotif", job.getRejetsParMotif());
        res.put("doublons", job.getDoublons());
        res.put("importes", job.getImportes());
        res.put("coutUsd", job.getCoutUsd());
        res.put("apifyRunIds", job.getApifyRunIds());
        res.put("debutLe", job.getDebutLe());
        res.put("finLe", job.getFinLe());
        return res;
    }

    private PostCollecte upsertDiscoveredPost(
            String url,
            String extPostId,
            String text,
            LocalDateTime publieLe,
            int commentsCount,
            SourceCollecte source,
            List<RegleFiltrage> postRules,
            LocalDateTime now) {
        Optional<PostCollecte> existingOpt = postCollecteRepository.findByUrl(url);
        if (existingOpt.isPresent()) {
            PostCollecte existing = existingOpt.get();
            if (existing.getPublieLe() == null && publieLe != null) {
                existing.setPublieLe(publieLe);
            }
            if (existing.getCompteurFbDernier() != null && commentsCount < existing.getCompteurFbDernier()) {
                existing.setCompteurFbDernier(commentsCount);
            }
            return postCollecteRepository.save(existing);
        }

        PostSelector.QualificationResult qual = postSelector.evaluatePostQualification(text, postRules);
        PostCollecte created = new PostCollecte();
        created.setSource(source);
        created.setExternalPostId(extPostId.length() > 150 ? extPostId.substring(0, 150) : extPostId);
        created.setUrl(url);
        created.setPublieLe(publieLe);
        created.setQualifie(qual.qualifie());
        created.setMotifRejet(qual.motifRejet());
        created.setCompteurFbDernier(0);
        created.setIntervalleJours(1);
        created.setProchaineVerifLe(now);
        created.setActif(true);
        return postCollecteRepository.save(created);
    }

    private List<SourceCollecte> resolveActiveSources(String eserviceName) {
        boolean groupsEnabled = "true".equalsIgnoreCase(System.getenv("ENABLE_FACEBOOK_GROUPS"));
        return sourceCollecteRepository.findByActifTrue().stream()
            .filter(s -> groupsEnabled || !"GROUPE".equalsIgnoreCase(s.getType()))
            .filter(s -> eserviceName == null || "ALL".equalsIgnoreCase(eserviceName)
                || s.getEservice() == null
                || eserviceName.equalsIgnoreCase(s.getEservice().getNomService()))
            .toList();
    }

    private SourceCollecte matchSource(String sourceUrl, String postUrl, List<SourceCollecte> activeSources) {
        String normSource = sourceUrl.replaceAll("/+$", "").toLowerCase(Locale.ROOT);
        String normPost = postUrl.toLowerCase(Locale.ROOT);
        for (SourceCollecte src : activeSources) {
            String srcNorm = src.getUrl().replaceAll("/+$", "").toLowerCase(Locale.ROOT);
            if (!normSource.isBlank() && (normSource.equals(srcNorm) || normSource.contains(srcNorm) || srcNorm.contains(normSource))) {
                return src;
            }
            if (srcNorm.contains("agreburkina") && normPost.contains("agreburkina")) {
                return src;
            }
            if (srcNorm.contains("fonctionpublique") && normPost.contains("fonctionpublique")) {
                return src;
            }
        }
        return activeSources.get(0);
    }

    private void appendRunCostAndId(CollecteJob job, Map<String, Object> resp) {
        if (resp == null || resp.isEmpty()) return;
        String runId = stringVal(resp.get("run_id"));
        if (!runId.isBlank()) {
            String current = job.getApifyRunIds();
            job.setApifyRunIds((current == null || current.isBlank()) ? runId : current + "," + runId);
        }
        if (resp.get("usage_total_usd") instanceof Number cost) {
            BigDecimal add = BigDecimal.valueOf(cost.doubleValue()).setScale(4, RoundingMode.HALF_UP);
            job.setCoutUsd(job.getCoutUsd().add(add).setScale(4, RoundingMode.HALF_UP));
        }
    }

    private void completeJob(CollecteJob job, String message, int progress) {
        finishJob(job, "TERMINEE", "DONE", message, progress);
    }

    private void cancelJob(CollecteJob job, String message) {
        finishJob(job, "ANNULEE", "IDLE", message, 0);
    }

    private void failJob(CollecteJob job, String errorMsg) {
        finishJob(job, "ECHEC", "ERROR", errorMsg, 0);
    }

    private void finishJob(CollecteJob job, String statut, String legacyStatus, String message, int progress) {
        job.setStatut(statut);
        job.setFinLe(LocalDateTime.now());
        job.setMessage(message);
        collecteJobRepository.save(job);
        boolean suspended = updateConfigurationOutcome(statut);
        sseBroadcastService.broadcast("scrape_status", buildSsePayload(job, legacyStatus, message, progress));
        if (eventPublisher != null) {
            eventPublisher.publishEvent(new CollecteEndedEvent(job.getId(), statut, suspended));
        }
    }

    private boolean updateConfigurationOutcome(String statut) {
        Configuration config = loadActiveConfig();
        if (config.getId() == null) {
            return false;
        }
        if ("TERMINEE".equals(statut)) {
            config.setDerniereExecution(LocalDateTime.now());
            config.setEchecsConsecutifs(0);
            configurationRepository.save(config);
            return false;
        }
        if ("ECHEC".equals(statut)) {
            int fails = (config.getEchecsConsecutifs() != null ? config.getEchecsConsecutifs() : 0) + 1;
            config.setEchecsConsecutifs(fails);
            boolean shouldSuspend = fails >= 3 && Boolean.TRUE.equals(config.getActif());
            if (shouldSuspend) {
                config.setActif(false);
                log.warn("[Garde-fou cron] {} échecs consécutifs atteints : planification automatique suspendue.", fails);
            }
            configurationRepository.save(config);
            if (shouldSuspend) {
                sseBroadcastService.broadcast("schedule_suspended", Map.of(
                    "echecsConsecutifs", fails,
                    "planificationSuspendue", true,
                    "message", "Planification automatique suspendue après " + fails + " échecs consécutifs."
                ));
            }
            return shouldSuspend;
        }
        return false;
    }

    private void broadcastStatus(CollecteJob job, int progress) {
        String msg = job.getMessage() != null ? job.getMessage() : "";
        sseBroadcastService.broadcast("scrape_status", buildSsePayload(job, "RUNNING", msg, progress));
    }

    private static Map<String, Object> buildSsePayload(CollecteJob job, String legacyStatus, String message, int progress) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("jobId", job.getId());
        payload.put("status", legacyStatus);
        payload.put("statut", job.getStatut());
        payload.put("etape", job.getEtape() != null ? job.getEtape() : "");
        payload.put("progress", progress);
        payload.put("collected", job.getCommentairesRecus());
        payload.put("postsVus", job.getPostsVus());
        payload.put("postsInterroges", job.getPostsInterroges());
        payload.put("importes", job.getImportes());
        payload.put("doublons", job.getDoublons());
        payload.put("rejetes", job.getRejetes());
        payload.put("coutUsd", job.getCoutUsd());
        payload.put("step", message != null ? message : "");
        payload.put("message", message != null ? message : "");
        return payload;
    }

    private Configuration loadActiveConfig() {
        List<Configuration> all = configurationRepository.findAll();
        return all.isEmpty() ? new Configuration() : all.get(0);
    }

    private EService resolveEService(String eserviceName) {
        String target = (eserviceName != null && !eserviceName.isBlank() && !"ALL".equalsIgnoreCase(eserviceName))
            ? eserviceName : "e-Concours";
        return eServiceRepository.findByNomService(target)
            .orElseGet(() -> {
                List<EService> all = eServiceRepository.findAll();
                return all.isEmpty() ? null : all.get(0);
            });
    }

    private LocalDateTime resolveDepuis(TriggerRequest req, Configuration config, LocalDateTime now) {
        if ("HISTORIQUE".equalsIgnoreCase(req.mode()) && req.depuis() != null) {
            return req.depuis();
        }
        // Pour INIT et INCREMENTAL, la découverte couvre toujours la fenêtre glissante (fenetrePostsJours)
        // afin de rafraîchir compteur_fb_dernier sur les posts récents encore actifs et détecter les deltas.
        int windowDays = Math.max(1, config.getFenetrePostsJours());
        return now.minusDays(windowDays);
    }

    private TriggerRequest parseTriggerRequest(Map<String, Object> raw) {
        if (raw == null) {
            return new TriggerRequest("INCREMENTAL", null, null, "ALL");
        }
        String mode = raw.get("mode") instanceof String m && !m.isBlank()
            ? m.trim().toUpperCase(Locale.ROOT)
            : "INCREMENTAL";
        if (!Set.of("INCREMENTAL", "HISTORIQUE", "INIT").contains(mode)) {
            mode = "INCREMENTAL";
        }
        LocalDateTime depuis = raw.get("depuis") instanceof String d ? parseDateTime(d) : null;
        BigDecimal plafond = raw.get("plafondUsd") instanceof Number n
            ? BigDecimal.valueOf(n.doubleValue()).setScale(2, RoundingMode.HALF_UP)
            : null;
        String eservice = raw.get("eservice") instanceof String e && !e.isBlank() ? e : "ALL";
        return new TriggerRequest(mode, depuis, plafond, eservice);
    }

    private static LocalDateTime parseDateTime(String raw) {
        if (raw == null || raw.isBlank()) return null;
        try {
            if (raw.endsWith("Z") || raw.contains("+")) {
                return ZonedDateTime.parse(raw).toLocalDateTime();
            }
            if (raw.length() == 10) {
                return LocalDate.parse(raw).atStartOfDay();
            }
            if (raw.length() >= 19) {
                return LocalDateTime.parse(raw.substring(0, 19).replace(" ", "T"));
            }
        } catch (Exception ignore) {}
        return null;
    }

    private static String stringVal(Object v) {
        return v instanceof String s ? s.trim() : "";
    }

    private static int intVal(Object v) {
        if (v instanceof Number n) return n.intValue();
        if (v instanceof String s) {
            try { return Integer.parseInt(s.trim()); } catch (Exception ignore) {}
        }
        return 0;
    }
}
