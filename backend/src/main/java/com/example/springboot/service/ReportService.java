package com.example.springboot.service;

import java.nio.file.Path;

import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

import com.example.springboot.domain.ExperimentLocation;
import com.example.springboot.domain.ExperimentRecord;
import com.example.springboot.domain.RequestFilter;
import com.example.springboot.error.ApiException;
import com.example.springboot.storage.CsvReportRepository;
import com.example.springboot.storage.CsvSchemas;
import com.example.springboot.storage.ExperimentRepository;
import com.example.springboot.storage.RequestQueryResult;
import com.example.springboot.web.dto.RequestPageResponse;
import com.example.springboot.web.dto.SummaryResponse;
import com.example.springboot.web.dto.WindowsResponse;

@Service
public class ReportService {

  private static final int MAX_PAGE_SIZE = 1000;

  private final ExperimentService experimentService;
  private final ExperimentRepository experimentRepository;
  private final CsvReportRepository reportRepository;

  public ReportService(
      ExperimentService experimentService,
      ExperimentRepository experimentRepository,
      CsvReportRepository reportRepository) {
    this.experimentService = experimentService;
    this.experimentRepository = experimentRepository;
    this.reportRepository = reportRepository;
  }

  public SummaryResponse summary(String experimentId) {
    ExperimentRecord experiment = requirePublished(experimentId);
    Path path = experimentRepository.reportFile(experiment, CsvSchemas.SUMMARY_FILE);
    return new SummaryResponse(experimentId,
        reportRepository.readSummary(path, experimentId));
  }

  public WindowsResponse windows(String experimentId) {
    ExperimentRecord experiment = requirePublished(experimentId);
    Path path = experimentRepository.reportFile(experiment, CsvSchemas.WINDOWS_FILE);
    return new WindowsResponse(experimentId,
        reportRepository.readWindows(path, experimentId));
  }

  public RequestPageResponse requests(
      String experimentId,
      int page,
      int size,
      String workload,
      Integer concurrency,
      Integer block,
      String status,
      Integer windowIndex,
      Boolean completedWithinWindow) {
    if (page < 0) {
      throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_PAGE", "page must be zero or greater.");
    }
    if (size < 1 || size > MAX_PAGE_SIZE) {
      throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_PAGE_SIZE",
          "size must be between 1 and " + MAX_PAGE_SIZE + ".");
    }
    if (workload != null && (workload.isBlank() || workload.length() > 100)) {
      throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_WORKLOAD_FILTER",
          "workload must be a non-empty value of at most 100 characters.");
    }
    if (concurrency != null && concurrency < 1) {
      throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_CONCURRENCY_FILTER",
          "concurrency must be one or greater.");
    }
    if (block != null && block < 1) {
      throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_BLOCK_FILTER",
          "block must be one or greater.");
    }
    if (status != null && !"Success".equals(status) && !"Failed".equals(status)) {
      throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_STATUS_FILTER",
          "status must be Success or Failed.");
    }
    if (windowIndex != null && windowIndex < 1) {
      throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_WINDOW_FILTER",
          "windowIndex must be one or greater.");
    }

    ExperimentRecord experiment = requirePublished(experimentId);
    Path path = experimentRepository.reportFile(experiment, CsvSchemas.REQUESTS_FILE);
    RequestFilter filter = new RequestFilter(
        workload, concurrency, block, status, windowIndex, completedWithinWindow);
    RequestQueryResult result = reportRepository.readRequests(
        path, experimentId, filter, page, size);
    int totalPages = result.totalElements() == 0
        ? 0
        : (int) ((result.totalElements() + size - 1) / size);
    return new RequestPageResponse(
        experimentId,
        result.items(),
        page,
        size,
        result.totalElements(),
        totalPages);
  }

  private ExperimentRecord requirePublished(String experimentId) {
    ExperimentRecord experiment = experimentService.findOrThrow(experimentId);
    if (experiment.location() == ExperimentLocation.STAGING) {
      throw new ApiException(HttpStatus.CONFLICT, "EXPERIMENT_NOT_PUBLISHED",
          "CSV reports are available only after the experiment is published.");
    }
    return experiment;
  }
}
