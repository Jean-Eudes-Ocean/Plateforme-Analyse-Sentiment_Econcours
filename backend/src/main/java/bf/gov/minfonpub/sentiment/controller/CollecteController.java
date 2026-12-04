package bf.gov.minfonpub.sentiment.controller;

import bf.gov.minfonpub.sentiment.entity.CollecteJob;
import bf.gov.minfonpub.sentiment.repository.CollecteJobRepository;
import bf.gov.minfonpub.sentiment.service.CollecteOrchestrator;
import bf.gov.minfonpub.sentiment.service.CollecteScheduler;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.util.*;

/**
 * Contrôleur dédié à l'orchestration des collectes (Phase 3/4),
 * conservant la compatibilité des routes /api/scrape/* et ajoutant /api/scrape/jobs.
 */
@RestController
@RequestMapping("/api/scrape")
@RequiredArgsConstructor
@CrossOrigin(origins = {"http://localhost:4200", "http://localhost", "http://localhost:80", "http://127.0.0.1:4200", "http://127.0.0.1", "http://127.0.0.1:80"})
public class CollecteController {

    private final CollecteOrchestrator orchestrator;
    private final CollecteJobRepository collecteJobRepository;
    private final CollecteScheduler collecteScheduler;

    @PostMapping("/trigger")
    public ResponseEntity<Map<String, Object>> trigger(@RequestBody(required = false) Map<String, Object> params) {
        Optional<CollecteJob> started = orchestrator.lancerCollecte(params, "MANUEL");
        if (started.isEmpty()) {
            return ResponseEntity.status(409).body(Map.of(
                "error", "Une collecte est déjà en cours. Attendez qu'elle se termine.",
                "status", "RUNNING"
            ));
        }
        CollecteJob job = started.get();
        return ResponseEntity.accepted().body(Map.of(
            "jobId", job.getId(),
            "mode", job.getMode(),
            "status", "RUNNING",
            "statut", job.getStatut(),
            "message", "Collecte démarrée en arrière-plan. Interrogez /api/scrape/status ou écoutez /api/stream/events."
        ));
    }

    @GetMapping("/status")
    public ResponseEntity<Map<String, Object>> status() {
        Map<String, Object> statut = orchestrator.getStatutCourant();
        statut.put("prochaineExecution", collecteScheduler.getProchaineExecution());
        return ResponseEntity.ok(statut);
    }

    @RequestMapping(value = "/cancel", method = {RequestMethod.DELETE, RequestMethod.POST})
    public ResponseEntity<Map<String, Object>> cancel() {
        return ResponseEntity.ok(orchestrator.annulerCollecteCourante());
    }

    @GetMapping("/jobs")
    public ResponseEntity<List<Map<String, Object>>> getRecentJobs() {
        List<Map<String, Object>> jobs = collecteJobRepository.findTop20ByOrderByDebutLeDesc().stream()
            .map(job -> {
                Map<String, Object> row = new LinkedHashMap<>();
                row.put("id", job.getId());
                row.put("mode", job.getMode());
                row.put("declencheur", job.getDeclencheur());
                row.put("statut", job.getStatut());
                row.put("etape", job.getEtape());
                row.put("debutLe", job.getDebutLe());
                row.put("finLe", job.getFinLe());
                row.put("depuisUtilise", job.getDepuisUtilise());
                row.put("postsVus", job.getPostsVus());
                row.put("postsInterroges", job.getPostsInterroges());
                row.put("commentairesRecus", job.getCommentairesRecus());
                row.put("rejetes", job.getRejetes());
                row.put("rejetsParMotif", job.getRejetsParMotif());
                row.put("doublons", job.getDoublons());
                row.put("importes", job.getImportes());
                row.put("coutUsd", job.getCoutUsd());
                row.put("apifyRunIds", job.getApifyRunIds());
                row.put("message", job.getMessage());
                return row;
            })
            .toList();
        return ResponseEntity.ok(jobs);
    }

    @GetMapping("/logs")
    public ResponseEntity<Map<String, String>> logs() {
        StringBuilder sb = new StringBuilder();
        for (CollecteJob job : collecteJobRepository.findTop20ByOrderByDebutLeDesc()) {
            sb.append(String.format(
                "[%s] Job #%d (%s / %s) — statut=%s | posts_vus=%d, interrogés=%d, reçus=%d, rejetés=%d, doublons=%d, importés=%d, coût=%s $ — %s%n",
                job.getDebutLe(),
                job.getId(),
                job.getMode(),
                job.getDeclencheur(),
                job.getStatut(),
                job.getPostsVus(),
                job.getPostsInterroges(),
                job.getCommentairesRecus(),
                job.getRejetes(),
                job.getDoublons(),
                job.getImportes(),
                job.getCoutUsd(),
                job.getMessage() != null ? job.getMessage() : ""
            ));
        }
        String text = sb.isEmpty() ? "Aucun job enregistré." : sb.toString();
        return ResponseEntity.ok(Map.of("logs", text));
    }
}
