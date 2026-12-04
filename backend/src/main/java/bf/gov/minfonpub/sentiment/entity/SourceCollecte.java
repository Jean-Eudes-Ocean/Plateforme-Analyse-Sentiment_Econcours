package bf.gov.minfonpub.sentiment.entity;

import jakarta.persistence.*;
import lombok.Data;

@Data
@Entity
@Table(name = "source_collecte")
public class SourceCollecte {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "eservice_id")
    private EService eservice;

    @Column(name = "type", nullable = false, length = 10)
    private String type; // PAGE, GROUPE

    @Column(name = "nom", nullable = false, length = 100)
    private String nom;

    @Column(name = "url", nullable = false, unique = true, columnDefinition = "TEXT")
    private String url;

    @Column(name = "fournisseur", nullable = false, length = 10)
    private String fournisseur = "APIFY"; // APIFY, GRAPH_API

    @Column(name = "actif", nullable = false)
    private Boolean actif = true;
}
