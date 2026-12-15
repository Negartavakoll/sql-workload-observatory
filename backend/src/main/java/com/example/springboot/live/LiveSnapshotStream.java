package com.example.springboot.live;

import java.io.IOException;
import java.util.List;

import com.example.springboot.domain.LiveSnapshot;

public interface LiveSnapshotStream extends AutoCloseable {

  List<LiveSnapshot> poll() throws IOException;

  boolean isFinished();

  @Override
  void close() throws IOException;
}
