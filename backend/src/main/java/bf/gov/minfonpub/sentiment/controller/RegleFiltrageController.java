package bf.gov.minfonpub.sentiment.controller;

import bf.gov.minfonpub.sentiment.entity.EService;
import bf.gov.minfonpub.sentiment.entity.RegleFiltrage;
import bf.gov.minfonpub.sentiment.repository.EServiceRepository;
import bf.gov.minfonpub.sentiment.repository.RegleFiltrageRepository;
import bf.gov.minfonpub.sentiment.service.PostSelector;
import lombok.RequiredArgsConstructor;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.*;

import java.util.*;
import java.util.regex.Pattern;
import java.util.regex.PatternSyntaxException;

@CrossOrigin(origins = {"http://localhost:4200", "http://localhost", "http://localhost:80", "http://127.0.0.1:4200", "http://127.0.0.1", "http://127.0.0.1:80"}, maxAge = 3600)
@RestController
@RequestMapping("/api/admin/regles")
@RequiredArgsConstructor
@PreAuthorize("hasRole('ADMIN')")
public class RegleFiltrageController {

    private final RegleFiltrageRepository regleRepository;
    private final EServiceRepository eServiceRepository;
    private final PostSelector postSelector;

    @GetMapping
    public ResponseEntity<List<Map<String, Object>>> list() {
        return ResponseEntity.ok(
            regleRepository.findAllByOrderByPorteeAscActionAscIdAsc().stream().map(this::toMap).toList()
        );
    }

    @PostMapping
    public ResponseEntity<?> create(@RequestBody Map<String, Object> body) {
        String portee = str(body.get("portee")).toUpperCase(Locale.ROOT);
        String action = str(body.get("action")).toUpperCase(Locale.ROOT);
        String motif = str(body.get("motif"));
        String libelle = str(body.get("libelle"));
        boolean estRegex = Boolean.TRUE.equals(body.get("estRegex"));

        if (!Set.of("POST", "COMMENTAIRE").contains(portee)) {
            return ResponseEntity.badRequest().body(Map.of("error", "Portée invalide (POST ou COMMENTAIRE)."));
        }
        if (!Set.of("INCLURE", "EXCLURE", "SPAM", "LONGUEUR_MIN").contains(action)) {
            return ResponseEntity.badRequest().body(Map.of("error", "Action invalide."));
        }
        if (motif.isBlank() || libelle.isBlank()) {
            return ResponseEntity.badRequest().body(Map.of("error", "Le motif et le libellé sont obligatoires."));
        }
        if (estRegex) {
            try {
                Pattern.compile(motif, Pattern.CASE_INSENSITIVE | Pattern.UNICODE_CASE);
            } catch (PatternSyntaxException e) {
                return ResponseEntity.badRequest().body(Map.of("error", "Expression régulière invalide : " + e.getDescription()));
            }
        }
        if ("LONGUEUR_MIN".equals(action)) {
            try {
                int len = Integer.parseInt(motif);
                if (len < 1) throw new NumberFormatException();
            } catch (NumberFormatException e) {
                return ResponseEntity.badRequest().body(Map.of("error", "LONGUEUR_MIN attend un entier positif."));
            }
        }

        EService es = eServiceRepository.findByNomService("e-Concours")
            .orElseGet(() -> {
                List<EService> all = eServiceRepository.findAll();
                return all.isEmpty() ? null : all.get(0);
            });

        RegleFiltrage r = new RegleFiltrage();
        r.setEservice(es);
        r.setPortee(portee);
        r.setAction(action);
        r.setMotif(motif);
        r.setEstRegex(estRegex);
        r.setLibelle(libelle);
        r.setActif(body.get("actif") instanceof Boolean b ? b : Boolean.TRUE);

        try {
            return ResponseEntity.ok(toMap(regleRepository.save(r)));
        } catch (DataIntegrityViolationException e) {
            return ResponseEntity.status(409).body(Map.of("error", "Cette règle existe déjà."));
        }
    }

    @PutMapping("/{id}")
    public ResponseEntity<?> update(@PathVariable Long id, @RequestBody Map<String, Object> body) {
        return regleRepository.findById(id).map(r -> {
            if (body.get("actif") instanceof Boolean b) r.setActif(b);
            if (body.get("libelle") instanceof String l && !l.isBlank()) r.setLibelle(l.trim());
            if (body.get("motif") instanceof String m && !m.isBlank()) {
                if (Boolean.TRUE.equals(r.getEstRegex()) || Boolean.TRUE.equals(body.get("estRegex"))) {
                    try {
                        Pattern.compile(m.trim());
                    } catch (PatternSyntaxException e) {
                        return ResponseEntity.badRequest().body(Map.of("error", "Regex invalide : " + e.getDescription()));
                    }
                }
                r.setMotif(m.trim());
            }
            if (body.get("estRegex") instanceof Boolean rx) r.setEstRegex(rx);
            return ResponseEntity.ok((Object) toMap(regleRepository.save(r)));
        }).orElse(ResponseEntity.notFound().build());
    }

    @DeleteMapping("/{id}")
    public ResponseEntity<?> delete(@PathVariable Long id) {
        if (!regleRepository.existsById(id)) {
            return ResponseEntity.notFound().build();
        }
        regleRepository.deleteById(id);
        return ResponseEntity.ok(Map.of("deleted", true));
    }

    /**
     * Zone « Tester un texte » (§6) : évalue un post ou un commentaire contre les règles actives en base.
     */
    @PostMapping("/test")
    public ResponseEntity<Map<String, Object>> testText(@RequestBody Map<String, Object> body) {
        String portee = str(body.get("portee")).toUpperCase(Locale.ROOT);
        if (!Set.of("POST", "COMMENTAIRE").contains(portee)) {
            portee = "COMMENTAIRE";
        }
        String text = str(body.get("text"));
        List<RegleFiltrage> activeRules = regleRepository.findByPorteeAndActifTrue(portee);

        if ("POST".equals(portee)) {
            PostSelector.QualificationResult qual = postSelector.evaluatePostQualification(text, activeRules);
            return ResponseEntity.ok(Map.of(
                "portee", portee,
                "retenu", qual.qualifie(),
                "motif", qual.qualifie() ? "Post qualifié (correspond aux mots-clés cibles)" : String.valueOf(qual.motifRejet())
            ));
        }

        PostSelector.FilterCommentsResult filtered = postSelector.filterComments(
            List.of(Map.of("text", text)),
            activeRules
        );
        boolean retenu = !filtered.accepted().isEmpty();
        String motif = retenu
            ? "Commentaire retenu pour l'analyse NLP"
            : filtered.rejectionsByReason().keySet().stream().findFirst().orElse("Rejeté");
        return ResponseEntity.ok(Map.of(
            "portee", portee,
            "retenu", retenu,
            "motif", motif
        ));
    }

    private Map<String, Object> toMap(RegleFiltrage r) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", r.getId());
        m.put("portee", r.getPortee());
        m.put("action", r.getAction());
        m.put("motif", r.getMotif());
        m.put("estRegex", Boolean.TRUE.equals(r.getEstRegex()));
        m.put("libelle", r.getLibelle());
        m.put("actif", Boolean.TRUE.equals(r.getActif()));
        return m;
    }

    private static String str(Object o) {
        return o instanceof String s ? s.trim() : "";
    }
}
