package bf.gov.minfonpub.sentiment.entity;

import jakarta.persistence.*;
import lombok.Data;
import java.math.BigDecimal;
import java.time.LocalDateTime;

@Data
@Entity
@Table(name = "collecte_job")
public class CollecteJob {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "eservice_id")
    private EService eservice;

    @Column(name = "mode", nullable = false, length = 12)
    private String mode = "INCREMENTAL"; // INCREMENTAL, HISTORIQUE, INIT

    @Column(name = "declencheur", nullable = false, length = 10)
    private String declencheur = "MANUEL"; // CRON, MANUEL

    @Column(name = "statut", nullable = false, length = 12)
    private String statut = "EN_COURS"; // EN_COURS, TERMINEE, ECHEC, ANNULEE, INTERROMPUE

    @Column(name = "etape", length = 20)
    private String etape; // DECOUVERTE, SELECTION, COMMENTAIRES, ANALYSE, ENREGISTREMENT

    @Column(name = "debut_le", nullable = false)
    private LocalDateTime debutLe = LocalDateTime.now();

    @Column(name = "fin_le")
    private LocalDateTime finLe;

    @Column(name = "depuis_utilise")
    private LocalDateTime depuisUtilise;

    @Column(name = "posts_vus", nullable = false)
    private Integer postsVus = 0;

    @Column(name = "posts_interroges", nullable = false)
    private Integer postsInterroges = 0;

    @Column(name = "commentaires_recus", nullable = false)
    private Integer commentairesRecus = 0;

    @Column(name = "rejetes", nullable = false)
    private Integer rejetes = 0;

    @Column(name = "rejets_par_motif", columnDefinition = "TEXT")
    private String rejetsParMotif;

    @Column(name = "doublons", nullable = false)
    private Integer doublons = 0;

    @Column(name = "importes", nullable = false)
    private Integer importes = 0;

    @Column(name = "cout_usd", nullable = false, precision = 8, scale = 4)
    private BigDecimal coutUsd = BigDecimal.ZERO;

    @Column(name = "apify_run_ids", columnDefinition = "TEXT")
    private String apifyRunIds;

    @Column(name = "message", columnDefinition = "TEXT")
    private String message;
}
