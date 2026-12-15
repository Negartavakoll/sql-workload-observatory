package com.example.springboot.storage;

import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

import org.springframework.http.HttpStatus;

import com.example.springboot.error.ApiException;

final class CsvSupport {

  private CsvSupport() {
  }

  static void validateHeader(Path path, List<String> expected, List<String> actual) {
    if (actual.size() < expected.size()) {
      throw invalid(path, 1, "header has " + actual.size() + " columns; expected at least "
          + expected.size());
    }
    for (int index = 0; index < expected.size(); index++) {
      if (!expected.get(index).equals(actual.get(index))) {
        throw invalid(path, 1, "column " + (index + 1) + " must be " + expected.get(index)
            + " but was " + actual.get(index));
      }
    }
  }

  static List<String> parseLine(String line, Path path, int lineNumber) {
    List<String> fields = new ArrayList<>();
    StringBuilder current = new StringBuilder();
    boolean quoted = false;
    for (int index = 0; index < line.length(); index++) {
      char character = line.charAt(index);
      if (quoted) {
        if (character == 34) {
          if (index + 1 < line.length() && line.charAt(index + 1) == 34) {
            current.append(34);
            index++;
          } else {
            quoted = false;
          }
        } else {
          current.append(character);
        }
      } else if (character == 34) {
        if (!current.isEmpty()) {
          throw invalid(path, lineNumber, "quote inside an unquoted field");
        }
        quoted = true;
      } else if (character == 44) {
        fields.add(current.toString());
        current.setLength(0);
      } else {
        current.append(character);
      }
    }
    if (quoted) {
      throw invalid(path, lineNumber, "unterminated quoted field");
    }
    fields.add(current.toString());
    return fields;
  }

  static String stripBom(String line) {
    return !line.isEmpty() && line.charAt(0) == 0xFEFF ? line.substring(1) : line;
  }

  static ApiException invalid(Path path, int lineNumber, String detail) {
    return new ApiException(HttpStatus.UNPROCESSABLE_ENTITY, "INVALID_CSV",
        path.getFileName() + ":" + lineNumber + ": " + detail);
  }
}
