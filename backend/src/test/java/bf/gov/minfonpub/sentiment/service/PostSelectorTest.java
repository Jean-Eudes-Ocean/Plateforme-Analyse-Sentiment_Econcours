package bf.gov.minfonpub.sentiment.service;

import bf.gov.minfonpub.sentiment.entity.PostCollecte;
import bf.gov.minfonpub.sentiment.entity.RegleFiltrage;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.time.LocalDateTime;
import java.util.*;

import static org.junit.jupiter.api.Assertions.*;

class PostSelectorTest {

    private PostSelector selector;
    private List<RegleFiltrage> postRules;
    private List<RegleFiltrage> commentRules;

    @BeforeEach
    void setUp() {
        selector = new PostSelector();
        postRules = List.of(
            rule("POST", "INCLURE", "econcours.gov.bf", false, "Mot-clé e-Concours"),
            rule("POST", "INCLURE", "inscription en ligne", false, "Mot-clé inscription"),
            rule("POST", "INCLURE", "792", false, "Mot-clé frais 792 F"),
            rule("POST", "EXCLURE", "décoration", false, "Hors sujet : décoration"),
            rule("POST", "EXCLURE", "conseil des ministres", false, "Hors sujet : conseil des ministres"),
            rule("POST", "EXCLURE", "épreuves physiques", false, "Hors sujet : épreuves physiques")
        );
        commentRules = List.of(
            rule("COMMENTAIRE", "LONGUEUR_MIN", "8", false, "Trop court"),
            rule("COMMENTAIRE", "EXCLURE", "^(amen|que dieu vous benisse|dieu merci|inchallah)[.!\\s]*$", true, "Prière isolée"),
            rule("COMMENTAIRE", "SPAM", "\\b(pr[êe]t d'argent|crypto|bitcoin|disponible [àa] ouaga|prix en pv)\\b", true, "Spam commercial")
        );
    }

    @Test
    void evaluatePostQualificationRejectsOffTopicAndExplainsReason_T8() {
        var deco = selector.evaluatePostQualification("Cérémonie de décoration des agents méritants du ministère.", postRules);
        assertFalse(deco.qualifie());
        assertEquals("Hors sujet : décoration", deco.motifRejet());

        var cm = selector.evaluatePostQualification("Compte rendu du conseil des ministres de cette semaine.", postRules);
        assertFalse(cm.qualifie());
        assertEquals("Hors sujet : conseil des ministres", cm.motifRejet());

        var valid = selector.evaluatePostQualification("Ouverture de l'inscription en ligne sur econcours.gov.bf !", postRules);
        assertTrue(valid.qualifie());
        assertNull(valid.motifRejet());
    }

    @Test
    void selectTargetsHandlesNoDeltaAndSinglePostDelta_T1_T2_T3() {
        LocalDateTime now = LocalDateTime.now();
        PostCollecte postA = post("https://fb.com/postA", true, 10, now.minusDays(1));
        PostCollecte postB = post("https://fb.com/postB", true, 20, now.minusDays(1));
        PostCollecte offTopic = post("https://fb.com/postC", false, 0, null);

        // T1 / T3 : aucun nouveau commentaire -> aucune cible
        var noNew = selector.selectTargets(
            List.of(postA, postB, offTopic),
            Map.of("https://fb.com/postA", 10, "https://fb.com/postB", 20, "https://fb.com/postC", 50),
            1, 10, true
        );
        assertTrue(noNew.isEmpty());

        // T2 : 1 nouveau commentaire sur postA uniquement -> seul postA sélectionné
        var singleDelta = selector.selectTargets(
            List.of(postA, postB, offTopic),
            Map.of("https://fb.com/postA", 11, "https://fb.com/postB", 20, "https://fb.com/postC", 50),
            1, 10, true
        );
        assertEquals(1, singleDelta.size());
        assertEquals("https://fb.com/postA", singleDelta.get(0).post().getUrl());
        assertEquals(1, singleDelta.get(0).delta());
        assertEquals(7, selector.computeResultsLimit(singleDelta, 150)); // ceil(1*1.3)+5 = 7

        PostCollecte neverScraped = post("https://fb.com/postD", true, 20, null);
        var backlog = selector.selectTargets(List.of(neverScraped), Map.of(), 5, 10, true);
        assertEquals(1, backlog.size());
        assertEquals(31, selector.computeResultsLimit(backlog, 150)); // ceil(20*1.3)+5 = 31
    }

    @Test
    void filterCommentsRetainsLegitimateCitizenCommentsAndBlocksMultiSignalSpam_T9() {
        List<Map<String, Object>> comments = List.of(
            Map.of("id", "1", "text", "Contactez-moi sur WhatsApp, mon paiement de 792 F est bloqué"),
            Map.of("id", "2", "text", "C'est une belle opportunité pour les jeunes"),
            Map.of("id", "3", "text", "Merci @Paul pour l'aide sur le paiement 792 F"),
            Map.of("id", "4", "text", "Que Dieu vous benisse"),
            Map.of("id", "5", "text", "Vente de terrains, écrivez sur WhatsApp au 70 12 34 56 pour le tarif"),
            Map.of("id", "6", "text", "Ok")
        );

        PostSelector.FilterCommentsResult result = selector.filterComments(comments, commentRules);

        assertEquals(3, result.accepted().size());
        assertEquals(3, result.rejectedCount());
        assertEquals(1, result.rejectionsByReason().get("Prière isolée"));
        assertEquals(1, result.rejectionsByReason().get("Spam commercial"));
        assertEquals(1, result.rejectionsByReason().get("Trop court"));
    }

    private static RegleFiltrage rule(String portee, String action, String motif, boolean regex, String libelle) {
        RegleFiltrage r = new RegleFiltrage();
        r.setPortee(portee);
        r.setAction(action);
        r.setMotif(motif);
        r.setEstRegex(regex);
        r.setLibelle(libelle);
        r.setActif(true);
        return r;
    }

    private static PostCollecte post(String url, boolean qualifie, int count, LocalDateTime lastCheck) {
        PostCollecte p = new PostCollecte();
        p.setUrl(url);
        p.setQualifie(qualifie);
        p.setActif(true);
        p.setCompteurFbDernier(count);
        p.setDerniereVerifLe(lastCheck);
        return p;
    }
}
