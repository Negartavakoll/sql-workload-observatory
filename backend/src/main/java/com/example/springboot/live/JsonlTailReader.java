package com.example.springboot.live;

import java.io.IOException;
import java.io.RandomAccessFile;
import java.nio.ByteBuffer;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

final class JsonlTailReader implements AutoCloseable {

  private static final int MAX_CHUNK_BYTES = 4 * 1024 * 1024;
  private static final int MAX_LINE_BYTES = 2 * 1024 * 1024;
  private static final int REVERSE_CHUNK_BYTES = 8192;

  private final RandomAccessFile file;
  private long position;

  JsonlTailReader(Path path) throws IOException {
    this.file = new RandomAccessFile(path.toFile(), "r");
  }

  List<String> readCompleteLines() throws IOException {
    long length = file.length();
    if (length < position) {
      position = 0;
    }
    long available = length - position;
    if (available <= 0) {
      return List.of();
    }
    int toRead = (int) Math.min(available, MAX_CHUNK_BYTES);
    byte[] buffer = new byte[toRead];
    file.seek(position);
    file.readFully(buffer);
    int lastNewline = -1;
    for (int index = toRead - 1; index >= 0; index--) {
      if (buffer[index] == 10) {
        lastNewline = index;
        break;
      }
    }
    if (lastNewline < 0) {
      if (available > MAX_LINE_BYTES) {
        throw new IOException("live snapshot line exceeds the supported size");
      }
      return List.of();
    }
    int consumed = lastNewline + 1;
    String text = decode(buffer, consumed);
    position += consumed;
    List<String> lines = new ArrayList<>();
    int start = 0;
    for (int index = 0; index < text.length(); index++) {
      if (text.charAt(index) == '\n') {
        String line = text.substring(start, index);
        if (line.endsWith("\r")) {
          line = line.substring(0, line.length() - 1);
        }
        lines.add(line);
        start = index + 1;
      }
    }
    return lines;
  }

  static String lastCompleteLine(Path path) throws IOException {
    try (RandomAccessFile file = new RandomAccessFile(path.toFile(), "r")) {
      long lastNewline = findLastNewline(file, file.length());
      while (lastNewline >= 0) {
        long previousNewline = findLastNewline(file, lastNewline);
        long start = previousNewline + 1;
        long length = lastNewline - start;
        if (length > MAX_LINE_BYTES) {
          throw new IOException("live snapshot line exceeds the supported size");
        }
        if (length > 0) {
          String line = readUtf8(file, start, (int) length);
          if (!line.isBlank()) {
            return line;
          }
        }
        lastNewline = previousNewline;
      }
      return null;
    }
  }

  @Override
  public void close() throws IOException {
    file.close();
  }

  private static long findLastNewline(RandomAccessFile file, long upperExclusive) throws IOException {
    long position = upperExclusive;
    byte[] buffer = new byte[REVERSE_CHUNK_BYTES];
    while (position > 0) {
      int count = (int) Math.min(REVERSE_CHUNK_BYTES, position);
      long start = position - count;
      file.seek(start);
      file.readFully(buffer, 0, count);
      for (int index = count - 1; index >= 0; index--) {
        if (buffer[index] == 10) {
          return start + index;
        }
      }
      position = start;
    }
    return -1;
  }

  private static String readUtf8(RandomAccessFile file, long start, int length) throws IOException {
    byte[] buffer = new byte[length];
    file.seek(start);
    file.readFully(buffer);
    return decode(buffer, length);
  }

  private static String decode(byte[] bytes, int length) throws IOException {
    var decoder = StandardCharsets.UTF_8.newDecoder()
        .onMalformedInput(CodingErrorAction.REPORT)
        .onUnmappableCharacter(CodingErrorAction.REPORT);
    try {
      return decoder.decode(ByteBuffer.wrap(bytes, 0, length)).toString();
    } catch (CharacterCodingException exception) {
      throw new IOException("live snapshot file is not valid UTF-8", exception);
    }
  }
}
