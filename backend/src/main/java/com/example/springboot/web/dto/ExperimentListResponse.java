package com.example.springboot.web.dto;

import java.util.List;

public record ExperimentListResponse(List<ExperimentMetadata> experiments) {
}
