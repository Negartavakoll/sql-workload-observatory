package com.example.springboot.storage;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

import org.springframework.http.HttpStatus;

import com.example.springboot.error.ApiException;

public final class CsvTableReader implements AutoCloseable {

  private final Path path;
  private final List<String> expectedColumns;
  private final List<String> header;
  private final BufferedReader reader;
  private int lineNumber = 1;

  private CsvTableReader(Path path, List<String> expectedColumns, List<String> header,
      BufferedReader reader) {
    this.path = path;
    this.expectedColumns = expectedColumns;
    this.header = header;
    this.reader = reader;
  }

  public static CsvTableReader open(Path path, List<String> expectedColumns) {
    if (!Files.isRegularFile(path)) {
      throw new ApiException(HttpStatus.NOT_FOUND, "REPORT_FILE_NOT_FOUND",
          path.getFileName() + " is missing for this experiment.");
    }
    BufferedReader reader = null;
    try {
      var decoder = StandardCharsets.UTF_8.newDecoder()
          .onMalformedInput(CodingErrorAction.REPORT)
          .onUnmappableCharacter(CodingErrorAction.REPORT);
      reader = new BufferedReader(new InputStreamReader(Files.newInputStream(path), decoder));
      String headerLine = reader.readLine();
      if (headerLine == null) {
        throw CsvSupport.invalid(path, 1, "file is empty; expected a header row");
      }
      List<String> header = CsvSupport.parseLine(
          CsvSupport.stripBom(headerLine), path, 1);
      CsvSupport.validateHeader(path, expectedColumns, header);
      return new CsvTableReader(path, expectedColumns, List.copyOf(header), reader);
    } catch (CharacterCodingException exception) {
      closeQuietly(reader);
      throw CsvSupport.invalid(path, 1, "file is not valid UTF-8");
    } catch (IOException exception) {
      closeQuietly(reader);
      throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "REPORT_READ_FAILED",
          "Could not read " + path.getFileName() + ".");
    } catch (RuntimeException exception) {
      closeQuietly(reader);
      throw exception;
    }
  }

  public CsvDataRow next() {
    try {
      String line = reader.readLine();
      if (line == null) {
        return null;
      }
      lineNumber++;
      if (line.isBlank()) {
        throw CsvSupport.invalid(path, lineNumber, "blank data row");
      }
      List<String> values = CsvSupport.parseLine(line, path, lineNumber);
      if (values.size() < expectedColumns.size()) {
        throw CsvSupport.invalid(path, lineNumber, "expected at least " + expectedColumns.size()
            + " columns but found " + values.size());
      }
      if (values.size() > header.size()) {
        throw CsvSupport.invalid(path, lineNumber, "row has more fields than the header");
      }
      return new CsvDataRow(path, lineNumber, expectedColumns, values);
    } catch (CharacterCodingException exception) {
      throw CsvSupport.invalid(path, lineNumber + 1, "file is not valid UTF-8");
    } catch (IOException exception) {
      throw new ApiException(HttpStatus.INTERNAL_SERVER_ERROR, "REPORT_READ_FAILED",
          "Could not read " + path.getFileName() + ".");
    }
  }

  @Override
  public void close() {
    closeQuietly(reader);
  }

  private static void closeQuietly(BufferedReader reader) {
    if (reader == null) {
      return;
    }
    try {
      reader.close();
    } catch (IOException ignored) {
      // Read-only stream; there is nothing useful to recover.
    }
  }
}
