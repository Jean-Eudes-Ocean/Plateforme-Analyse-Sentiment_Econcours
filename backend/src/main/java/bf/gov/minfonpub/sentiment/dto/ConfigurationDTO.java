package bf.gov.minfonpub.sentiment.dto;

import lombok.Data;
import java.time.LocalDateTime;

@Data
public class ConfigurationDTO {
    private Long id;
    private String motsCles;
    private String urlsCibles;
    private String expressionCron;
    private Boolean actif;
    private LocalDateTime derniereExecution;
    private Long eserviceId;
    private String nomService;
}
