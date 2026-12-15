package com.example.springboot.web;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.example.springboot.service.ReportService;
import com.example.springboot.web.dto.RequestPageResponse;
import com.example.springboot.web.dto.SummaryResponse;
import com.example.springboot.web.dto.WindowsResponse;

@RestController
@RequestMapping("/api/experiments/{experimentId}")
public class ReportController {

  private final ReportService reportService;

  public ReportController(ReportService reportService) {
    this.reportService = reportService;
  }

  @GetMapping("/summary")
  public SummaryResponse summary(@PathVariable("experimentId") String experimentId) {
    return reportService.summary(experimentId);
  }

  @GetMapping("/windows")
  public WindowsResponse windows(@PathVariable("experimentId") String experimentId) {
    return reportService.windows(experimentId);
  }

  @GetMapping("/requests")
  public RequestPageResponse requests(
      @PathVariable("experimentId") String experimentId,
      @RequestParam(name = "page", defaultValue = "0") int page,
      @RequestParam(name = "size", defaultValue = "100") int size,
      @RequestParam(name = "workload", required = false) String workload,
      @RequestParam(name = "concurrency", required = false) Integer concurrency,
      @RequestParam(name = "block", required = false) Integer block,
      @RequestParam(name = "status", required = false) String status,
      @RequestParam(name = "windowIndex", required = false) Integer windowIndex,
      @RequestParam(name = "completedWithinWindow", required = false)
      Boolean completedWithinWindow) {
    return reportService.requests(
        experimentId,
        page,
        size,
        workload,
        concurrency,
        block,
        status,
        windowIndex,
        completedWithinWindow);
  }
}
