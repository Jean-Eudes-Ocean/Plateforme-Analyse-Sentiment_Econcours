package bf.gov.minfonpub.sentiment.entity;

import jakarta.persistence.*;
import lombok.Data;
import java.time.LocalDateTime;

@Data
@Entity
@Table(name = "eservice")
public class EService {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "nom_service", nullable = false, unique = true, length = 100)
    private String nomService;

    @Column(columnDefinition = "TEXT")
    private String description;

    @Column(name = "date_ajout")
    private LocalDateTime dateAjout = LocalDateTime.now();
}
