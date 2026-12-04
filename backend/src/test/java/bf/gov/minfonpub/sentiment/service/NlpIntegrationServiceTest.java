package bf.gov.minfonpub.sentiment.service;

import bf.gov.minfonpub.sentiment.entity.EService;
import bf.gov.minfonpub.sentiment.entity.Publication;
import bf.gov.minfonpub.sentiment.repository.EServiceRepository;
import bf.gov.minfonpub.sentiment.repository.PublicationRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.api.io.TempDir;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.web.client.RestTemplate;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

@ExtendWith(MockitoExtension.class)
class NlpIntegrationServiceTest {

    @Mock
    private PublicationRepository publicationRepository;

    @Mock
    private EServiceRepository eServiceRepository;

    @Mock
    private RestTemplate restTemplate;

    private NlpIntegrationService service;
    private EService econcours;

    @BeforeEach
    void setUp() {
        service = new NlpIntegrationService(publicationRepository, eServiceRepository, restTemplate);
        ReflectionTestUtils.setField(service, "nlpServiceUrl", "http://nlp-api:5000");

        econcours = new EService();
        econcours.setId(1L);
        econcours.setNomService("e-Concours");
    }

    @Test
    @SuppressWarnings("unchecked")
    void batchDeduplication2250CommentsUsesChunkedInQueryAndNeverQueriesPerRow() {
        when(eServiceRepository.findByNomService("e-Concours")).thenReturn(Optional.of(econcours));

        int total = 2250;
        Set<String> alreadyInDb = new HashSet<>();
        List<Map<String, Object>> comments = new ArrayList<>(total);
        for (int i = 0; i < total; i++) {
            String extId = "cid_" + i;
            if (i < 500) {
                alreadyInDb.add(extId);
            }
            Map<String, Object> row = new HashMap<>();
            row.put("id", extId);
            row.put("text", "Commentaire citoyen numéro " + i + " sur e-Concours.");
            row.put("source", "facebook");
            row.put("page", "Fonction Publique");
            row.put("author", "Citoyen " + i);
            row.put("post_url", "https://www.facebook.com/FonctionPublique.bf/posts/123");
            row.put("date", "2026-10-20T10:00:00Z");
            comments.add(row);
        }

        when(publicationRepository.findExistingExternalIds(anyCollection())).thenAnswer(invocation -> {
            Collection<String> queried = invocation.getArgument(0);
            List<String> matches = new ArrayList<>();
            for (String id : queried) {
                if (alreadyInDb.contains(id)) {
                    matches.add(id);
                }
            }
            return matches;
        });

        when(restTemplate.postForObject(eq("http://nlp-api:5000/predict/batch"), anyMap(), eq(Map.class)))
            .thenAnswer(invocation -> {
                Map<String, Object> body = invocation.getArgument(1);
                List<String> texts = (List<String>) body.get("texts");
                List<Map<String, Object>> results = new ArrayList<>(texts.size());
                for (int i = 0; i < texts.size(); i++) {
                    results.add(Map.of("sentiment", "POSITIF", "confidence", 0.9, "sujet", "plateforme"));
                }
                return Map.of("results", results);
            });

        when(publicationRepository.saveAll(anyList())).thenAnswer(invocation -> invocation.getArgument(0));

        NlpIntegrationService.ImportSummary summary = service.importResultFromComments(comments, "e-Concours");

        assertEquals(2250, summary.totalChecked());
        assertEquals(1750, summary.importedCount());
        assertEquals(500, summary.duplicateCount());

        // Dédoublonnage groupé par lots de 500 : exactement 5 requêtes SELECT au lieu de 2250
        verify(publicationRepository, times(5)).findExistingExternalIds(anyCollection());
        verify(publicationRepository, never()).existsByExternalId(any());
        verify(publicationRepository, never()).existsByContenuBrut(any());

        // 1750 nouveaux commentaires / lots de 50 = 35 appels /predict/batch et 35 saveAll
        verify(restTemplate, times(35)).postForObject(eq("http://nlp-api:5000/predict/batch"), anyMap(), eq(Map.class));
        verify(restTemplate, never()).postForObject(eq("http://nlp-api:5000/predict"), anyMap(), eq(Map.class));
        verify(publicationRepository, times(35)).saveAll(anyList());
        verify(eServiceRepository, times(1)).findByNomService("e-Concours");
    }

    @Test
    @SuppressWarnings("unchecked")
    void identicalCommentTextFromTwoAuthorsWithoutNativeIdAreBothImported_T10() {
        when(eServiceRepository.findByNomService("e-Concours")).thenReturn(Optional.of(econcours));
        when(publicationRepository.findExistingExternalIds(anyCollection())).thenReturn(Collections.emptyList());

        Map<String, Object> c1 = Map.of(
            "text", "Merci beaucoup pour votre aide",
            "author", "Moussa",
            "post_url", "https://www.facebook.com/FonctionPublique.bf/posts/999",
            "date", "2026-10-20T12:00:00Z",
            "source", "facebook",
            "page", "Fonction Publique"
        );
        Map<String, Object> c2 = Map.of(
            "text", "Merci beaucoup pour votre aide",
            "author", "Fatimata",
            "post_url", "https://www.facebook.com/FonctionPublique.bf/posts/999",
            "date", "2026-10-20T12:00:00Z",
            "source", "facebook",
            "page", "Fonction Publique"
        );

        when(restTemplate.postForObject(eq("http://nlp-api:5000/predict/batch"), anyMap(), eq(Map.class)))
            .thenReturn(Map.of("results", List.of(
                Map.of("sentiment", "POSITIF", "confidence", 0.95, "sujet", "GENERAL"),
                Map.of("sentiment", "POSITIF", "confidence", 0.95, "sujet", "GENERAL")
            )));
        when(publicationRepository.saveAll(anyList())).thenAnswer(invocation -> invocation.getArgument(0));

        NlpIntegrationService.ImportSummary summary = service.importResultFromComments(List.of(c1, c2), "e-Concours");

        assertEquals(2, summary.totalChecked());
        assertEquals(2, summary.importedCount());
        assertEquals(0, summary.duplicateCount());
        verify(publicationRepository, never()).existsByContenuBrut(any());

        ArgumentCaptor<List<Publication>> captor = ArgumentCaptor.forClass(List.class);
        verify(publicationRepository).saveAll(captor.capture());
        List<Publication> saved = captor.getValue();
        assertEquals(2, saved.size());
        assertNotEquals(saved.get(0).getExternalId(), saved.get(1).getExternalId());
        assertTrue(saved.get(0).getExternalId().startsWith("fb_"));
        assertTrue(saved.get(1).getExternalId().startsWith("fb_"));

        // Rejouer exactement c1 -> même SHA-256 déterministe -> détecté comme doublon
        when(publicationRepository.findExistingExternalIds(anyCollection()))
            .thenReturn(List.of(saved.get(0).getExternalId()));
        NlpIntegrationService.ImportSummary replay = service.importResultFromComments(List.of(c1), "e-Concours");
        assertEquals(1, replay.totalChecked());
        assertEquals(0, replay.importedCount());
        assertEquals(1, replay.duplicateCount());
    }

    @Test
    @SuppressWarnings("unchecked")
    void intraBatchDuplicatesAndConstraintConflictFallbackKeepValidItems() {
        when(eServiceRepository.findByNomService("e-Concours")).thenReturn(Optional.of(econcours));
        when(publicationRepository.findExistingExternalIds(anyCollection())).thenReturn(Collections.emptyList());

        Map<String, Object> first = Map.of("id", "id_1", "text", "Impossible de payer 792 F sur Orange Money");
        Map<String, Object> dupInPayload = Map.of("id", "id_1", "text", "Impossible de payer 792 F sur Orange Money");
        Map<String, Object> second = Map.of("id", "id_2", "text", "Le site e-Concours affiche une erreur 500");

        when(restTemplate.postForObject(eq("http://nlp-api:5000/predict/batch"), anyMap(), eq(Map.class)))
            .thenReturn(Map.of("results", List.of(
                Map.of("sentiment", "NEGATIF", "confidence", 0.88, "sujet", "paiement"),
                Map.of("sentiment", "NEGATIF", "confidence", 0.91, "sujet", "plateforme")
            )));
        when(publicationRepository.saveAll(anyList())).thenThrow(new DataIntegrityViolationException("duplicate key"));
        when(publicationRepository.save(argThat(p -> p != null && "id_1".equals(p.getExternalId()))))
            .thenThrow(new DataIntegrityViolationException("duplicate key"));
        when(publicationRepository.save(argThat(p -> p != null && "id_2".equals(p.getExternalId()))))
            .thenAnswer(inv -> inv.getArgument(0));

        NlpIntegrationService.ImportSummary summary =
            service.importResultFromComments(List.of(first, dupInPayload, second), "e-Concours");

        assertEquals(3, summary.totalChecked());
        assertEquals(1, summary.importedCount());
        assertEquals(1, summary.duplicateCount());
        verify(publicationRepository, times(2)).save(any(Publication.class));
    }

    @Test
    @SuppressWarnings("unchecked")
    void csvImportWithMissingIdsUsesCompositeHashAndBatchDedup(@TempDir Path tempDir) throws Exception {
        when(eServiceRepository.findByNomService("e-Concours")).thenReturn(Optional.of(econcours));
        when(publicationRepository.findExistingExternalIds(anyCollection())).thenReturn(Collections.emptyList());

        Path csv = tempDir.resolve("comments.csv");
        String csvContent = String.join("\n",
            "id,text,source,page,date,author,likes,post_url,is_reply,replies_count",
            ",\"Merci beaucoup\nsur le portail\",facebook,AgreBurkinaFaso,2026-10-20T14:00:00Z,Issa,2,https://www.facebook.com/AgreBurkinaFaso/posts/1,false,0",
            ",\"Merci beaucoup\nsur le portail\",facebook,AgreBurkinaFaso,2026-10-20T14:00:00Z,Amina,1,https://www.facebook.com/AgreBurkinaFaso/posts/1,false,0"
        );
        Files.writeString(csv, csvContent, StandardCharsets.UTF_8);

        when(restTemplate.postForObject(eq("http://nlp-api:5000/predict/batch"), anyMap(), eq(Map.class)))
            .thenReturn(Map.of("results", List.of(
                Map.of("sentiment", "POSITIF", "confidence", 0.9, "sujet", "plateforme"),
                Map.of("sentiment", "POSITIF", "confidence", 0.9, "sujet", "plateforme")
            )));
        when(publicationRepository.saveAll(anyList())).thenAnswer(invocation -> invocation.getArgument(0));

        NlpIntegrationService.ImportSummary summary = service.importResultFromCsv(csv.toString(), "e-Concours");

        assertEquals(2, summary.totalChecked());
        assertEquals(2, summary.importedCount());
        assertEquals(0, summary.duplicateCount());
        verify(publicationRepository, times(1)).findExistingExternalIds(anyCollection());
        verify(publicationRepository, never()).existsByContenuBrut(any());
    }
}
