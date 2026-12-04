package bf.gov.minfonpub.sentiment.repository;

import bf.gov.minfonpub.sentiment.entity.Publication;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.stereotype.Repository;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

@Repository
public interface PublicationRepository extends JpaRepository<Publication, Long> {

    // Utilisé par le tableau de bord (limité à 20)
    List<Publication> findTop20ByOrderByDateCollecteDesc();

    // Nouvelle : pagination pour le bouton "Afficher plus"
    Page<Publication> findAllByOrderByDateCollecteDesc(Pageable pageable);

    @Query("SELECT p.eservice.nomService as service, a.polarite as polarite, COUNT(a) as count " +
           "FROM Publication p JOIN p.analyseSentiment a " +
           "GROUP BY p.eservice.nomService, a.polarite " +
           "ORDER BY p.eservice.nomService")
    List<Object[]> countSentimentByEService();

    @Query("SELECT a.polarite as polarite, COUNT(a) as count " +
           "FROM AnalyseSentiment a GROUP BY a.polarite")
    List<Object[]> countGlobalSentiment();

    @Query("SELECT p.plateforme, COUNT(p) FROM Publication p GROUP BY p.plateforme")
    List<Object[]> countByPlateforme();

    @Query("SELECT CAST(p.dateCollecte AS date), COUNT(p) FROM Publication p GROUP BY CAST(p.dateCollecte AS date) ORDER BY CAST(p.dateCollecte AS date)")
    List<Object[]> countByDateCollecte();

    @Query("SELECT CAST(p.dateCollecte AS date), a.polarite, COUNT(p) " +
           "FROM Publication p JOIN p.analyseSentiment a " +
           "GROUP BY CAST(p.dateCollecte AS date), a.polarite " +
           "ORDER BY CAST(p.dateCollecte AS date)")
    List<Object[]> countSentimentByDate();

    @Query("SELECT a.sujet, COUNT(a) FROM Publication p JOIN p.analyseSentiment a " +
           "WHERE a.polarite = 'NEGATIF' AND a.sujet IS NOT NULL AND a.sujet != 'GENERAL' " +
           "GROUP BY a.sujet ORDER BY COUNT(a) DESC")
    List<Object[]> countNegativeAspects();

    @Query("SELECT a.sujet, COUNT(a) FROM Publication p JOIN p.analyseSentiment a " +
           "WHERE a.sujet IS NOT NULL GROUP BY a.sujet ORDER BY COUNT(a) DESC")
    List<Object[]> countAllAspects();

    long countByAnalyseSentimentIsNotNull();

    boolean existsByExternalId(String externalId);

    @Query("SELECT p.externalId FROM Publication p WHERE p.externalId IN :externalIds")
    List<String> findExistingExternalIds(@org.springframework.data.repository.query.Param("externalIds") java.util.Collection<String> externalIds);

    Optional<Publication> findByExternalId(String externalId);

    boolean existsByContenuBrut(String contenuBrut);

    @Query("SELECT p FROM Publication p LEFT JOIN p.analyseSentiment a WHERE " +
           "(:service = 'ALL' OR p.eservice.nomService = :service) AND " +
           "(cast(:startDate as timestamp) IS NULL OR COALESCE(p.datePublication, p.dateCollecte) >= :startDate) AND " +
           "(:sentiment = 'ALL' OR a.polarite = :sentiment) " +
           "ORDER BY p.dateCollecte DESC")
    List<Publication> findWithFilters(
        @org.springframework.data.repository.query.Param("service") String service,
        @org.springframework.data.repository.query.Param("startDate") LocalDateTime startDate,
        @org.springframework.data.repository.query.Param("sentiment") String sentiment
    );

    @Query("SELECT p FROM Publication p LEFT JOIN p.analyseSentiment a WHERE " +
           "(:service = 'ALL' OR p.eservice.nomService = :service) AND " +
           "(:sentiment = 'ALL' OR a.polarite = :sentiment) AND " +
           "(cast(:startDate as timestamp) IS NULL OR COALESCE(p.datePublication, p.dateCollecte) >= :startDate) " +
           "ORDER BY p.dateCollecte DESC")
    Page<Publication> findWithFiltersPageable(
        @org.springframework.data.repository.query.Param("service") String service,
        @org.springframework.data.repository.query.Param("sentiment") String sentiment,
        @org.springframework.data.repository.query.Param("startDate") LocalDateTime startDate,
        Pageable pageable
    );

    // Publications des N dernières minutes (pour le badge "NOUVEAU")
    @Query("SELECT p FROM Publication p WHERE p.dateCollecte >= :since ORDER BY p.dateCollecte DESC")
    List<Publication> findRecentSince(
        @org.springframework.data.repository.query.Param("since") LocalDateTime since
    );

    @Query("SELECT p.contenuBrut FROM Publication p JOIN p.analyseSentiment a WHERE " +
           "(:service = 'ALL' OR p.eservice.nomService = :service) AND " +
           "(:polarite = 'ALL' OR a.polarite = :polarite) " +
           "ORDER BY p.dateCollecte DESC")
    List<String> findTextsForWordCloud(
        @org.springframework.data.repository.query.Param("service") String service,
        @org.springframework.data.repository.query.Param("polarite") String polarite,
        Pageable pageable
    );
}
