package com.example.springboot.live;

import static org.assertj.core.api.Assertions.assertThat;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import com.example.springboot.support.TestFixtures;

import tools.jackson.databind.json.JsonMapper;

class FileLiveSnapshotStreamTest {

  private final LiveSnapshotCodec codec = new LiveSnapshotCodec(new JsonMapper());

  @TempDir
  Path temporaryDirectory;

  @Test
  void readsSnapshotsIncrementallyAndWaitsForACompleteFinalLine() throws Exception {
    Path file = temporaryDirectory.resolve("live_snapshots.jsonl");
    String first = TestFixtures.snapshot(TestFixtures.STAGING_RUN_ID, 1, false, "running");
    String second = TestFixtures.snapshot(TestFixtures.STAGING_RUN_ID, 2, true, "completed");
    Files.writeString(file, first + "\n" + second.substring(0, 20), StandardCharsets.UTF_8);

    try (var stream = new FileLiveSnapshotStream(
        file, codec, TestFixtures.STAGING_RUN_ID, null)) {
      var initial = stream.poll();

      assertThat(initial).extracting(item -> item.sequence()).containsExactly(1L);
      assertThat(stream.isFinished()).isFalse();
      assertThat(stream.poll()).isEmpty();

      Files.writeString(file, second.substring(20) + "\n", StandardCharsets.UTF_8,
          java.nio.file.StandardOpenOption.APPEND);
      var completed = stream.poll();

      assertThat(completed).extracting(item -> item.sequence()).containsExactly(2L);
      assertThat(completed.get(0).finalSnapshot()).isTrue();
      assertThat(stream.isFinished()).isTrue();
    }
  }

  @Test
  void duplicateSequencesAreNotEmittedTwice() throws Exception {
    Path file = temporaryDirectory.resolve("live_snapshots.jsonl");
    String first = TestFixtures.snapshot(TestFixtures.STAGING_RUN_ID, 1, false, "running");
    String finalSnapshot = TestFixtures.snapshot(
        TestFixtures.STAGING_RUN_ID, 2, true, "completed");
    Files.writeString(file, first + "\n" + first + "\n" + finalSnapshot + "\n",
        StandardCharsets.UTF_8);

    try (var stream = new FileLiveSnapshotStream(
        file, codec, TestFixtures.STAGING_RUN_ID, null)) {
      var snapshots = stream.poll();

      assertThat(snapshots).extracting(item -> item.sequence()).containsExactly(1L, 2L);
      assertThat(stream.poll()).isEmpty();
    }
  }

  @Test
  void resumesAfterLastEventIdWithoutDuplicates() throws Exception {
    Path file = temporaryDirectory.resolve("live_snapshots.jsonl");
    Files.writeString(file,
        TestFixtures.snapshot(TestFixtures.STAGING_RUN_ID, 1, false, "running") + "\n"
            + TestFixtures.snapshot(TestFixtures.STAGING_RUN_ID, 2, false, "running") + "\n"
            + TestFixtures.snapshot(TestFixtures.STAGING_RUN_ID, 3, true, "completed") + "\n",
        StandardCharsets.UTF_8);

    try (var stream = new FileLiveSnapshotStream(
        file, codec, TestFixtures.STAGING_RUN_ID, 2L)) {
      var snapshots = stream.poll();

      assertThat(snapshots).extracting(item -> item.sequence()).containsExactly(3L);
      assertThat(stream.isFinished()).isTrue();
    }
  }

  @Test
  void finalSnapshotSkippedByResumePointStillFinishesTheStream() throws Exception {
    Path file = temporaryDirectory.resolve("live_snapshots.jsonl");
    Files.writeString(file,
        TestFixtures.snapshot(TestFixtures.STAGING_RUN_ID, 2, true, "completed") + "\n",
        StandardCharsets.UTF_8);

    try (var stream = new FileLiveSnapshotStream(
        file, codec, TestFixtures.STAGING_RUN_ID, 2L)) {
      assertThat(stream.poll()).isEmpty();
      assertThat(stream.isFinished()).isTrue();
    }
  }

  @Test
  void missingSqlMetricsRemainNullInTheRawPayload() throws Exception {
    Path file = temporaryDirectory.resolve("live_snapshots.jsonl");
    Files.writeString(file,
        TestFixtures.snapshot(TestFixtures.STAGING_RUN_ID, 1, true, "completed") + "\n",
        StandardCharsets.UTF_8);

    try (var stream = new FileLiveSnapshotStream(
        file, codec, TestFixtures.STAGING_RUN_ID, null)) {
      var snapshot = stream.poll().get(0);

      assertThat(snapshot.payload().get("sql_server").get("memory_mib").isNull()).isTrue();
      assertThat(snapshot.payload().get("sql_server").get("batch_requests_per_sec").isNull())
          .isTrue();
      assertThat(snapshot.payload().get("os").get("cpu_total_pct").asDouble()).isEqualTo(21.5);
    }
  }

  @Test
  void incompleteOnlyFileProducesNoSnapshot() throws Exception {
    Path file = temporaryDirectory.resolve("live_snapshots.jsonl");
    Files.writeString(file, "{\"schema_version\":\"1.0\"", StandardCharsets.UTF_8);

    try (var stream = new FileLiveSnapshotStream(
        file, codec, TestFixtures.STAGING_RUN_ID, null)) {
      assertThat(stream.poll()).isEmpty();
      assertThat(stream.isFinished()).isFalse();
    }
  }
}
