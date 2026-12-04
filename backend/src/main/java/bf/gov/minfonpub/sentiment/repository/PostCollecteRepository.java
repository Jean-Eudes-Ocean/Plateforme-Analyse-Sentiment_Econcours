package bf.gov.minfonpub.sentiment.repository;

import bf.gov.minfonpub.sentiment.entity.PostCollecte;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

@Repository
public interface PostCollecteRepository extends JpaRepository<PostCollecte, Long> {
    @Query("SELECT p FROM PostCollecte p LEFT JOIN FETCH p.source WHERE p.url = :url")
    Optional<PostCollecte> findByUrl(@Param("url") String url);

    @Query("SELECT p FROM PostCollecte p LEFT JOIN FETCH p.source WHERE p.qualifie = true AND p.actif = true " +
           "AND (p.prochaineVerifLe IS NULL OR p.prochaineVerifLe <= :now)")
    List<PostCollecte> findEligibleForCheck(@Param("now") LocalDateTime now);

    @Query("SELECT COALESCE(p.motifRejet, 'Non qualifié'), COUNT(p) FROM PostCollecte p " +
           "WHERE p.qualifie = false GROUP BY COALESCE(p.motifRejet, 'Non qualifié') ORDER BY COUNT(p) DESC")
    List<Object[]> countRejectedPostsByReason();

    long countByQualifieTrueAndActifTrue();
}
