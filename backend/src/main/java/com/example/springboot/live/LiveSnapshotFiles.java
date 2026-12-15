package com.example.springboot.live;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Optional;

import com.example.springboot.domain.LiveSnapshot;

public final class LiveSnapshotFiles {

  private LiveSnapshotFiles() {
  }

  public static Optional<LiveSnapshot> readLatest(
      Path path, String expectedRunId, LiveSnapshotCodec codec) throws IOException {
    if (!Files.isRegularFile(path)) {
      return Optional.empty();
    }
    String line = JsonlTailReader.lastCompleteLine(path);
    if (line == null) {
      return Optional.empty();
    }
    return Optional.of(codec.parse(line, expectedRunId));
  }
}
