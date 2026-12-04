package bf.gov.minfonpub.sentiment.repository;

import bf.gov.minfonpub.sentiment.entity.CollecteJob;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

@Repository
public interface CollecteJobRepository extends JpaRepository<CollecteJob, Long> {
    Optional<CollecteJob> findFirstByStatutOrderByDebutLeDesc(String statut);
    Optional<CollecteJob> findTopByOrderByDebutLeDesc();
    List<CollecteJob> findTop20ByOrderByDebutLeDesc();

    @Query("SELECT COALESCE(SUM(j.coutUsd), 0) FROM CollecteJob j WHERE j.debutLe >= :monthStart")
    BigDecimal sumCostSince(@Param("monthStart") LocalDateTime monthStart);

    @Modifying
    @Transactional
    @Query("UPDATE CollecteJob j SET j.statut = 'INTERROMPUE', j.finLe = :now, j.message = :message " +
           "WHERE j.statut = 'EN_COURS'")
    int markInterruptedJobs(@Param("now") LocalDateTime now, @Param("message") String message);
}
