package bf.gov.minfonpub.sentiment.controller;

import bf.gov.minfonpub.sentiment.entity.Utilisateur;
import bf.gov.minfonpub.sentiment.repository.UtilisateurRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;

@CrossOrigin(origins = "http://localhost:4200", maxAge = 3600)
@RestController
@RequestMapping("/api/admin/utilisateurs")
@RequiredArgsConstructor
public class UtilisateurController {

    private final UtilisateurRepository utilisateurRepository;
    private final PasswordEncoder passwordEncoder;

    /** Lister tous les utilisateurs */
    @GetMapping
    @PreAuthorize("hasRole('ADMIN')")
    public ResponseEntity<List<Utilisateur>> getAll() {
        var users = utilisateurRepository.findAll();
        // Ne jamais exposer le mot de passe hashé
        users.forEach(u -> u.setMotDePasse(null));
        return ResponseEntity.ok(users);
    }

    /** Créer un nouvel utilisateur */
    @PostMapping
    @PreAuthorize("hasRole('ADMIN')")
    public ResponseEntity<?> create(@RequestBody Map<String, String> body) {
        String email = body.get("email");
        if (utilisateurRepository.findByEmail(email).isPresent()) {
            return ResponseEntity.badRequest().body(Map.of("error", "Cet email est déjà utilisé."));
        }

        Utilisateur u = new Utilisateur();
        u.setNom(body.getOrDefault("nom", ""));
        u.setPrenom(body.getOrDefault("prenom", ""));
        u.setEmail(email);
        u.setRole(body.getOrDefault("role", "DECIDEUR").toUpperCase());
        u.setMotDePasse(passwordEncoder.encode(body.getOrDefault("motDePasse", "Changez@moi1")));
        u.setActif(true);

        utilisateurRepository.save(u);
        u.setMotDePasse(null);
        return ResponseEntity.ok(u);
    }

    /** Modifier nom, prénom, rôle ou statut actif */
    @PutMapping("/{id}")
    @PreAuthorize("hasRole('ADMIN')")
    public ResponseEntity<?> update(@PathVariable Long id, @RequestBody Map<String, String> body) {
        return utilisateurRepository.findById(id).map(u -> {
            if (body.containsKey("nom")) u.setNom(body.get("nom"));
            if (body.containsKey("prenom")) u.setPrenom(body.get("prenom"));
            if (body.containsKey("role")) u.setRole(body.get("role").toUpperCase());
            if (body.containsKey("actif")) u.setActif(Boolean.parseBoolean(body.get("actif")));
            utilisateurRepository.save(u);
            u.setMotDePasse(null);
            return ResponseEntity.ok(u);
        }).orElse(ResponseEntity.notFound().build());
    }

    /** Changer le mot de passe d'un utilisateur */
    @PutMapping("/{id}/password")
    @PreAuthorize("hasRole('ADMIN')")
    public ResponseEntity<?> changePassword(@PathVariable Long id, @RequestBody Map<String, String> body) {
        return utilisateurRepository.findById(id).map(u -> {
            String newPwd = body.get("motDePasse");
            if (newPwd == null || newPwd.length() < 6) {
                return ResponseEntity.badRequest().body(Map.of("error", "Le mot de passe doit faire au moins 6 caractères."));
            }
            u.setMotDePasse(passwordEncoder.encode(newPwd));
            utilisateurRepository.save(u);
            return ResponseEntity.ok(Map.of("message", "Mot de passe mis à jour."));
        }).orElse(ResponseEntity.notFound().build());
    }

    /** Supprimer un utilisateur */
    @DeleteMapping("/{id}")
    @PreAuthorize("hasRole('ADMIN')")
    public ResponseEntity<?> delete(@PathVariable Long id) {
        if (!utilisateurRepository.existsById(id)) {
            return ResponseEntity.notFound().build();
        }
        utilisateurRepository.deleteById(id);
        return ResponseEntity.ok(Map.of("message", "Utilisateur supprimé."));
    }
}
