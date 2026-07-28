package bf.gov.minfonpub.sentiment.controller;

import bf.gov.minfonpub.sentiment.dto.ConfigurationDTO;
import bf.gov.minfonpub.sentiment.entity.Configuration;
import bf.gov.minfonpub.sentiment.repository.ConfigurationRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;

@CrossOrigin(origins = "http://localhost:4200", maxAge = 3600)
@RestController
@RequestMapping("/api/admin/config")
@RequiredArgsConstructor
public class ConfigurationController {

    private final ConfigurationRepository configurationRepository;

    @GetMapping
    @PreAuthorize("hasRole('ADMIN')")
    public ResponseEntity<List<ConfigurationDTO>> getAllConfigurations() {
        List<ConfigurationDTO> dtos = configurationRepository.findAll().stream().map(c -> {
            ConfigurationDTO dto = new ConfigurationDTO();
            dto.setId(c.getId());
            dto.setMotsCles(c.getMotsCles());
            dto.setUrlsCibles(c.getUrlsCibles());
            dto.setExpressionCron(c.getExpressionCron());
            dto.setActif(c.getActif());
            dto.setDerniereExecution(c.getDerniereExecution());
            if (c.getEservice() != null) {
                dto.setEserviceId(c.getEservice().getId());
                dto.setNomService(c.getEservice().getNomService());
            }
            return dto;
        }).collect(Collectors.toList());

        return ResponseEntity.ok(dtos);
    }

    @PutMapping("/{id}")
    @PreAuthorize("hasRole('ADMIN')")
    public ResponseEntity<?> updateConfiguration(@PathVariable Long id, @RequestBody Map<String, Object> body) {
        return configurationRepository.findById(id).map(c -> {
            if (body.containsKey("motsCles")) c.setMotsCles((String) body.get("motsCles"));
            if (body.containsKey("urlsCibles")) c.setUrlsCibles((String) body.get("urlsCibles"));
            if (body.containsKey("expressionCron")) c.setExpressionCron((String) body.get("expressionCron"));
            if (body.containsKey("actif")) c.setActif((Boolean) body.get("actif"));
            
            configurationRepository.save(c);

            ConfigurationDTO dto = new ConfigurationDTO();
            dto.setId(c.getId());
            dto.setMotsCles(c.getMotsCles());
            dto.setUrlsCibles(c.getUrlsCibles());
            dto.setExpressionCron(c.getExpressionCron());
            dto.setActif(c.getActif());
            dto.setDerniereExecution(c.getDerniereExecution());
            if (c.getEservice() != null) {
                dto.setEserviceId(c.getEservice().getId());
                dto.setNomService(c.getEservice().getNomService());
            }
            return ResponseEntity.ok(dto);
        }).orElse(ResponseEntity.notFound().build());
    }
}
