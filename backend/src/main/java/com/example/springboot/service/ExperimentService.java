package com.example.springboot.service;

import java.util.List;

import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

import com.example.springboot.domain.ExperimentRecord;
import com.example.springboot.domain.LiveSnapshot;
import com.example.springboot.domain.ManifestDocument;
import com.example.springboot.error.ApiException;
import com.example.springboot.storage.ExperimentRepository;
import com.example.springboot.storage.ManifestReader;
import com.example.springboot.web.dto.ExperimentListResponse;
import com.example.springboot.web.dto.ExperimentMetadata;
import com.example.springboot.web.dto.ExperimentStatusResponse;
import tools.jackson.databind.JsonNode;

@Service
public class ExperimentService {

  private final ExperimentRepository repository;
  private final ManifestReader manifestReader;

  public ExperimentService(ExperimentRepository repository, ManifestReader manifestReader) {
    this.repository = repository;
    this.manifestReader = manifestReader;
  }

  public ExperimentListResponse list() {
    List<ExperimentMetadata> experiments = repository.findAll().stream()
        .map(this::toMetadata)
        .toList();
    return new ExperimentListResponse(experiments);
  }

  public ExperimentMetadata get(String experimentId) {
    return toMetadata(findOrThrow(experimentId));
  }

  public ExperimentStatusResponse getStatus(String experimentId) {
    ExperimentRecord experiment = findOrThrow(experimentId);
    StatusView status = statusOf(experiment);
    return new ExperimentStatusResponse(
        experiment.experimentId(),
        status.status(),
        status.source(),
        status.finalStatus(),
        experiment.manifestPresent(),
        experiment.manifest() != null,
        sequenceOf(experiment),
        timestampOf(experiment));
  }

  public JsonNode getManifest(String experimentId) {
    ExperimentRecord experiment = findOrThrow(experimentId);
    if (!experiment.manifestPresent()) {
      throw new ApiException(HttpStatus.NOT_FOUND, "MANIFEST_NOT_FOUND",
          "manifest.json is missing for this experiment.");
    }
    ManifestDocument manifest = manifestReader.read(repository.manifestFile(experiment));
    if (!experimentId.equals(manifest.runId())) {
      throw new ApiException(HttpStatus.UNPROCESSABLE_ENTITY, "INVALID_MANIFEST",
          "manifest.json run_id does not match experiment " + experimentId + ".");
    }
    return manifest.raw();
  }

  public ExperimentRecord findOrThrow(String experimentId) {
    return repository.find(experimentId)
        .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "EXPERIMENT_NOT_FOUND",
            "Experiment " + experimentId + " was not found."));
  }

  private ExperimentMetadata toMetadata(ExperimentRecord experiment) {
    ManifestDocument manifest = experiment.manifest();
    StatusView status = statusOf(experiment);
    return new ExperimentMetadata(
        experiment.experimentId(),
        experiment.directoryName(),
        experiment.location().apiValue(),
        status.status(),
        status.source(),
        status.finalStatus(),
        experiment.manifestPresent(),
        manifest != null,
        experiment.liveSnapshotsPresent(),
        sequenceOf(experiment),
        timestampOf(experiment),
        manifest == null ? null : manifest.startedUtc(),
        manifest == null ? null : manifest.endedUtc(),
        manifest == null ? null : manifest.durationSeconds(),
        manifest == null ? null : manifest.counts(),
        manifest == null ? List.of() : manifest.warnings(),
        manifest == null ? List.of() : manifest.errors(),
        manifest == null ? List.of() : manifest.outputValidation(),
        experiment.problems());
  }

  private static StatusView statusOf(ExperimentRecord experiment) {
    ManifestDocument manifest = experiment.manifest();
    if (manifest != null) {
      boolean isFinal = !"running".equals(manifest.status());
      return new StatusView(manifest.status(), "manifest", isFinal);
    }
    LiveSnapshot latest = experiment.latestSnapshot();
    if (latest != null) {
      return new StatusView(latest.experimentStatus(), "live_snapshot", latest.finalSnapshot());
    }
    return new StatusView("unknown", "unavailable", null);
  }

  private static Long sequenceOf(ExperimentRecord experiment) {
    return experiment.latestSnapshot() == null ? null : experiment.latestSnapshot().sequence();
  }

  private static String timestampOf(ExperimentRecord experiment) {
    return experiment.latestSnapshot() == null ? null : experiment.latestSnapshot().timestampUtc();
  }

  private record StatusView(String status, String source, Boolean finalStatus) {
  }
}
