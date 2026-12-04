package bf.gov.minfonpub.sentiment.entity;

import jakarta.persistence.*;
import lombok.Data;
import java.math.BigDecimal;
import java.time.LocalDateTime;

@Data
@Entity
@Table(name = "configuration")
public class Configuration {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "mots_cles", nullable = false, columnDefinition = "TEXT")
    private String motsCles;

    @Column(name = "expression_cron", nullable = false, length = 50)
    private String expressionCron = "0 2 * * *";

    @Column(nullable = false)
    private Boolean actif = true;

    @Column(name = "derniere_execution")
    private LocalDateTime derniereExecution;

    @Column(name = "urls_cibles", columnDefinition = "TEXT")
    private String urlsCibles;

    @Column(name = "budget_mensuel_usd", nullable = false, precision = 6, scale = 2)
    private BigDecimal budgetMensuelUsd = new BigDecimal("4.00");

    @Column(name = "budget_par_collecte_usd", nullable = false, precision = 6, scale = 2)
    private BigDecimal budgetParCollecteUsd = new BigDecimal("0.30");

    @Column(name = "max_posts_par_collecte", nullable = false)
    private Integer maxPostsParCollecte = 10;

    @Column(name = "max_commentaires_collecte", nullable = false)
    private Integer maxCommentairesCollecte = 150;

    @Column(name = "delta_minimum", nullable = false)
    private Integer deltaMinimum = 5;

    @Column(name = "fenetre_posts_jours", nullable = false)
    private Integer fenetrePostsJours = 14;

    @Column(name = "echecs_consecutifs", nullable = false)
    private Integer echecsConsecutifs = 0;

    @OneToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "eservice_id", nullable = false, unique = true)
    private EService eservice;
}
