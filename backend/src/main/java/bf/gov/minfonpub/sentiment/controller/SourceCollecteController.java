package bf.gov.minfonpub.sentiment.controller;

import bf.gov.minfonpub.sentiment.entity.EService;
import bf.gov.minfonpub.sentiment.entity.SourceCollecte;
import bf.gov.minfonpub.sentiment.repository.EServiceRepository;
import bf.gov.minfonpub.sentiment.repository.SourceCollecteRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.*;

import java.util.*;

@CrossOrigin(origins = {"http://localhost:4200", "http://localhost", "http://localhost:80", "http://127.0.0.1:4200", "http://127.0.0.1", "http://127.0.0.1:80"}, maxAge = 3600)
@RestController
@RequestMapping("/api/admin/sources")
@RequiredArgsConstructor
@PreAuthorize("hasRole('ADMIN')")
public class SourceCollecteController {

    private final SourceCollecteRepository sourceRepository;
    private final EServiceRepository eServiceRepository;

    @GetMapping
    public ResponseEntity<List<Map<String, Object>>> list() {
        return ResponseEntity.ok(
            sourceRepository.findAllWithEservice().stream().map(this::toMap).toList()
        );
    }

    @PostMapping
    public ResponseEntity<?> create(@RequestBody Map<String, Object> body) {
        String nom = str(body.get("nom"));
        String url = str(body.get("url"));
        String type = str(body.get("type")).toUpperCase(Locale.ROOT);
        String fournisseur = str(body.get("fournisseur")).toUpperCase(Locale.ROOT);
        if (nom.isBlank() || url.isBlank()) {
            return ResponseEntity.badRequest().body(Map.of("error", "Le nom et l'URL sont obligatoires."));
        }
        if (type.isBlank()) type = url.toLowerCase(Locale.ROOT).contains("groups/") ? "GROUPE" : "PAGE";
        if (!Set.of("PAGE", "GROUPE").contains(type)) {
            return ResponseEntity.badRequest().body(Map.of("error", "Type invalide (PAGE ou GROUPE attendu)."));
        }
        if (fournisseur.isBlank()) fournisseur = "APIFY";
        if (!Set.of("APIFY", "GRAPH_API").contains(fournisseur)) {
            return ResponseEntity.badRequest().body(Map.of("error", "Fournisseur invalide (APIFY ou GRAPH_API attendu)."));
        }
        if (sourceRepository.findByUrl(url).isPresent()) {
            return ResponseEntity.status(409).body(Map.of("error", "Cette URL existe déjà dans les sources."));
        }

        EService es = eServiceRepository.findByNomService("e-Concours")
            .orElseGet(() -> {
                List<EService> all = eServiceRepository.findAll();
                return all.isEmpty() ? null : all.get(0);
            });

        SourceCollecte src = new SourceCollecte();
        src.setNom(nom);
        src.setUrl(url);
        src.setType(type);
        src.setFournisseur(fournisseur);
        src.setActif(body.get("actif") instanceof Boolean b ? b : Boolean.TRUE);
        src.setEservice(es);

        try {
            return ResponseEntity.ok(toMap(sourceRepository.save(src)));
        } catch (DataIntegrityViolationException e) {
            return ResponseEntity.status(409).body(Map.of("error", "Source déjà enregistrée."));
        }
    }

    @PutMapping("/{id}")
    public ResponseEntity<?> update(@PathVariable Long id, @RequestBody Map<String, Object> body) {
        return sourceRepository.findById(id).map(src -> {
            if (body.get("nom") instanceof String s && !s.isBlank()) src.setNom(s.trim());
            if (body.get("url") instanceof String u && !u.isBlank()) src.setUrl(u.trim());
            if (body.get("type") instanceof String t && Set.of("PAGE", "GROUPE").contains(t.toUpperCase(Locale.ROOT))) {
                src.setType(t.toUpperCase(Locale.ROOT));
            }
            if (body.get("fournisseur") instanceof String f && Set.of("APIFY", "GRAPH_API").contains(f.toUpperCase(Locale.ROOT))) {
                src.setFournisseur(f.toUpperCase(Locale.ROOT));
            }
            if (body.get("actif") instanceof Boolean b) {
                src.setActif(b);
            }
            return ResponseEntity.ok(toMap(sourceRepository.save(src)));
        }).orElse(ResponseEntity.notFound().build());
    }

    @DeleteMapping("/{id}")
    public ResponseEntity<?> delete(@PathVariable Long id) {
        if (!sourceRepository.existsById(id)) {
            return ResponseEntity.notFound().build();
        }
        sourceRepository.deleteById(id);
        return ResponseEntity.ok(Map.of("deleted", true));
    }

    private Map<String, Object> toMap(SourceCollecte s) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", s.getId());
        m.put("nom", s.getNom());
        m.put("type", s.getType());
        m.put("url", s.getUrl());
        m.put("fournisseur", s.getFournisseur());
        m.put("actif", Boolean.TRUE.equals(s.getActif()));
        m.put("eserviceId", s.getEservice() != null ? s.getEservice().getId() : null);
        m.put("nomService", s.getEservice() != null ? s.getEservice().getNomService() : "e-Concours");
        return m;
    }

    private static String str(Object o) {
        return o instanceof String s ? s.trim() : "";
    }
}
