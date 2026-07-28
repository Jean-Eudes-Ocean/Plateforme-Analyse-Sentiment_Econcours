package bf.gov.minfonpub.sentiment.repository;

import bf.gov.minfonpub.sentiment.entity.EService;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;
import java.util.Optional;

@Repository
public interface EServiceRepository extends JpaRepository<EService, Long> {
    Optional<EService> findByNomService(String nomService);
}
