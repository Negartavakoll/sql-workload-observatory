package com.example.springboot.live;

import java.io.IOException;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import com.example.springboot.domain.LiveSnapshot;

final class FileLiveSnapshotStream implements LiveSnapshotStream {

  private static final Logger LOGGER = LoggerFactory.getLogger(FileLiveSnapshotStream.class);
  private final JsonlTailReader reader;
  private final LiveSnapshotCodec codec;
  private final String runId;
  private long lastSequence;
  private boolean finished;

  FileLiveSnapshotStream(
      Path path, LiveSnapshotCodec codec, String runId, Long afterSequence) throws IOException {
    this.reader = new JsonlTailReader(path);
    this.codec = codec;
    this.runId = runId;
    this.lastSequence = afterSequence == null ? 0 : afterSequence;
  }

  @Override
  public List<LiveSnapshot> poll() throws IOException {
    List<String> lines = reader.readCompleteLines();
    List<LiveSnapshot> snapshots = new ArrayList<>();
    for (String line : lines) {
      if (line.isBlank()) {
        continue;
      }
      LiveSnapshot snapshot;
      try {
        snapshot = codec.parse(line, runId);
      } catch (LiveSnapshotParseException exception) {
        LOGGER.warn("Skipping invalid live snapshot for run {}: {}", runId, exception.getMessage());
        continue;
      }
      if (snapshot.sequence() <= lastSequence) {
        if (snapshot.finalSnapshot()) {
          finished = true;
        }
        continue;
      }
      lastSequence = snapshot.sequence();
      snapshots.add(snapshot);
      if (snapshot.finalSnapshot()) {
        finished = true;
        break;
      }
    }
    return snapshots;
  }

  @Override
  public boolean isFinished() {
    return finished;
  }

  @Override
  public void close() throws IOException {
    reader.close();
  }
}
