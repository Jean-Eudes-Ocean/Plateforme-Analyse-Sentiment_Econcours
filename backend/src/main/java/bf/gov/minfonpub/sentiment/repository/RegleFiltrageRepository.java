package bf.gov.minfonpub.sentiment.repository;

import bf.gov.minfonpub.sentiment.entity.RegleFiltrage;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;
import java.util.List;

@Repository
public interface RegleFiltrageRepository extends JpaRepository<RegleFiltrage, Long> {
    List<RegleFiltrage> findByActifTrue();
    List<RegleFiltrage> findByPorteeAndActifTrue(String portee);
    List<RegleFiltrage> findAllByOrderByPorteeAscActionAscIdAsc();
}
