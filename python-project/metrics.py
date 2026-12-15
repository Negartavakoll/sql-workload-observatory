"""Request accounting and latency statistics.

See docs/CSV_CONTRACT.md and README.md for the authoritative metric
definitions. This module implements them and must stay in sync with the docs:

* admitted: started before the measurement deadline
* successful_admitted: successful, including late completions
* successful_within_window: successful and finished before the deadline
* completed_after_window: finished after the deadline, success or failure
* throughput_req_sec = successful_within_window / window_seconds
* mean/median/p95 over all successful admitted requests
* drain_seconds = last completion after the deadline, otherwise zero
"""
from __future__ import annotations

import statistics
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

PERCENTILE_METHOD = (
    "linear interpolation between closest ranks on the sorted sample "
    "(same result as NumPy percentile 'linear' / Excel PERCENTILE.INC)"
)

DEFAULT_ROLLING_WINDOW_SECONDS = 10.0
DEFAULT_ROLLING_SAMPLE_CAP = 100_000


@dataclass(frozen=True)
class RequestRecord:
    """One measured request. Times are time.perf_counter() values."""

    started: float
    ended: float
    error: str = ""

    @property
    def succeeded(self) -> bool:
        return not self.error

    @property
    def duration_ms(self) -> float:
        return (self.ended - self.started) * 1000.0


@dataclass(frozen=True)
class WindowStatistics:
    """Final, authoritative statistics for one measurement window."""

    window_seconds: float
    admitted: int
    successful_admitted: int
    failed_admitted: int
    successful_within_window: int
    completed_after_window: int
    drain_seconds: float
    throughput_req_sec: float
    mean_ms: Optional[float]
    median_ms: Optional[float]
    p95_ms: Optional[float]
    latency_sample_count: int


def percentile(values: Sequence[float], quantile: float) -> Optional[float]:
    """Linear-interpolated percentile. Quantile is a fraction in (0, 1]."""
    if not 0 < quantile <= 1:
        raise ValueError("quantile must be greater than 0 and at most 1")
    ordered = sorted(float(value) for value in values)
    if not ordered:
        return None
    if len(ordered) == 1:
        return ordered[0]
    position = quantile * (len(ordered) - 1)
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * fraction


def percentile_95(values: Sequence[float]) -> Optional[float]:
    return percentile(values, 0.95)


def compute_window_statistics(
    records: Sequence[RequestRecord], *, deadline: float, window_seconds: float
) -> WindowStatistics:
    """Compute the authoritative statistics for one measurement window."""
    if window_seconds <= 0:
        raise ValueError("window_seconds must be greater than zero")

    successful_latencies: List[float] = []
    successful_admitted = 0
    failed_admitted = 0
    successful_within_window = 0
    completed_after_window = 0
    longest_drain = 0.0

    for record in records:
        within = record.ended <= deadline
        if not within:
            completed_after_window += 1
            longest_drain = max(longest_drain, record.ended - deadline)
        if record.succeeded:
            successful_admitted += 1
            successful_latencies.append(record.duration_ms)
            if within:
                successful_within_window += 1
        else:
            failed_admitted += 1

    return WindowStatistics(
        window_seconds=window_seconds,
        admitted=len(records),
        successful_admitted=successful_admitted,
        failed_admitted=failed_admitted,
        successful_within_window=successful_within_window,
        completed_after_window=completed_after_window,
        drain_seconds=round(longest_drain, 3),
        throughput_req_sec=round(successful_within_window / window_seconds, 3),
        mean_ms=_rounded(statistics.mean(successful_latencies)) if successful_latencies else None,
        median_ms=_rounded(statistics.median(successful_latencies)) if successful_latencies else None,
        p95_ms=_rounded(percentile_95(successful_latencies)) if successful_latencies else None,
        latency_sample_count=len(successful_latencies),
    )


def _rounded(value: Optional[float]) -> Optional[float]:
    return None if value is None else round(float(value), 3)


def pooled_latency_statistics(latencies: Sequence[float]) -> Dict[str, object]:
    """Exact mean, median and linear-interpolated P95 over raw latencies.

    Used by experiment_summary.csv so aggregate P95 is computed from request
    observations rather than by averaging per-window P95 values.
    """
    values = [float(value) for value in latencies]
    if not values:
        return {
            "mean_ms": None,
            "median_ms": None,
            "p95_ms": None,
            "sample_count": 0,
        }
    return {
        "mean_ms": _rounded(statistics.mean(values)),
        "median_ms": _rounded(statistics.median(values)),
        "p95_ms": _rounded(percentile_95(values)),
        "sample_count": len(values),
    }


class RequestAccountant:
    """Thread-safe live accounting shared by every workload worker.

    Workers call admit() when a request starts and record() when it finishes.
    With the default count_admission=True, record() also counts the admission so
    direct callers and tests keep a single-call API. The runner calls admit()
    first and record(..., count_admission=False), so admitted_requests includes
    in-flight requests while completed_requests counts finished ones.

    The lock is held only for counter updates and bounded deque maintenance; it is
    never held while SQL runs or while files and publishers are touched.

    Totals are per window and reset by begin_window(). Rolling metrics are
    approximate live values over the last rolling_window_seconds, capped by
    rolling_sample_cap. Final CSV values are computed from the complete request
    list by compute_window_statistics() and pooled_latency_statistics().
    """

    def __init__(
        self,
        rolling_window_seconds: float = DEFAULT_ROLLING_WINDOW_SECONDS,
        rolling_sample_cap: int = DEFAULT_ROLLING_SAMPLE_CAP,
    ) -> None:
        if rolling_window_seconds <= 0 or rolling_window_seconds != rolling_window_seconds:
            raise ValueError("rolling_window_seconds must be a positive finite number")
        if rolling_window_seconds == float("inf"):
            raise ValueError("rolling_window_seconds must be a positive finite number")
        if not isinstance(rolling_sample_cap, int) or rolling_sample_cap <= 0:
            raise ValueError("rolling_sample_cap must be a positive integer")
        self.rolling_window_seconds = float(rolling_window_seconds)
        self.rolling_sample_cap = int(rolling_sample_cap)
        self._lock = threading.Lock()
        self._rolling = deque(maxlen=self.rolling_sample_cap)
        self._context: Dict[str, object] = {}
        self._window_started: Optional[float] = None
        self._reset_totals()

    def _reset_totals(self) -> None:
        self._admitted = 0
        self._successful = 0
        self._failed = 0
        self._completed = 0
        self._successful_within_window = 0
        self._completed_after_window = 0
        self._deadline: Optional[float] = None
        self._rolling.clear()

    def begin_window(
        self,
        *,
        workload: str,
        concurrency: int,
        repeat: int,
        window_index: int,
        window_seconds: float,
        deadline: float,
        started: Optional[float] = None,
    ) -> None:
        with self._lock:
            self._reset_totals()
            self._window_started = (
                time.perf_counter() if started is None else float(started)
            )
            self._deadline = deadline
            self._context = {
                "workload": workload,
                "concurrency": concurrency,
                "repeat": repeat,
                "window_index": window_index,
                "window_seconds": window_seconds,
            }

    def admit(self) -> None:
        """Count a request that has started but has not necessarily finished."""
        with self._lock:
            self._admitted += 1

    def _prune_locked(self, now: float) -> None:
        if self._window_started is None:
            return
        cutoff = max(self._window_started, float(now) - self.rolling_window_seconds)
        while self._rolling and self._rolling[0][0] < cutoff:
            self._rolling.popleft()

    def record(self, record: RequestRecord, *, count_admission: bool = True) -> None:
        with self._lock:
            if count_admission:
                self._admitted += 1
            self._completed += 1
            deadline = self._deadline
            within = deadline is None or record.ended <= deadline
            if record.succeeded:
                self._successful += 1
                self._rolling.append((record.ended, record.duration_ms))
                if within:
                    self._successful_within_window += 1
            else:
                self._failed += 1
            if not within:
                self._completed_after_window += 1
            self._prune_locked(record.ended)

    def snapshot(self, now: Optional[float] = None) -> Dict[str, object]:
        """Return a consistent copy of the counters. Safe to call concurrently."""
        moment = time.perf_counter() if now is None else float(now)
        with self._lock:
            self._prune_locked(moment)
            latency_sample = list(self._rolling)
            context = dict(self._context)
            admitted = self._admitted
            successful = self._successful
            failed = self._failed
            completed = self._completed
            within = self._successful_within_window
            after = self._completed_after_window
            window_started = self._window_started
            window_seconds = context.get("window_seconds")

        durations = [duration for _, duration in latency_sample]
        sample_size = len(durations)
        throughput = None
        if window_seconds:
            throughput = round(within / float(window_seconds), 3)

        rolling_span = None
        rolling_throughput = None
        if window_started is not None:
            rolling_span = min(
                self.rolling_window_seconds,
                max(0.0, moment - window_started),
            )
            if rolling_span > 0:
                rolling_throughput = round(sample_size / rolling_span, 3)

        return {
            "context": context,
            "admitted_requests": admitted,
            "successful_requests": successful,
            "failed_requests": failed,
            "completed_requests": completed,
            "successful_within_window": within,
            "completed_after_window": after,
            "success_rate": round(successful / completed, 6) if completed else None,
            "error_rate": round(failed / completed, 6) if completed else None,
            "throughput_req_sec": throughput,
            "rolling_throughput_req_sec": rolling_throughput,
            "rolling_window_seconds": self.rolling_window_seconds,
            "rolling_span_seconds": (
                None if rolling_span is None else round(rolling_span, 3)
            ),
            "rolling_latency_ms": {
                "mean": _rounded(statistics.mean(durations)) if durations else None,
                "median": _rounded(statistics.median(durations)) if durations else None,
                "p95": _rounded(percentile_95(durations)) if durations else None,
                "sample_count": sample_size,
            },
        }
