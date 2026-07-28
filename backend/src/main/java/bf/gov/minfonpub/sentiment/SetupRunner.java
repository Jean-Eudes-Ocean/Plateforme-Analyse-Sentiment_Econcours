package bf.gov.minfonpub.sentiment;

import bf.gov.minfonpub.sentiment.entity.Utilisateur;
import bf.gov.minfonpub.sentiment.repository.UtilisateurRepository;
import org.springframework.boot.CommandLineRunner;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Component;
import java.time.LocalDateTime;

@Component
public class SetupRunner implements CommandLineRunner {

    private final UtilisateurRepository utilisateurRepository;
    private final PasswordEncoder passwordEncoder;

    public SetupRunner(UtilisateurRepository utilisateurRepository, PasswordEncoder passwordEncoder) {
        this.utilisateurRepository = utilisateurRepository;
        this.passwordEncoder = passwordEncoder;
    }

    @Override
    public void run(String... args) throws Exception {
        // ── Admin ─────────────────────────────────────────────────────────────
        createOrUpdate("admin@minfonpub.bf", "Admin", "Système", "Admin@2026", "ADMIN");

        // ── Décideur par défaut ────────────────────────────────────────────────
        createOrUpdate("decideur@minfonpub.bf", "Décideur", "Exemple", "Decideur@2026", "DECIDEUR");

        System.out.println("=============================================================");
        System.out.println("COMPTES INITIALISÉS :");
        System.out.println("  Admin    : admin@minfonpub.bf      / Admin@2026");
        System.out.println("  Décideur : decideur@minfonpub.bf   / Decideur@2026");
        System.out.println("=============================================================");
    }

    private void createOrUpdate(String email, String nom, String prenom, String password, String role) {
        Utilisateur u = utilisateurRepository.findByEmail(email).orElse(new Utilisateur());
        u.setNom(nom);
        u.setPrenom(prenom);
        u.setEmail(email);
        u.setMotDePasse(passwordEncoder.encode(password));
        u.setRole(role);
        u.setActif(true);
        if (u.getDateCreation() == null) {
            u.setDateCreation(LocalDateTime.now());
        }
        utilisateurRepository.save(u);
    }
}
