package bf.gov.minfonpub.sentiment.service;

import bf.gov.minfonpub.sentiment.entity.*;
import bf.gov.minfonpub.sentiment.repository.*;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.*;
import java.util.concurrent.Executors;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

@ExtendWith(MockitoExtension.class)
class CollecteOrchestratorTest {

    @Mock private CollecteJobRepository collecteJobRepository;
    @Mock private SourceCollecteRepository sourceCollecteRepository;
    @Mock private RegleFiltrageRepository regleFiltrageRepository;
    @Mock private PostCollecteRepository postCollecteRepository;
    @Mock private ConfigurationRepository configurationRepository;
    @Mock private EServiceRepository eServiceRepository;
    @Mock private PublicationRepository publicationRepository;
    @Mock private NlpIntegrationService nlpService;

    private CollecteOrchestrator orchestrator;
    private SourceCollecte sourceFp;
    private SourceCollecte sourceAgre;
    private Configuration config;

    @BeforeEach
    void setUp() {
        PostSelector selector = new PostSelector();
        SseBroadcastService sse = new SseBroadcastService();
        orchestrator = new CollecteOrchestrator(
            collecteJobRepository,
            sourceCollecteRepository,
            regleFiltrageRepository,
            postCollecteRepository,
            configurationRepository,
            eServiceRepository,
            publicationRepository,
            selector,
            nlpService,
            sse,
            Executors.newSingleThreadExecutor()
        );

        EService econcours = new EService();
        econcours.setId(1L);
        econcours.setNomService("e-Concours");

        sourceFp = new SourceCollecte();
        sourceFp.setId(1L);
        sourceFp.setNom("Fonction Publique");
        sourceFp.setType("PAGE");
        sourceFp.setUrl("https://www.facebook.com/FonctionPublique.bf");
        sourceFp.setActif(true);
        sourceFp.setEservice(econcours);

        sourceAgre = new SourceCollecte();
        sourceAgre.setId(2L);
        sourceAgre.setNom("AGRE");
        sourceAgre.setType("PAGE");
        sourceAgre.setUrl("https://www.facebook.com/AgreBurkinaFaso");
        sourceAgre.setActif(true);
        sourceAgre.setEservice(econcours);

        config = new Configuration();
        config.setId(1L);
        config.setBudgetMensuelUsd(new BigDecimal("4.00"));
        config.setBudgetParCollecteUsd(new BigDecimal("0.30"));
        config.setDeltaMinimum(1);
        config.setMaxPostsParCollecte(10);
        config.setMaxCommentairesCollecte(150);
        config.setFenetrePostsJours(14);
        config.setEservice(econcours);

        lenient().when(configurationRepository.findAll()).thenReturn(List.of(config));
        lenient().when(sourceCollecteRepository.findByActifTrue()).thenReturn(List.of(sourceFp, sourceAgre));
        lenient().when(collecteJobRepository.sumCostSince(any())).thenReturn(BigDecimal.ZERO);
        lenient().when(collecteJobRepository.save(any())).thenAnswer(inv -> inv.getArgument(0));
        lenient().when(postCollecteRepository.save(any())).thenAnswer(inv -> {
            PostCollecte p = inv.getArgument(0);
            if (p.getId() == null) p.setId((long) Math.abs(p.getUrl().hashCode()));
            return p;
        });
    }

    @Test
    void noNewCommentsSkipsCommentsActorAndCompletes_T1_T3() {
        PostCollecte tracked = new PostCollecte();
        tracked.setId(10L);
        tracked.setUrl("https://www.facebook.com/FonctionPublique.bf/posts/10");
        tracked.setSource(sourceFp);
        tracked.setQualifie(true);
        tracked.setActif(true);
        tracked.setCompteurFbDernier(12);
        tracked.setDerniereVerifLe(LocalDateTime.now().minusDays(1));
        tracked.setProchaineVerifLe(LocalDateTime.now().minusMinutes(5));

        when(postCollecteRepository.findByUrl(tracked.getUrl())).thenReturn(Optional.of(tracked));
        when(postCollecteRepository.findEligibleForCheck(any())).thenReturn(List.of(tracked));
        when(regleFiltrageRepository.findByPorteeAndActifTrue("POST")).thenReturn(List.of());
        String expectedSince = LocalDateTime.now().minusDays(config.getFenetrePostsJours()).toLocalDate().toString();
        when(nlpService.collectPostsRemote(anyList(), eq(expectedSince), anyInt(), anyDouble())).thenReturn(Map.of(
            "run_id", "run_posts_1",
            "usage_total_usd", 0.008,
            "posts", List.of(Map.of(
                "url", tracked.getUrl(),
                "source_url", sourceFp.getUrl(),
                "text", "Inscription ouverte sur econcours.gov.bf",
                "comments_count", 12
            ))
        ));

        CollecteJob job = newJob("INCREMENTAL");
        orchestrator.executeJob(job, new CollecteOrchestrator.TriggerRequest("INCREMENTAL", null, null, "ALL"));

        assertEquals("TERMINEE", job.getStatut());
        assertEquals(0, job.getPostsInterroges());
        assertEquals(0, job.getImportes());
        assertEquals(new BigDecimal("0.0080"), job.getCoutUsd());
        verify(nlpService, never()).collectCommentsRemote(anyList(), anyInt(), anyInt(), anyDouble(), any(), anyBoolean(), any());
    }

    @Test
    void singleNewCommentTargetsOnlyChangedPostAndLinksPublication_T2_T8() {
        PostCollecte changed = new PostCollecte();
        changed.setId(11L);
        changed.setUrl("https://www.facebook.com/AgreBurkinaFaso/posts/11");
        changed.setSource(sourceAgre);
        changed.setQualifie(true);
        changed.setActif(true);
        changed.setCompteurFbDernier(5);
        changed.setDerniereVerifLe(LocalDateTime.now().minusHours(6));
        changed.setProchaineVerifLe(LocalDateTime.now().minusMinutes(1));

        PostCollecte unchanged = new PostCollecte();
        unchanged.setId(12L);
        unchanged.setUrl("https://www.facebook.com/FonctionPublique.bf/posts/12");
        unchanged.setSource(sourceFp);
        unchanged.setQualifie(true);
        unchanged.setActif(true);
        unchanged.setCompteurFbDernier(8);
        unchanged.setDerniereVerifLe(LocalDateTime.now().minusHours(6));
        unchanged.setProchaineVerifLe(LocalDateTime.now().minusMinutes(1));

        String offTopicUrl = "https://www.facebook.com/FonctionPublique.bf/posts/offtopic";
        RegleFiltrage decoRule = new RegleFiltrage();
        decoRule.setPortee("POST");
        decoRule.setAction("EXCLURE");
        decoRule.setMotif("décoration");
        decoRule.setEstRegex(false);
        decoRule.setLibelle("Hors sujet : décoration");
        decoRule.setActif(true);

        when(postCollecteRepository.findByUrl(changed.getUrl())).thenReturn(Optional.of(changed));
        when(postCollecteRepository.findByUrl(unchanged.getUrl())).thenReturn(Optional.of(unchanged));
        when(postCollecteRepository.findByUrl(offTopicUrl)).thenReturn(Optional.empty());
        when(postCollecteRepository.findEligibleForCheck(any())).thenReturn(List.of(changed, unchanged));
        when(regleFiltrageRepository.findByPorteeAndActifTrue("POST")).thenReturn(List.of(decoRule));
        when(regleFiltrageRepository.findByPorteeAndActifTrue("COMMENTAIRE")).thenReturn(List.of());

        when(nlpService.collectPostsRemote(anyList(), anyString(), anyInt(), anyDouble())).thenReturn(Map.of(
            "run_id", "run_p2",
            "usage_total_usd", 0.015,
            "posts", List.of(
                Map.of("url", changed.getUrl(), "source_url", sourceAgre.getUrl(), "text", "econcours paiement", "comments_count", 6),
                Map.of("url", unchanged.getUrl(), "source_url", sourceFp.getUrl(), "text", "econcours inscription", "comments_count", 8),
                Map.of("url", offTopicUrl, "source_url", sourceFp.getUrl(), "text", "Décoration officielle des agents", "comments_count", 45)
            )
        ));

        Map<String, Object> newComment = Map.of(
            "id", "c_new_1",
            "text", "Le reçu 792 F tarde à s'afficher sur AGRE.",
            "post_url", changed.getUrl(),
            "page", sourceAgre.getUrl()
        );
        when(nlpService.collectCommentsRemote(eq(List.of(changed.getUrl())), anyInt(), anyInt(), anyDouble(), any(), eq(false), anyMap()))
            .thenReturn(Map.of(
                "run_id", "run_c2",
                "usage_total_usd", 0.0035,
                "comments", List.of(newComment)
            ));
        when(nlpService.importResultFromComments(eq(List.of(newComment)), anyString(), anyMap(), any()))
            .thenReturn(new NlpIntegrationService.ImportSummary(1, 1, 0));

        CollecteJob job = newJob("INCREMENTAL");
        orchestrator.executeJob(job, new CollecteOrchestrator.TriggerRequest("INCREMENTAL", null, null, "ALL"));

        assertEquals("TERMINEE", job.getStatut());
        assertEquals(3, job.getPostsVus());
        assertEquals(1, job.getPostsInterroges());
        assertEquals(1, job.getImportes());
        assertEquals(6, changed.getCompteurFbDernier());
        assertEquals("run_p2,run_c2", job.getApifyRunIds());
        verify(postCollecteRepository).save(argThat(p ->
            offTopicUrl.equals(p.getUrl()) && Boolean.FALSE.equals(p.getQualifie())
                && "Hors sujet : décoration".equals(p.getMotifRejet())
        ));
    }

    @Test
    void abortCancelsApifyRunAndMarksJobCancelled_T5() {
        CollecteJob active = newJob("INCREMENTAL");
        active.setApifyRunIds("run_live_abort");
        when(collecteJobRepository.findFirstByStatutOrderByDebutLeDesc("EN_COURS")).thenReturn(Optional.of(active));
        when(nlpService.abortCollectRemote(List.of("run_live_abort")))
            .thenReturn(Map.of("status", "ABORTED", "abortedRunIds", List.of("run_live_abort")));

        Map<String, Object> res = orchestrator.annulerCollecteCourante();

        assertEquals("CANCELLED", res.get("status"));
        assertEquals("ANNULEE", active.getStatut());
        assertNotNull(active.getFinLe());
        verify(nlpService).abortCollectRemote(List.of("run_live_abort"));
    }

    @Test
    void startupRecoveryMarksRunningJobsInterrupted_T6() {
        when(collecteJobRepository.markInterruptedJobs(any(), anyString())).thenReturn(1);
        orchestrator.recoverInterruptedJobs();
        verify(collecteJobRepository).markInterruptedJobs(any(LocalDateTime.class), contains("redémarrage"));
    }

    @Test
    void initModeSetsBaselineCountsWithoutCallingCommentsActor() {
        String url = "https://www.facebook.com/FonctionPublique.bf/posts/init1";
        RegleFiltrage kw = new RegleFiltrage();
        kw.setPortee("POST");
        kw.setAction("INCLURE");
        kw.setMotif("econcours");
        kw.setEstRegex(false);
        kw.setLibelle("econcours");
        kw.setActif(true);

        when(postCollecteRepository.findByUrl(url)).thenReturn(Optional.empty());
        when(regleFiltrageRepository.findByPorteeAndActifTrue("POST")).thenReturn(List.of(kw));
        when(nlpService.collectPostsRemote(anyList(), anyString(), anyInt(), anyDouble())).thenReturn(Map.of(
            "run_id", "run_init",
            "usage_total_usd", 0.005,
            "posts", List.of(Map.of(
                "url", url,
                "source_url", sourceFp.getUrl(),
                "text", "Inscription econcours lancée",
                "comments_count", 42
            ))
        ));

        CollecteJob job = newJob("INIT");
        orchestrator.executeJob(job, new CollecteOrchestrator.TriggerRequest("INIT", null, null, "ALL"));

        assertEquals("TERMINEE", job.getStatut());
        assertEquals(0, job.getPostsInterroges());
        verify(nlpService, never()).collectCommentsRemote(anyList(), anyInt(), anyInt(), anyDouble(), any(), anyBoolean(), any());
        verify(postCollecteRepository, atLeastOnce()).save(argThat(p ->
            url.equals(p.getUrl()) && Integer.valueOf(42).equals(p.getCompteurFbDernier())
                && p.getDerniereVerifLe() != null
        ));
    }

    @Test
    void exhaustedMonthlyBudgetFailsWithoutCallingApify_T4() {
        config.setActif(true);
        config.setEchecsConsecutifs(0);
        when(collecteJobRepository.sumCostSince(any())).thenReturn(new BigDecimal("4.0000"));

        CollecteJob job = newJob("INCREMENTAL");
        orchestrator.executeJob(job, new CollecteOrchestrator.TriggerRequest("INCREMENTAL", null, null, "ALL"));

        assertEquals("ECHEC", job.getStatut());
        assertTrue(job.getMessage().contains("Budget mensuel épuisé"));
        assertEquals(1, config.getEchecsConsecutifs());
        assertTrue(Boolean.TRUE.equals(config.getActif()));
        verifyNoInteractions(nlpService);
    }

    @Test
    void threeConsecutiveFailuresSuspendAutomaticSchedule() {
        config.setActif(true);
        config.setEchecsConsecutifs(2);
        when(collecteJobRepository.sumCostSince(any())).thenReturn(new BigDecimal("4.5000"));

        CollecteJob job = newJob("INCREMENTAL");
        job.setDeclencheur("CRON");
        orchestrator.executeJob(job, new CollecteOrchestrator.TriggerRequest("INCREMENTAL", null, null, "ALL"));

        assertEquals("ECHEC", job.getStatut());
        assertEquals(3, config.getEchecsConsecutifs());
        assertFalse(Boolean.TRUE.equals(config.getActif()));
        verify(configurationRepository, atLeastOnce()).save(argThat(c ->
            Integer.valueOf(3).equals(c.getEchecsConsecutifs()) && Boolean.FALSE.equals(c.getActif())
        ));
    }

    @Test
    void remainingMonthlyBudgetClampsRunCap() {
        config.setBudgetMensuelUsd(new BigDecimal("4.00"));
        config.setBudgetParCollecteUsd(new BigDecimal("0.30"));
        when(collecteJobRepository.sumCostSince(any())).thenReturn(new BigDecimal("3.9000"));
        when(nlpService.collectPostsRemote(anyList(), anyString(), anyInt(), anyDouble())).thenReturn(Map.of(
            "run_id", "run_clamped",
            "usage_total_usd", 0.005,
            "posts", List.of()
        ));

        CollecteJob job = newJob("INCREMENTAL");
        orchestrator.executeJob(job, new CollecteOrchestrator.TriggerRequest("INCREMENTAL", null, null, "ALL"));

        assertEquals("TERMINEE", job.getStatut());
        verify(nlpService).collectPostsRemote(anyList(), anyString(), anyInt(), eq(0.10d));
    }

    @Test
    void currentStatusExposesPostFilteringBreakdownByReason() {
        when(collecteJobRepository.findFirstByStatutOrderByDebutLeDesc("EN_COURS")).thenReturn(Optional.empty());
        when(collecteJobRepository.findTopByOrderByDebutLeDesc()).thenReturn(Optional.empty());
        when(postCollecteRepository.countByQualifieTrueAndActifTrue()).thenReturn(2L);
        when(postCollecteRepository.countRejectedPostsByReason()).thenReturn(List.of(
            new Object[]{"Hors sujet : résultats", 19L},
            new Object[]{"Aucun mot-clé cible", 7L}
        ));

        Map<String, Object> status = orchestrator.getStatutCourant();

        assertEquals(2L, status.get("postsQualifiesActifs"));
        assertEquals(26L, status.get("postsRejetesTotal"));
        @SuppressWarnings("unchecked")
        Map<String, Long> byReason = (Map<String, Long>) status.get("postsRejetsParMotif");
        assertEquals(19L, byReason.get("Hors sujet : résultats"));
        assertEquals(7L, byReason.get("Aucun mot-clé cible"));
    }

    private static CollecteJob newJob(String mode) {
        CollecteJob j = new CollecteJob();
        j.setId(99L);
        j.setMode(mode);
        j.setDeclencheur("MANUEL");
        j.setStatut("EN_COURS");
        j.setDebutLe(LocalDateTime.now());
        return j;
    }
}
