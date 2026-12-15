package com.example.springboot.service;

import java.io.IOException;
import java.time.Duration;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.atomic.AtomicBoolean;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Service;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import com.example.springboot.config.ExperimentStorageProperties;
import com.example.springboot.domain.LiveSnapshot;
import com.example.springboot.error.ApiException;
import com.example.springboot.live.LiveSnapshotSource;
import com.example.springboot.live.LiveSnapshotStream;

@Service
public class LiveMetricsService {

  private static final Logger LOGGER = LoggerFactory.getLogger(LiveMetricsService.class);

  private final LiveSnapshotSource snapshotSource;
  private final ExecutorService executor;
  private final Duration pollInterval;
  private final Duration timeout;

  public LiveMetricsService(
      LiveSnapshotSource snapshotSource,
      @Qualifier("liveMetricsExecutor") ExecutorService executor,
      ExperimentStorageProperties properties) {
    this.snapshotSource = snapshotSource;
    this.executor = executor;
    this.pollInterval = properties.getLivePollInterval();
    this.timeout = properties.getLiveTimeout();
    if (pollInterval.isNegative() || pollInterval.isZero()) {
      throw new IllegalArgumentException("db-workload.experiments.live-poll-interval must be positive");
    }
    if (timeout.isNegative()) {
      throw new IllegalArgumentException("db-workload.experiments.live-timeout cannot be negative");
    }
  }

  public Optional<SseEmitter> open(String experimentId, Long afterSequence) {
    LiveSnapshotStream stream;
    try {
      stream = snapshotSource.openStream(experimentId, afterSequence);
    } catch (IOException exception) {
      throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "LIVE_STREAM_FAILED",
          "The live snapshot file could not be opened.");
    }

    if (afterSequence != null) {
      Optional<LiveSnapshot> latest = snapshotSource.latest(experimentId);
      if (latest.isPresent()
          && latest.get().finalSnapshot()
          && latest.get().sequence() <= afterSequence) {
        closeQuietly(stream);
        return Optional.empty();
      }
    }

    SseEmitter emitter = new SseEmitter(timeout.toMillis());
    AtomicBoolean cancelled = new AtomicBoolean(false);
    emitter.onCompletion(() -> cancelled.set(true));
    emitter.onTimeout(() -> cancelled.set(true));
    emitter.onError(error -> cancelled.set(true));
    SnapshotSink sink = new SseSnapshotSink(emitter);
    try {
      executor.execute(() -> pump(stream, sink, cancelled, experimentId));
    } catch (RejectedExecutionException exception) {
      closeQuietly(stream);
      throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "LIVE_CAPACITY_EXHAUSTED",
          "Too many live streams are open; retry later.");
    }
    return Optional.of(emitter);
  }

  void pump(
      LiveSnapshotStream stream,
      SnapshotSink sink,
      AtomicBoolean cancelled,
      String experimentId) {
    try (stream) {
      while (!cancelled.get()) {
        List<LiveSnapshot> snapshots = stream.poll();
        for (LiveSnapshot snapshot : snapshots) {
          if (cancelled.get()) {
            return;
          }
          sink.send(snapshot);
        }
        if (stream.isFinished()) {
          if (!cancelled.get()) {
            sink.complete();
          }
          return;
        }
        if (snapshots.isEmpty()) {
          Thread.sleep(pollInterval.toMillis());
        }
      }
    } catch (InterruptedException exception) {
      Thread.currentThread().interrupt();
    } catch (IOException exception) {
      if (!cancelled.get()) {
        LOGGER.debug("Live stream for {} ended: {}", experimentId, exception.getMessage());
        sink.completeWithError(exception);
      }
    } catch (RuntimeException exception) {
      if (!cancelled.get()) {
        LOGGER.warn("Live stream for {} failed", experimentId, exception);
        sink.completeWithError(exception);
      }
    } finally {
      cancelled.set(true);
    }
  }

  private static void closeQuietly(LiveSnapshotStream stream) {
    try {
      stream.close();
    } catch (IOException ignored) {
      // The connection is already being abandoned.
    }
  }

  interface SnapshotSink {

    void send(LiveSnapshot snapshot) throws IOException;

    void complete();

    void completeWithError(Throwable error);
  }

  private static final class SseSnapshotSink implements SnapshotSink {

    private final SseEmitter emitter;

    private SseSnapshotSink(SseEmitter emitter) {
      this.emitter = emitter;
    }

    @Override
    public void send(LiveSnapshot snapshot) throws IOException {
      emitter.send(SseEmitter.event()
          .id(Long.toString(snapshot.sequence()))
          .name("snapshot")
          .data(snapshot.payload(), MediaType.APPLICATION_JSON));
    }

    @Override
    public void complete() {
      emitter.complete();
    }

    @Override
    public void completeWithError(Throwable error) {
      emitter.completeWithError(error);
    }
  }
}
