package bf.gov.minfonpub.sentiment.entity;

import jakarta.persistence.*;
import lombok.Data;
import java.time.LocalDateTime;

@Data
@Entity
@Table(name = "publication")
public class Publication {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "contenu_brut", nullable = false, columnDefinition = "TEXT")
    private String contenuBrut;

    @Column(name = "plateforme", nullable = false, length = 50)
    private String plateforme;

    @Column(name = "date_publication", nullable = false)
    private LocalDateTime datePublication;

    @Column(name = "date_collecte")
    private LocalDateTime dateCollecte = LocalDateTime.now();

    @Column(name = "external_id", length = 150, unique = true)
    private String externalId;

    @Column(name = "auteur", length = 150)
    private String auteur;

    @Column(name = "likes")
    private Integer likes = 0;

    @Column(name = "is_reply")
    private Boolean isReply = false;

    @Column(name = "replies_count")
    private Integer repliesCount = 0;

    @Column(name = "url_origine", columnDefinition = "TEXT")
    private String urlOrigine;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "eservice_id", nullable = false)
    private EService eservice;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "post_collecte_id")
    private PostCollecte postCollecte;

    @OneToOne(mappedBy = "publication", cascade = CascadeType.ALL, fetch = FetchType.LAZY)
    private AnalyseSentiment analyseSentiment;
}
