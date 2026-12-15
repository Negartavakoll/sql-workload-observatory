package com.example.springboot.web;

import java.util.Optional;

import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import com.example.springboot.error.ApiException;
import com.example.springboot.service.LiveMetricsService;

@RestController
@RequestMapping("/api/experiments/{experimentId}")
public class LiveMetricsController {

  private final LiveMetricsService liveMetricsService;

  public LiveMetricsController(LiveMetricsService liveMetricsService) {
    this.liveMetricsService = liveMetricsService;
  }

  @GetMapping(value = "/live", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
  public ResponseEntity<SseEmitter> live(
      @PathVariable("experimentId") String experimentId,
      @RequestHeader(name = "Last-Event-ID", required = false) String lastEventId,
      @RequestParam(name = "afterSequence", required = false) Long afterSequence) {
    Long resumeAfter = resumeAfter(lastEventId, afterSequence);
    Optional<SseEmitter> emitter = liveMetricsService.open(experimentId, resumeAfter);
    if (emitter.isEmpty()) {
      return ResponseEntity.noContent().build();
    }
    return ResponseEntity.ok()
        .contentType(MediaType.TEXT_EVENT_STREAM)
        .cacheControl(CacheControl.noCache())
        .header("X-Accel-Buffering", "no")
        .body(emitter.get());
  }

  private static Long resumeAfter(String lastEventId, Long afterSequence) {
    if (lastEventId == null || lastEventId.isBlank()) {
      return afterSequence;
    }
    try {
      long parsed = Long.parseLong(lastEventId);
      if (parsed < 0) {
        throw new NumberFormatException();
      }
      return parsed;
    } catch (NumberFormatException exception) {
      throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_LAST_EVENT_ID",
          "Last-Event-ID must be a non-negative snapshot sequence.");
    }
  }
}
