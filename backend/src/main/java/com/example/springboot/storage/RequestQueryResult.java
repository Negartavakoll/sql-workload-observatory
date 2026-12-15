package com.example.springboot.storage;

import java.util.List;

import com.example.springboot.web.dto.RequestRow;

public record RequestQueryResult(List<RequestRow> items, long totalElements) {
}
