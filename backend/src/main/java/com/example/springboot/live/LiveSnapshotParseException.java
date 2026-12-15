package com.example.springboot.live;

public class LiveSnapshotParseException extends RuntimeException {

  public LiveSnapshotParseException(String message) {
    super(message);
  }

  public LiveSnapshotParseException(String message, Throwable cause) {
    super(message, cause);
  }
}
