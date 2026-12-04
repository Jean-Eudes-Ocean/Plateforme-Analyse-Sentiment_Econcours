package bf.gov.minfonpub.sentiment;

import bf.gov.minfonpub.sentiment.entity.Utilisateur;
import bf.gov.minfonpub.sentiment.repository.UtilisateurRepository;
import org.springframework.boot.CommandLineRunner;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Component;
import org.springframework.jdbc.core.JdbcTemplate;
import java.time.LocalDateTime;

@Component
public class SetupRunner implements CommandLineRunner {

    private final UtilisateurRepository utilisateurRepository;
    private final PasswordEncoder passwordEncoder;
    private final JdbcTemplate jdbcTemplate;

    public SetupRunner(UtilisateurRepository utilisateurRepository, PasswordEncoder passwordEncoder, JdbcTemplate jdbcTemplate) {
        this.utilisateurRepository = utilisateurRepository;
        this.passwordEncoder = passwordEncoder;
        this.jdbcTemplate = jdbcTemplate;
    }

    @Override
    public void run(String... args) throws Exception {
        // ── Nettoyage automatique des noms de plateformes corrompus ───────────
        try {
            jdbcTemplate.execute("UPDATE publication SET plateforme = 'Facebook (Fonction Publique)' WHERE plateforme LIKE '%FonctionPublique%' OR plateforme LIKE '%27 ans%'");
            jdbcTemplate.execute("UPDATE publication SET plateforme = 'Facebook (AGRE)' WHERE plateforme LIKE '%AgreBurkinaFaso%' OR plateforme LIKE '%Agre%'");
            jdbcTemplate.execute("UPDATE publication SET plateforme = 'Facebook (Groupes)' WHERE plateforme LIKE '%groups%' OR plateforme LIKE '%groupe%'");
            jdbcTemplate.execute("UPDATE publication SET plateforme = 'Twitter / X' WHERE plateforme LIKE '%twitter%' OR plateforme LIKE '%x.com%'");
            jdbcTemplate.execute("UPDATE publication SET plateforme = 'Facebook (Fonction Publique)' WHERE plateforme = 'Facebook' OR plateforme NOT IN ('Facebook (Fonction Publique)', 'Facebook (AGRE)', 'Facebook (Groupes)', 'Twitter / X')");
        } catch (Exception ignore) {}

        // ── Admin ─────────────────────────────────────────────────────────────
        createOrUpdate("admin@minfonpub.bf", "Admin", "Système", "Admin@2026", "ADMIN");

        // ── Décideur par défaut ────────────────────────────────────────────────
        createOrUpdate("decideur@minfonpub.bf", "Décideur", "Exemple", "Decideur@2026", "DECIDEUR");

        System.out.println("");
        System.out.println("================================================================================");
        System.out.println("        PLATEFORME D'ANALYSE DE SENTIMENT — e-SERVICES BF (PRET)                ");
        System.out.println("================================================================================");
        System.out.println("  LIENS D'ACCES :");
        System.out.println("    - Interface Web (Frontend) : http://localhost");
        System.out.println("    - API REST (Backend)       : http://localhost:8080/api");
        System.out.println("    - Service NLP / IA (Flask) : http://localhost:5000");
        System.out.println("");
        System.out.println("  IDENTIFIANTS DE CONNEXION :");
        System.out.println("    [1] ADMINISTRATEUR (Gestion, Scraping, Utilisateurs)");
        System.out.println("        Email        : admin@minfonpub.bf");
        System.out.println("        Mot de passe : Admin@2026");
        System.out.println("");
        System.out.println("    [2] DECIDEUR (Tableaux de bord, Graphiques, Analyses)");
        System.out.println("        Email        : decideur@minfonpub.bf");
        System.out.println("        Mot de passe : Decideur@2026");
        System.out.println("================================================================================");
        System.out.println("");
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
