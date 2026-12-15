package com.example.springboot.domain;

public record RequestFilter(
    String workload,
    Integer concurrency,
    Integer block,
    String status,
    Integer windowIndex,
    Boolean completedWithinWindow) {
}
