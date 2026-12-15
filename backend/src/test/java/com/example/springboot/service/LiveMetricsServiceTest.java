package com.example.springboot.service;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.time.Duration;
import java.util.ArrayDeque;
import java.util.Deque;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

import com.example.springboot.config.ExperimentStorageProperties;
import com.example.springboot.domain.LiveSnapshot;
import com.example.springboot.live.LiveSnapshotCodec;
import com.example.springboot.live.LiveSnapshotSource;
import com.example.springboot.live.LiveSnapshotStream;
import com.example.springboot.support.TestFixtures;

import tools.jackson.databind.json.JsonMapper;

class LiveMetricsServiceTest {

  private final ExecutorService executor = Executors.newSingleThreadExecutor();
  private final LiveSnapshotCodec codec = new LiveSnapshotCodec(new JsonMapper());

  @AfterEach
  void shutdownExecutor() {
    executor.shutdownNow();
  }

  @Test
  void sendsMultipleSnapshotsAndCompletesOnTheFinalSnapshot() {
    LiveSnapshot first = snapshot(1, false, "running");
    LiveSnapshot last = snapshot(2, true, "completed");
    FakeStream stream = new FakeStream(first, last);
    RecordingSink sink = new RecordingSink(false);
    AtomicBoolean cancelled = new AtomicBoolean(false);

    service(new FakeSource(Optional.empty(), stream)).pump(stream, sink, cancelled, "run");

    assertThat(sink.snapshots).extracting(LiveSnapshot::sequence).containsExactly(1L, 2L);
    assertThat(sink.completed).isTrue();
    assertThat(sink.error).isNull();
    assertThat(stream.closed).isTrue();
  }

  @Test
  void aFailedSseSendStopsReadingAndClosesTheStream() {
    FakeStream stream = new FakeStream(snapshot(1, false, "running"), snapshot(2, false, "running"));
    RecordingSink sink = new RecordingSink(true);
    AtomicBoolean cancelled = new AtomicBoolean(false);

    service(new FakeSource(Optional.empty(), stream)).pump(stream, sink, cancelled, "run");

    assertThat(sink.snapshots).isEmpty();
    assertThat(sink.error).isNotNull();
    assertThat(stream.pollCount).isEqualTo(1);
    assertThat(stream.closed).isTrue();
    assertThat(cancelled).isTrue();
  }

  @Test
  void clientCancellationStopsDeliveryAndClosesTheStream() {
    FakeStream stream = new FakeStream(snapshot(1, false, "running"), snapshot(2, false, "running"));
    AtomicBoolean cancelled = new AtomicBoolean(false);
    RecordingSink sink = new RecordingSink(false) {
      @Override
      public void send(LiveSnapshot snapshot) throws IOException {
        super.send(snapshot);
        cancelled.set(true);
      }
    };

    service(new FakeSource(Optional.empty(), stream)).pump(stream, sink, cancelled, "run");

    assertThat(sink.snapshots).extracting(LiveSnapshot::sequence).containsExactly(1L);
    assertThat(stream.closed).isTrue();
  }

  @Test
  void reconnectAfterTheFinalSequenceReturnsNoContentAndClosesTheStream() throws Exception {
    LiveSnapshot last = snapshot(5, true, "completed");
    FakeStream stream = new FakeStream(last);
    LiveMetricsService service = service(new FakeSource(Optional.of(last), stream));

    Optional<?> emitter = service.open("run", 5L);

    assertThat(emitter).isEmpty();
    assertThat(stream.closed).isTrue();
  }

  private LiveMetricsService service(LiveSnapshotSource source) {
    ExperimentStorageProperties properties = new ExperimentStorageProperties();
    properties.setLivePollInterval(Duration.ofMillis(1));
    properties.setLiveTimeout(Duration.ofMinutes(1));
    return new LiveMetricsService(source, executor, properties);
  }

  private LiveSnapshot snapshot(long sequence, boolean isFinal, String status) {
    return codec.parse(
        TestFixtures.snapshot(TestFixtures.STAGING_RUN_ID, sequence, isFinal, status),
        TestFixtures.STAGING_RUN_ID);
  }

  private static final class FakeSource implements LiveSnapshotSource {

    private final Optional<LiveSnapshot> latest;
    private final FakeStream stream;

    private FakeSource(Optional<LiveSnapshot> latest, FakeStream stream) {
      this.latest = latest;
      this.stream = stream;
    }

    @Override
    public Optional<LiveSnapshot> latest(String experimentId) {
      return latest;
    }

    @Override
    public LiveSnapshotStream openStream(String experimentId, Long afterSequence) {
      return stream;
    }
  }

  private static final class FakeStream implements LiveSnapshotStream {

    private final Deque<LiveSnapshot> pending = new ArrayDeque<>();
    private boolean finished;
    private boolean closed;
    private int pollCount;

    private FakeStream(LiveSnapshot... snapshots) {
      pending.addAll(List.of(snapshots));
    }

    @Override
    public List<LiveSnapshot> poll() {
      pollCount++;
      if (pending.isEmpty()) {
        return List.of();
      }
      List<LiveSnapshot> result = List.copyOf(pending);
      pending.clear();
      finished = result.stream().anyMatch(LiveSnapshot::finalSnapshot);
      return result;
    }

    @Override
    public boolean isFinished() {
      return finished;
    }

    @Override
    public void close() {
      closed = true;
    }
  }

  private static class RecordingSink implements LiveMetricsService.SnapshotSink {

    private final boolean failSend;
    private final List<LiveSnapshot> snapshots = new java.util.ArrayList<>();
    private boolean completed;
    private Throwable error;

    private RecordingSink(boolean failSend) {
      this.failSend = failSend;
    }

    @Override
    public void send(LiveSnapshot snapshot) throws IOException {
      if (failSend) {
        throw new IOException("client disconnected");
      }
      snapshots.add(snapshot);
    }

    @Override
    public void complete() {
      completed = true;
    }

    @Override
    public void completeWithError(Throwable error) {
      this.error = error;
    }
  }
}
