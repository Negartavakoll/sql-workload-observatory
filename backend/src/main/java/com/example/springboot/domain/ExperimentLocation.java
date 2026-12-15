package com.example.springboot.domain;

public enum ExperimentLocation {
  PUBLISHED("published"),
  FAILED("failed"),
  STAGING("staging");

  private final String apiValue;

  ExperimentLocation(String apiValue) {
    this.apiValue = apiValue;
  }

  public String apiValue() {
    return apiValue;
  }
}
