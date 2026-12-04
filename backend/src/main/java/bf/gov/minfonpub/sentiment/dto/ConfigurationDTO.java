package bf.gov.minfonpub.sentiment.dto;

import lombok.Data;
import java.math.BigDecimal;
import java.time.LocalDateTime;

@Data
public class ConfigurationDTO {
    private Long id;
    private String motsCles;
    private String urlsCibles;
    private String expressionCron;
    private Boolean actif;
    private LocalDateTime derniereExecution;
    private LocalDateTime prochaineExecution;
    private Long eserviceId;
    private String nomService;
    private BigDecimal budgetMensuelUsd;
    private BigDecimal budgetParCollecteUsd;
    private Integer maxPostsParCollecte;
    private Integer maxCommentairesCollecte;
    private Integer deltaMinimum;
    private Integer fenetrePostsJours;
    private Integer echecsConsecutifs;
    private Boolean planificationSuspendue;
    private BigDecimal budgetConsommeMoisUsd;
    private Boolean budgetEpuise;
}
