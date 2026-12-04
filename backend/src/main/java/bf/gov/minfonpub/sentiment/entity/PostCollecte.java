package bf.gov.minfonpub.sentiment.entity;

import jakarta.persistence.*;
import lombok.Data;
import java.time.LocalDateTime;

@Data
@Entity
@Table(name = "post_collecte")
public class PostCollecte {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "source_id", nullable = false)
    private SourceCollecte source;

    @Column(name = "external_post_id", length = 150)
    private String externalPostId;

    @Column(name = "url", nullable = false, unique = true, columnDefinition = "TEXT")
    private String url;

    @Column(name = "publie_le")
    private LocalDateTime publieLe;

    @Column(name = "qualifie", nullable = false)
    private Boolean qualifie = false;

    @Column(name = "motif_rejet", length = 100)
    private String motifRejet;

    @Column(name = "compteur_fb_dernier", nullable = false)
    private Integer compteurFbDernier = 0;

    @Column(name = "derniere_verif_le")
    private LocalDateTime derniereVerifLe;

    @Column(name = "prochaine_verif_le")
    private LocalDateTime prochaineVerifLe;

    @Column(name = "intervalle_jours", nullable = false)
    private Integer intervalleJours = 1;

    @Column(name = "actif", nullable = false)
    private Boolean actif = true;
}
