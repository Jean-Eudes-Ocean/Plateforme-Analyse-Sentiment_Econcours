package bf.gov.minfonpub.sentiment.entity;

import jakarta.persistence.*;
import lombok.Data;

@Data
@Entity
@Table(name = "regle_filtrage")
public class RegleFiltrage {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "eservice_id")
    private EService eservice;

    @Column(name = "portee", nullable = false, length = 12)
    private String portee; // POST, COMMENTAIRE

    @Column(name = "action", nullable = false, length = 12)
    private String action; // INCLURE, EXCLURE, SPAM, LONGUEUR_MIN

    @Column(name = "motif", nullable = false, columnDefinition = "TEXT")
    private String motif;

    @Column(name = "est_regex", nullable = false)
    private Boolean estRegex = false;

    @Column(name = "libelle", nullable = false, length = 100)
    private String libelle;

    @Column(name = "actif", nullable = false)
    private Boolean actif = true;
}
