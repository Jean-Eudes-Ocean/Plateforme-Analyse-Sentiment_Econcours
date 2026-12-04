package bf.gov.minfonpub.sentiment.controller;

import bf.gov.minfonpub.sentiment.dto.ConfigurationDTO;
import bf.gov.minfonpub.sentiment.entity.Configuration;
import bf.gov.minfonpub.sentiment.repository.CollecteJobRepository;
import bf.gov.minfonpub.sentiment.repository.ConfigurationRepository;
import bf.gov.minfonpub.sentiment.service.CollecteScheduler;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.*;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.stream.Collectors;

@CrossOrigin(origins = {"http://localhost:4200", "http://localhost", "http://localhost:80", "http://127.0.0.1:4200", "http://127.0.0.1", "http://127.0.0.1:80"}, maxAge = 3600)
@RestController
@RequestMapping("/api/admin/config")
@RequiredArgsConstructor
public class ConfigurationController {

    private final ConfigurationRepository configurationRepository;
    private final CollecteJobRepository collecteJobRepository;
    private final CollecteScheduler collecteScheduler;

    @GetMapping
    @PreAuthorize("hasRole('ADMIN')")
    public ResponseEntity<List<ConfigurationDTO>> getAllConfigurations() {
        List<ConfigurationDTO> dtos = configurationRepository.findAll().stream()
            .map(this::toDto)
            .collect(Collectors.toList());
        return ResponseEntity.ok(dtos);
    }

    @GetMapping("/presets")
    @PreAuthorize("hasRole('ADMIN')")
    public ResponseEntity<List<Map<String, Object>>> getSchedulePresets() {
        return ResponseEntity.ok(CollecteScheduler.SCHEDULE_PRESETS);
    }

    @PutMapping("/{id}")
    @PreAuthorize("hasRole('ADMIN')")
    public ResponseEntity<?> updateConfiguration(@PathVariable Long id, @RequestBody Map<String, Object> body) {
        Optional<Configuration> configOpt = configurationRepository.findById(id);
        if (configOpt.isEmpty()) {
            return ResponseEntity.notFound().build();
        }

        Configuration c = configOpt.get();
        if (body.containsKey("expressionCron")) {
            Object rawCron = body.get("expressionCron");
            if (!(rawCron instanceof String cronStr)) {
                return ResponseEntity.badRequest().body(Map.of("error", "Expression cron invalide."));
            }
            try {
                c.setExpressionCron(CollecteScheduler.validateAndNormalizeCron(cronStr));
            } catch (IllegalArgumentException e) {
                return ResponseEntity.badRequest().body(Map.of("error", e.getMessage()));
            }
        }

        if (body.containsKey("motsCles") && body.get("motsCles") instanceof String mk) {
            c.setMotsCles(mk);
        }
        if (body.containsKey("urlsCibles") && body.get("urlsCibles") instanceof String urls) {
            c.setUrlsCibles(urls);
        }
        if (body.containsKey("actif") && body.get("actif") instanceof Boolean actif) {
            c.setActif(actif);
            if (Boolean.TRUE.equals(actif)) {
                c.setEchecsConsecutifs(0);
            }
        }

        try {
            if (body.containsKey("budgetMensuelUsd") && body.get("budgetMensuelUsd") != null) {
                BigDecimal val = toPositiveBigDecimal(body.get("budgetMensuelUsd"), "budgetMensuelUsd", false);
                c.setBudgetMensuelUsd(val);
            }
            if (body.containsKey("budgetParCollecteUsd") && body.get("budgetParCollecteUsd") != null) {
                BigDecimal val = toPositiveBigDecimal(body.get("budgetParCollecteUsd"), "budgetParCollecteUsd", true);
                c.setBudgetParCollecteUsd(val);
            }
            if (body.containsKey("maxPostsParCollecte") && body.get("maxPostsParCollecte") != null) {
                c.setMaxPostsParCollecte(toPositiveInt(body.get("maxPostsParCollecte"), "maxPostsParCollecte"));
            }
            if (body.containsKey("maxCommentairesCollecte") && body.get("maxCommentairesCollecte") != null) {
                c.setMaxCommentairesCollecte(toPositiveInt(body.get("maxCommentairesCollecte"), "maxCommentairesCollecte"));
            }
            if (body.containsKey("deltaMinimum") && body.get("deltaMinimum") != null) {
                c.setDeltaMinimum(toPositiveInt(body.get("deltaMinimum"), "deltaMinimum"));
            }
            if (body.containsKey("fenetrePostsJours") && body.get("fenetrePostsJours") != null) {
                c.setFenetrePostsJours(toPositiveInt(body.get("fenetrePostsJours"), "fenetrePostsJours"));
            }
        } catch (IllegalArgumentException e) {
            return ResponseEntity.badRequest().body(Map.of("error", e.getMessage()));
        }

        configurationRepository.save(c);
        // T7 : reprogrammation dynamique à chaud sans redémarrage
        collecteScheduler.reprogrammer(c);
        return ResponseEntity.ok(toDto(c));
    }

    private ConfigurationDTO toDto(Configuration c) {
        LocalDateTime monthStart = LocalDate.now().withDayOfMonth(1).atStartOfDay();
        BigDecimal budgetMois = Optional.ofNullable(collecteJobRepository.sumCostSince(monthStart)).orElse(BigDecimal.ZERO);
        boolean budgetEpuise = c.getBudgetMensuelUsd() != null
            && c.getBudgetMensuelUsd().compareTo(BigDecimal.ZERO) > 0
            && budgetMois.compareTo(c.getBudgetMensuelUsd()) >= 0;
        int fails = c.getEchecsConsecutifs() != null ? c.getEchecsConsecutifs() : 0;

        ConfigurationDTO dto = new ConfigurationDTO();
        dto.setId(c.getId());
        dto.setMotsCles(c.getMotsCles());
        dto.setUrlsCibles(c.getUrlsCibles());
        dto.setExpressionCron(c.getExpressionCron());
        dto.setActif(c.getActif());
        dto.setDerniereExecution(c.getDerniereExecution());
        dto.setProchaineExecution(Boolean.TRUE.equals(c.getActif()) ? collecteScheduler.getProchaineExecution() : null);
        dto.setBudgetMensuelUsd(c.getBudgetMensuelUsd());
        dto.setBudgetParCollecteUsd(c.getBudgetParCollecteUsd());
        dto.setMaxPostsParCollecte(c.getMaxPostsParCollecte());
        dto.setMaxCommentairesCollecte(c.getMaxCommentairesCollecte());
        dto.setDeltaMinimum(c.getDeltaMinimum());
        dto.setFenetrePostsJours(c.getFenetrePostsJours());
        dto.setEchecsConsecutifs(fails);
        dto.setPlanificationSuspendue(fails >= 3 && !Boolean.TRUE.equals(c.getActif()));
        dto.setBudgetConsommeMoisUsd(budgetMois);
        dto.setBudgetEpuise(budgetEpuise);
        if (c.getEservice() != null) {
            dto.setEserviceId(c.getEservice().getId());
            dto.setNomService(c.getEservice().getNomService());
        }
        return dto;
    }

    private static BigDecimal toPositiveBigDecimal(Object raw, String field, boolean strictPositive) {
        try {
            BigDecimal val = new BigDecimal(String.valueOf(raw));
            if (strictPositive ? val.compareTo(BigDecimal.ZERO) <= 0 : val.compareTo(BigDecimal.ZERO) < 0) {
                throw new IllegalArgumentException(field + " doit être positif.");
            }
            return val;
        } catch (NumberFormatException e) {
            throw new IllegalArgumentException(field + " invalide.");
        }
    }

    private static int toPositiveInt(Object raw, String field) {
        if (raw instanceof Number n) {
            int val = n.intValue();
            if (val < 1) throw new IllegalArgumentException(field + " doit être >= 1.");
            return val;
        }
        try {
            int val = Integer.parseInt(String.valueOf(raw));
            if (val < 1) throw new IllegalArgumentException(field + " doit être >= 1.");
            return val;
        } catch (NumberFormatException e) {
            throw new IllegalArgumentException(field + " invalide.");
        }
    }
}
