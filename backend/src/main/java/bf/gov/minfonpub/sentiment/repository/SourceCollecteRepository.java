package bf.gov.minfonpub.sentiment.repository;

import bf.gov.minfonpub.sentiment.entity.SourceCollecte;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.stereotype.Repository;
import java.util.List;
import java.util.Optional;

@Repository
public interface SourceCollecteRepository extends JpaRepository<SourceCollecte, Long> {
    @Query("SELECT s FROM SourceCollecte s LEFT JOIN FETCH s.eservice WHERE s.actif = true")
    List<SourceCollecte> findByActifTrue();
    @Query("SELECT s FROM SourceCollecte s LEFT JOIN FETCH s.eservice ORDER BY s.id ASC")
    List<SourceCollecte> findAllWithEservice();
    Optional<SourceCollecte> findByUrl(String url);
}
