package bf.gov.minfonpub.sentiment.service;

import bf.gov.minfonpub.sentiment.entity.Configuration;
import bf.gov.minfonpub.sentiment.repository.ConfigurationRepository;
import jakarta.annotation.PreDestroy;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.core.annotation.Order;
import org.springframework.scheduling.TaskScheduler;
import org.springframework.scheduling.concurrent.ThreadPoolTaskScheduler;
import org.springframework.scheduling.support.CronExpression;
import org.springframework.scheduling.support.CronTrigger;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.util.*;
import java.util.concurrent.ScheduledFuture;

/**
 * Planificateur dynamique sans redémarrage (Phase 4) :
 * - Convertit les expressions cron Unix 5 champs vers Spring 6 champs (seconde en tête).
 * - Planifie en fuseau Africa/Ouagadougou.
 * - Recalcule et replanifie immédiatement lors d'une mise à jour en base (T7).
 * - Suspend automatiquement la planification après 3 échecs consécutifs.
 */
@Slf4j
@Service
public class CollecteScheduler {

    public static final ZoneId OUAGA_ZONE = ZoneId.of("Africa/Ouagadougou");

    public static final List<Map<String, Object>> SCHEDULE_PRESETS = List.of(
        Map.of("label", "Toutes les 6 heures", "cron", "0 */6 * * *", "recommended", false),
        Map.of("label", "Chaque jour à 02:00", "cron", "0 2 * * *", "recommended", true),
        Map.of("label", "Chaque lundi à 02:00", "cron", "0 2 * * 1", "recommended", false),
        Map.of("label", "Chaque vendredi à minuit", "cron", "0 0 * * 5", "recommended", false)
    );

    private final ConfigurationRepository configurationRepository;
    private final CollecteOrchestrator orchestrator;
    private final TaskScheduler taskScheduler;
    private final ThreadPoolTaskScheduler ownedScheduler;
    private final Object scheduleLock = new Object();

    private ScheduledFuture<?> scheduledFuture;
    private String activeUnixOrSpringCron;

    @Autowired
    public CollecteScheduler(
            ConfigurationRepository configurationRepository,
            CollecteOrchestrator orchestrator) {
        this.configurationRepository = configurationRepository;
        this.orchestrator = orchestrator;
        ThreadPoolTaskScheduler pool = new ThreadPoolTaskScheduler();
        pool.setPoolSize(1);
        pool.setThreadNamePrefix("collecte-cron-");
        pool.initialize();
        this.ownedScheduler = pool;
        this.taskScheduler = pool;
    }

    public CollecteScheduler(
            ConfigurationRepository configurationRepository,
            CollecteOrchestrator orchestrator,
            TaskScheduler customScheduler) {
        this.configurationRepository = configurationRepository;
        this.orchestrator = orchestrator;
        this.ownedScheduler = null;
        this.taskScheduler = customScheduler;
    }

    /**
     * Convertit un cron Unix à 5 champs ("0 2 * * *") en cron Spring à 6 champs ("0 0 2 * * *")
     * ou valide directement un cron à 6 champs.
     */
    public static String toSpringCronExpression(String rawCron) {
        if (rawCron == null || rawCron.isBlank()) {
            throw new IllegalArgumentException("Expression cron manquante.");
        }
        String normalized = rawCron.trim().replaceAll("\\s+", " ");
        String[] parts = normalized.split(" ");
        String springCron;
        if (parts.length == 5) {
            springCron = "0 " + normalized;
        } else if (parts.length == 6) {
            springCron = normalized;
        } else {
            throw new IllegalArgumentException(
                "Expression cron invalide : 5 champs Unix attendus (ex. '0 2 * * *')."
            );
        }

        if (!CronExpression.isValidExpression(springCron)) {
            throw new IllegalArgumentException("Expression cron invalide : '" + rawCron + "'");
        }
        return springCron;
    }

    /**
     * Valide et normalise une expression cron soumise depuis l'API.
     */
    public static String validateAndNormalizeCron(String rawCron) {
        toSpringCronExpression(rawCron);
        return rawCron.trim().replaceAll("\\s+", " ");
    }

    public static Optional<LocalDateTime> computeNextExecution(String rawCron, ZonedDateTime referenceTime) {
        String springCron = toSpringCronExpression(rawCron);
        CronExpression parsed = CronExpression.parse(springCron);
        ZonedDateTime next = parsed.next(referenceTime.withZoneSameInstant(OUAGA_ZONE));
        return Optional.ofNullable(next).map(ZonedDateTime::toLocalDateTime);
    }

    @EventListener(ApplicationReadyEvent.class)
    @Order(2)
    public void initScheduleOnStartup() {
        try {
            reprogrammerDepuisBase();
        } catch (Exception e) {
            log.error("[Planification] Erreur d'initialisation au démarrage : {}", e.getMessage());
        }
    }

    @PreDestroy
    public void shutdown() {
        suspendrePlanification();
        if (ownedScheduler != null) {
            ownedScheduler.shutdown();
        }
    }

    public Optional<LocalDateTime> reprogrammerDepuisBase() {
        List<Configuration> all = configurationRepository.findAll();
        Configuration config = all.isEmpty() ? null : all.get(0);
        return reprogrammer(config);
    }

    /**
     * Annule l'éventuelle tâche précédente et replanifie immédiatement sans redémarrage (T7).
     */
    public Optional<LocalDateTime> reprogrammer(Configuration config) {
        synchronized (scheduleLock) {
            if (scheduledFuture != null) {
                scheduledFuture.cancel(false);
                scheduledFuture = null;
            }
            activeUnixOrSpringCron = null;

            if (config == null || !Boolean.TRUE.equals(config.getActif())) {
                log.info("[Planification] Collecte automatique inactive ou désactivée.");
                return Optional.empty();
            }

            int fails = config.getEchecsConsecutifs() != null ? config.getEchecsConsecutifs() : 0;
            if (fails >= 3) {
                log.warn("[Planification] Suspendue ({} échecs consécutifs).", fails);
                return Optional.empty();
            }

            String springCron = toSpringCronExpression(config.getExpressionCron());
            Optional<LocalDateTime> nextRun = computeNextExecution(springCron, ZonedDateTime.now(OUAGA_ZONE));
            CronTrigger trigger = new CronTrigger(springCron, OUAGA_ZONE);
            scheduledFuture = taskScheduler.schedule(this::lancerCollectePlanifiee, trigger);
            activeUnixOrSpringCron = config.getExpressionCron();
            log.info(
                "[Planification] Cron '{}' ({}) actif (Africa/Ouagadougou). Prochain passage : {}",
                config.getExpressionCron(),
                springCron,
                nextRun.orElse(null)
            );
            return nextRun;
        }
    }

    public void suspendrePlanification() {
        synchronized (scheduleLock) {
            if (scheduledFuture != null) {
                scheduledFuture.cancel(false);
                scheduledFuture = null;
            }
            activeUnixOrSpringCron = null;
        }
    }

    public LocalDateTime getProchaineExecution() {
        synchronized (scheduleLock) {
            if (scheduledFuture == null || scheduledFuture.isCancelled() || activeUnixOrSpringCron == null) {
                return null;
            }
            try {
                return computeNextExecution(activeUnixOrSpringCron, ZonedDateTime.now(OUAGA_ZONE)).orElse(null);
            } catch (Exception e) {
                return null;
            }
        }
    }

    public boolean isPlanificationActive() {
        synchronized (scheduleLock) {
            return scheduledFuture != null && !scheduledFuture.isCancelled();
        }
    }

    public void lancerCollectePlanifiee() {
        List<Configuration> all = configurationRepository.findAll();
        Configuration config = all.isEmpty() ? null : all.get(0);
        if (config == null || !Boolean.TRUE.equals(config.getActif())) {
            suspendrePlanification();
            return;
        }
        int fails = config.getEchecsConsecutifs() != null ? config.getEchecsConsecutifs() : 0;
        if (fails >= 3) {
            log.warn("[Planification] Passage ignoré : {} échecs consécutifs atteints.", fails);
            suspendrePlanification();
            return;
        }

        String eserviceName = config.getEservice() != null ? config.getEservice().getNomService() : "ALL";
        log.info("[Planification CRON] Lancement collecte automatique (mode INCREMENTAL, eservice={}).", eserviceName);
        orchestrator.lancerCollecte(Map.of("mode", "INCREMENTAL", "eservice", eserviceName), "CRON");
    }

    @EventListener
    public void onCollecteEnded(CollecteOrchestrator.CollecteEndedEvent event) {
        if (event != null && event.scheduleSuspended()) {
            log.warn("[Planification] Annulation immédiate de la tâche planifiée suite à 3 échecs consécutifs.");
            suspendrePlanification();
        }
    }
}
