package bf.gov.minfonpub.sentiment.repository;

import bf.gov.minfonpub.sentiment.entity.Configuration;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.Optional;

@Repository
public interface ConfigurationRepository extends JpaRepository<Configuration, Long> {
    Optional<Configuration> findByEserviceId(Long eserviceId);
}
