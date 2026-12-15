package com.example.springboot.web.dto;

import java.util.List;

public record RequestPageResponse(
    String experimentId,
    List<RequestRow> items,
    int page,
    int size,
    long totalElements,
    int totalPages) {
}
