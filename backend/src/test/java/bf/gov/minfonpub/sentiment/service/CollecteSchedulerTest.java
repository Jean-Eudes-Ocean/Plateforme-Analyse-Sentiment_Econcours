package bf.gov.minfonpub.sentiment.service;

import bf.gov.minfonpub.sentiment.entity.Configuration;
import bf.gov.minfonpub.sentiment.entity.EService;
import bf.gov.minfonpub.sentiment.repository.ConfigurationRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.scheduling.TaskScheduler;
import org.springframework.scheduling.Trigger;
import org.springframework.scheduling.support.CronTrigger;

import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ScheduledFuture;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

@ExtendWith(MockitoExtension.class)
class CollecteSchedulerTest {

    @Mock private ConfigurationRepository configurationRepository;
    @Mock private CollecteOrchestrator orchestrator;
    @Mock private TaskScheduler taskScheduler;
    @Mock private ScheduledFuture<?> future1;
    @Mock private ScheduledFuture<?> future2;

    private CollecteScheduler scheduler;
    private Configuration config;

    @BeforeEach
    void setUp() {
        scheduler = new CollecteScheduler(configurationRepository, orchestrator, taskScheduler);
        EService es = new EService();
        es.setId(1L);
        es.setNomService("e-Concours");

        config = new Configuration();
        config.setId(1L);
        config.setActif(true);
        config.setExpressionCron("0 2 * * *");
        config.setEchecsConsecutifs(0);
        config.setEservice(es);
    }

    @Test
    void toSpringCronConverts5FieldsAndRejectsInvalidExpressions() {
        assertEquals("0 0 2 * * *", CollecteScheduler.toSpringCronExpression("0 2 * * *"));
        assertEquals("0 0 */6 * * *", CollecteScheduler.toSpringCronExpression("  0   */6 * * * "));
        assertEquals("0 0 0 * * 5", CollecteScheduler.toSpringCronExpression("0 0 0 * * 5"));

        assertThrows(IllegalArgumentException.class, () -> CollecteScheduler.toSpringCronExpression("0 2 * *"));
        assertThrows(IllegalArgumentException.class, () -> CollecteScheduler.toSpringCronExpression("0 99 * * *"));
        assertThrows(IllegalArgumentException.class, () -> CollecteScheduler.toSpringCronExpression(" "));

        ZonedDateTime refParis = ZonedDateTime.of(2026, 11, 29, 2, 30, 0, 0, ZoneId.of("Europe/Paris")); // 01:30 à Ouagadougou
        LocalDateTime next = CollecteScheduler.computeNextExecution("0 2 * * *", refParis).orElseThrow();
        assertEquals(LocalDateTime.of(2026, 11, 29, 2, 0), next);
    }

    @Test
    @SuppressWarnings({"unchecked", "rawtypes"})
    void dynamicRescheduleCancelsPreviousFutureWithoutRestart_T7() {
        when(taskScheduler.schedule(any(Runnable.class), any(Trigger.class)))
            .thenReturn((ScheduledFuture) future1)
            .thenReturn((ScheduledFuture) future2);

        Optional<LocalDateTime> firstNext = scheduler.reprogrammer(config);
        assertTrue(firstNext.isPresent());
        assertTrue(scheduler.isPlanificationActive());

        // Changement dynamique de cron sans redémarrage
        config.setExpressionCron("0 */6 * * *");
        Optional<LocalDateTime> secondNext = scheduler.reprogrammer(config);
        assertTrue(secondNext.isPresent());

        verify(future1).cancel(false);
        ArgumentCaptor<Trigger> triggerCaptor = ArgumentCaptor.forClass(Trigger.class);
        verify(taskScheduler, times(2)).schedule(any(Runnable.class), triggerCaptor.capture());

        CronTrigger firstTrigger = (CronTrigger) triggerCaptor.getAllValues().get(0);
        CronTrigger secondTrigger = (CronTrigger) triggerCaptor.getAllValues().get(1);
        assertEquals("0 0 2 * * *", firstTrigger.getExpression());
        assertEquals("0 0 */6 * * *", secondTrigger.getExpression());
        assertEquals(new CronTrigger("0 0 */6 * * *", CollecteScheduler.OUAGA_ZONE), secondTrigger);
    }

    @Test
    @SuppressWarnings({"unchecked", "rawtypes"})
    void threeConsecutiveFailuresSuspendScheduleImmediately() {
        when(taskScheduler.schedule(any(Runnable.class), any(Trigger.class))).thenReturn((ScheduledFuture) future1);
        scheduler.reprogrammer(config);
        assertTrue(scheduler.isPlanificationActive());

        scheduler.onCollecteEnded(new CollecteOrchestrator.CollecteEndedEvent(42L, "ECHEC", true));

        verify(future1).cancel(false);
        assertFalse(scheduler.isPlanificationActive());
        assertNull(scheduler.getProchaineExecution());
    }

    @Test
    void scheduledTriggerRunsOrchestratorWithCronDeclencheur() {
        when(configurationRepository.findAll()).thenReturn(List.of(config));
        scheduler.lancerCollectePlanifiee();
        verify(orchestrator).lancerCollecte(Map.of("mode", "INCREMENTAL", "eservice", "e-Concours"), "CRON");
    }
}
