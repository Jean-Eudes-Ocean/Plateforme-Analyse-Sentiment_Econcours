package bf.gov.minfonpub.sentiment.entity;

import jakarta.persistence.*;
import lombok.Data;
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
    private String expressionCron = "0 0 * * 5";

    @Column(nullable = false)
    private Boolean actif = true;

    @Column(name = "derniere_execution")
    private LocalDateTime derniereExecution;

    @Column(name = "urls_cibles", columnDefinition = "TEXT")
    private String urlsCibles;

    @OneToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "eservice_id", nullable = false, unique = true)
    private EService eservice;
}
