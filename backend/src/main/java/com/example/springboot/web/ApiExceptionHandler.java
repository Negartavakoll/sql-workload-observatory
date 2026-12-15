package com.example.springboot.web;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.List;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.web.HttpMediaTypeNotAcceptableException;
import org.springframework.web.bind.MissingServletRequestParameterException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.servlet.resource.NoResourceFoundException;

import com.example.springboot.error.ApiException;
import com.example.springboot.web.dto.ErrorResponse;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import tools.jackson.databind.ObjectMapper;

@RestControllerAdvice
public class ApiExceptionHandler {

  private static final Logger LOGGER = LoggerFactory.getLogger(ApiExceptionHandler.class);

  private final ObjectMapper objectMapper;

  public ApiExceptionHandler(ObjectMapper objectMapper) {
    this.objectMapper = objectMapper;
  }

  @ExceptionHandler(ApiException.class)
  public void apiException(
      ApiException exception, HttpServletRequest request, HttpServletResponse response)
      throws IOException {
    write(response, exception.status(), exception.code(), exception.getMessage(),
        exception.details(), request);
  }

  @ExceptionHandler(MethodArgumentTypeMismatchException.class)
  public void typeMismatch(
      MethodArgumentTypeMismatchException exception, HttpServletRequest request,
      HttpServletResponse response) throws IOException {
    write(response, HttpStatus.BAD_REQUEST, "INVALID_PARAMETER",
        "Parameter " + exception.getName() + " has an invalid value.", null, request);
  }

  @ExceptionHandler(MissingServletRequestParameterException.class)
  public void missingParameter(
      MissingServletRequestParameterException exception, HttpServletRequest request,
      HttpServletResponse response) throws IOException {
    write(response, HttpStatus.BAD_REQUEST, "MISSING_PARAMETER",
        "Required parameter " + exception.getParameterName() + " is missing.", null, request);
  }

  @ExceptionHandler(NoResourceFoundException.class)
  public void noResource(
      NoResourceFoundException exception, HttpServletRequest request, HttpServletResponse response)
      throws IOException {
    write(response, HttpStatus.NOT_FOUND, "NOT_FOUND", "The requested resource was not found.",
        null, request);
  }

  @ExceptionHandler(HttpMediaTypeNotAcceptableException.class)
  public void notAcceptable(
      HttpMediaTypeNotAcceptableException exception, HttpServletRequest request,
      HttpServletResponse response) throws IOException {
    write(response, HttpStatus.NOT_ACCEPTABLE, "NOT_ACCEPTABLE",
        "No acceptable response representation is available.", null, request);
  }

  @ExceptionHandler(Exception.class)
  public void unexpected(
      Exception exception, HttpServletRequest request, HttpServletResponse response)
      throws IOException {
    LOGGER.error("Unhandled API error", exception);
    write(response, HttpStatus.INTERNAL_SERVER_ERROR, "INTERNAL_ERROR",
        "An unexpected server error occurred.", null, request);
  }

  private void write(
      HttpServletResponse response,
      HttpStatus status,
      String code,
      String message,
      List<String> details,
      HttpServletRequest request) throws IOException {
    if (response.isCommitted()) {
      LOGGER.warn("Cannot write an error for {} because the response is already committed.",
          request.getRequestURI());
      return;
    }
    ErrorResponse body = new ErrorResponse(
        OffsetDateTime.now(ZoneOffset.UTC),
        status.value(),
        status.getReasonPhrase(),
        code,
        message,
        request.getRequestURI(),
        details);
    byte[] bytes = objectMapper.writeValueAsString(body).getBytes(StandardCharsets.UTF_8);
    response.resetBuffer();
    response.setStatus(status.value());
    response.setCharacterEncoding(StandardCharsets.UTF_8.name());
    response.setContentType(MediaType.APPLICATION_JSON_VALUE);
    response.setContentLength(bytes.length);
    response.getOutputStream().write(bytes);
    response.flushBuffer();
  }
}
