package bf.gov.minfonpub.sentiment.entity;

import jakarta.persistence.*;
import lombok.Data;
import java.time.LocalDateTime;

@Data
@Entity
@Table(name = "analyse_sentiment")
public class AnalyseSentiment {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    // Valeurs possibles: POSITIF, NEUTRE, NEGATIF, INFOS
    @Column(name = "polarite", nullable = false, length = 20)
    private String polarite;

    @Column(name = "score_confiance", nullable = false)
    private Float scoreConfiance;

    @Column(name = "sujet", length = 50)
    private String sujet = "GENERAL";

    @Column(name = "date_analyse")
    private LocalDateTime dateAnalyse = LocalDateTime.now();

    @OneToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "publication_id", nullable = false, unique = true)
    private Publication publication;
}
