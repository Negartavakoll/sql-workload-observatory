package com.example.springboot.live;

import java.io.IOException;
import java.util.Optional;

import com.example.springboot.domain.LiveSnapshot;

public interface LiveSnapshotSource {

  Optional<LiveSnapshot> latest(String experimentId);

  LiveSnapshotStream openStream(String experimentId, Long afterSequence) throws IOException;
}
