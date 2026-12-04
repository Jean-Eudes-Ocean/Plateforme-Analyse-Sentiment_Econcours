package bf.gov.minfonpub.sentiment.service;

import org.springframework.stereotype.Service;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.util.Map;
import java.util.concurrent.CopyOnWriteArrayList;

/**
 * Diffusion temps réel des événements SSE (scrape_status, data_updated, init)
 * vers les clients du tableau de bord et de l'administration.
 */
@Service
public class SseBroadcastService {

    private final CopyOnWriteArrayList<SseEmitter> emitters = new CopyOnWriteArrayList<>();

    public SseEmitter register(long totalPublications, String currentScrapeStatus) {
        SseEmitter emitter = new SseEmitter(180_000L);
        emitters.add(emitter);

        emitter.onCompletion(() -> emitters.remove(emitter));
        emitter.onTimeout(() -> {
            emitter.complete();
            emitters.remove(emitter);
        });
        emitter.onError(e -> emitters.remove(emitter));

        try {
            emitter.send(SseEmitter.event().name("init").data(Map.of(
                "type", "INIT",
                "timestamp", System.currentTimeMillis(),
                "totalPublications", totalPublications,
                "scrapeStatus", currentScrapeStatus != null ? currentScrapeStatus : "IDLE"
            )));
        } catch (Exception ignore) {}

        return emitter;
    }

    public void broadcast(String eventName, Object data) {
        for (SseEmitter emitter : emitters) {
            try {
                emitter.send(SseEmitter.event().name(eventName).data(data));
            } catch (Exception e) {
                emitters.remove(emitter);
            }
        }
    }
}
