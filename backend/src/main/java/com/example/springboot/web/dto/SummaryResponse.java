package com.example.springboot.web.dto;

import java.util.List;

public record SummaryResponse(String experimentId, List<SummaryRow> rows) {
}
