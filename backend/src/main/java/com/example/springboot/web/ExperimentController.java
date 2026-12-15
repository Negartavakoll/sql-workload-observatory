package com.example.springboot.web;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.example.springboot.service.ExperimentService;
import com.example.springboot.web.dto.ExperimentListResponse;
import com.example.springboot.web.dto.ExperimentMetadata;
import com.example.springboot.web.dto.ExperimentStatusResponse;
import tools.jackson.databind.JsonNode;

@RestController
@RequestMapping("/api/experiments")
public class ExperimentController {

  private final ExperimentService experimentService;

  public ExperimentController(ExperimentService experimentService) {
    this.experimentService = experimentService;
  }

  @GetMapping
  public ExperimentListResponse list() {
    return experimentService.list();
  }

  @GetMapping("/{experimentId}")
  public ExperimentMetadata get(@PathVariable("experimentId") String experimentId) {
    return experimentService.get(experimentId);
  }

  @GetMapping("/{experimentId}/status")
  public ExperimentStatusResponse status(@PathVariable("experimentId") String experimentId) {
    return experimentService.getStatus(experimentId);
  }

  @GetMapping("/{experimentId}/manifest")
  public JsonNode manifest(@PathVariable("experimentId") String experimentId) {
    return experimentService.getManifest(experimentId);
  }
}
