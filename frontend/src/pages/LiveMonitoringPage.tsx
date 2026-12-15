import {
  Activity,
  AlertTriangle,
  Clock,
  Cpu,
  Gauge,
  MemoryStick,
  Radio,
  RefreshCw,
  Server,
  Timer,
} from "lucide-react";
import { useEffect, useMemo } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { experimentsApi } from "../api/experiments";
import { EmptyState, ErrorState, LoadingState } from "../components/AsyncState";
import { PageHeader } from "../components/PageHeader";
import { SectionCard } from "../components/SectionCard";
import { StatCard } from "../components/StatCard";
import { StatusBadge } from "../components/StatusBadge";
import { useApiData } from "../hooks/useApiData";
import { useLiveSnapshots, type LiveConnectionState } from "../hooks/useLiveSnapshots";
import {
  formatDateTime,
  formatDuration,
  formatInteger,
  formatMiB,
  formatNumber,
  formatPercent,
  shortExperimentId,
} from "../lib/format";

const TOOLTIP_STYLE = {
  background: "#0f1a2e",
  border: "1px solid #24324a",
  borderRadius: 10,
  color: "#e2e8f0",
};

const CONNECTION_LABELS: Record<LiveConnectionState, string> = {
  idle: "Idle",
  connecting: "Connecting",
  live: "Live",
  reconnecting: "Reconnecting",
  ended: "Stream ended",
  error: "Error",
};

function experimentIdMatch<T extends { experimentId: string }>(
  experiments: T[],
  experimentId: string | undefined,
): T | undefined {
  if (!experimentId) {
    return undefined;
  }
  return experiments.find((experiment) => experiment.experimentId === experimentId);
}

export function LiveMonitoringPage() {
  const { experimentId: routeId } = useParams<{ experimentId: string }>();
  const navigate = useNavigate();
  const listState = useApiData(
    () => experimentsApi.list().then((response) => response.experiments),
    [],
  );
  const experiments = useMemo(
    () => [...(listState.data ?? [])].sort((a, b) => b.experimentId.localeCompare(a.experimentId)),
    [listState.data],
  );
  const selected = experimentIdMatch(experiments, routeId);
  const canStream = Boolean(experimentIdMatch(experiments, routeId)?.liveSnapshotsPresent);
  const live = useLiveSnapshots(routeId ?? null, canStream);
  const latest = live.latest;

  useEffect(() => {
    if (routeId || listState.loading || experiments.length === 0) {
      return;
    }
    const preferred =
      experiments.find(
        (experiment) => experiment.status === "running" && experiment.liveSnapshotsPresent,
      ) ??
      experiments.find((experiment) => experiment.liveSnapshotsPresent) ??
      experiments[0];
    navigate(`/live/${encodeURIComponent(preferred.experimentId)}`, { replace: true });
  }, [experiments, listState.loading, navigate, routeId]);

  const series = useMemo(
    () =>
      live.snapshots.map((snapshot) => ({
        sequence: snapshot.sequence,
        throughput: snapshot.workload.rolling_throughput_req_sec ?? snapshot.workload.throughput_req_sec,
        mean: snapshot.workload.rolling_latency_ms?.mean ?? null,
        median: snapshot.workload.rolling_latency_ms?.median ?? null,
        p95: snapshot.workload.rolling_latency_ms?.p95 ?? null,
        cpu: snapshot.os?.cpu_total_pct ?? null,
        ramPct: snapshot.os?.ram_used_pct ?? null,
        sqlBatch: snapshot.sql_server?.batch_requests_per_sec ?? null,
      })),
    [live.snapshots],
  );

  const progress =
    latest &&
    latest.current_window !== null &&
    latest.total_windows !== null &&
    latest.total_windows > 0
      ? Math.min(100, Math.max(0, (latest.current_window / latest.total_windows) * 100))
      : null;

  const workload = latest?.workload;
  const osMetrics = latest?.os;
  const sqlMetrics = latest?.sql_server;
  const hasSqlMetrics = Boolean(
    sqlMetrics &&
      [
        sqlMetrics.memory_mib,
        sqlMetrics.batch_requests_per_sec,
        sqlMetrics.page_life_expectancy_sec,
        sqlMetrics.read_duration_ms,
      ].some((value) => value !== null),
  );

  const handleSelection = (experimentId: string) => {
    if (experimentId) {
      navigate(`/live/${encodeURIComponent(experimentId)}`);
    }
  };

  return (
    <div className="page-stack">
      <PageHeader
        eyebrow="Telemetry"
        title="Live monitoring"
        description="Native EventSource stream over the backend SSE endpoint. Values are approximate rolling measurements, never final CSV results."
        actions={
          <div className="button-row">
            <button className="button button-secondary" type="button" onClick={listState.reload}>
              <RefreshCw size={15} />
              Refresh list
            </button>
            {selected ? (
              <button className="button button-primary" type="button" onClick={live.reconnect}>
                <Radio size={15} />
                Reconnect
              </button>
            ) : null}
          </div>
        }
      />

      {listState.loading ? <LoadingState label="Loading experiments…" /> : null}
      {listState.error ? <ErrorState message={listState.error} onRetry={listState.reload} /> : null}

      {!listState.loading && !listState.error && experiments.length === 0 ? (
        <EmptyState
          icon={Activity}
          title="No experiments discovered"
          description="Live monitoring needs a run with live_snapshots.jsonl. Start an experiment and refresh."
        />
      ) : null}

      {!listState.loading && !listState.error && experiments.length > 0 ? (
        <SectionCard
          title="Stream selection"
          description="Choose an experiment. The backend streams its live_snapshots.jsonl file as Server-Sent Events."
          actions={
            <span className={`connection-badge connection-${live.connection}`}>
              <span className="status-dot" aria-hidden="true" />
              {CONNECTION_LABELS[live.connection]}
            </span>
          }
        >
          <div className="live-selection">
            <label className="field grow">
              <span>Experiment</span>
              <select
                value={routeId ?? ""}
                onChange={(event) => handleSelection(event.target.value)}
              >
                <option value="" disabled>
                  Select an experiment
                </option>
                {experiments.map((experiment) => (
                  <option key={experiment.experimentId} value={experiment.experimentId}>
                    {shortExperimentId(experiment.experimentId)} · {experiment.status} · {experiment.storageLocation}
                  </option>
                ))}
              </select>
            </label>
            {selected ? (
              <div className="live-selection-meta">
                <StatusBadge status={selected.status} />
                <Link
                  className="button button-ghost"
                  to={`/experiments/${encodeURIComponent(selected.experimentId)}`}
                >
                  Open report
                </Link>
              </div>
            ) : null}
          </div>
          {selected && !selected.liveSnapshotsPresent ? (
            <p className="inline-note">
              <AlertTriangle size={15} />
              This experiment has no live_snapshots.jsonl file, so no SSE connection is opened.
            </p>
          ) : null}
        </SectionCard>
      ) : null}

      {routeId && !listState.loading && !listState.error && !selected && experiments.length > 0 ? (
        <EmptyState
          icon={AlertTriangle}
          title="Experiment not found"
          description="The selected experiment id is not present in the backend discovery response."
        />
      ) : null}

      {canStream && live.error ? (
        <ErrorState title="Live stream error" message={live.error} onRetry={live.reconnect} />
      ) : null}

      {canStream && !latest && !live.error ? (
        <SectionCard>
          <LoadingState
            label={
              live.connection === "reconnecting"
                ? "Reconnecting to the live stream…"
                : "Waiting for the first snapshot…"
            }
          />
        </SectionCard>
      ) : null}

      {latest ? (
        <>
          <SectionCard
            title="Run progress"
            description="Snapshot fields are passed through from the Python live publisher."
            actions={
              <span className="sequence-chip">sequence {formatInteger(latest.sequence)}</span>
            }
          >
            {latest.is_final ? (
              <p className="inline-note note-success">
                <Radio size={15} />
                Final snapshot received. The SSE stream is complete.
              </p>
            ) : null}
            <div className="progress-block">
              <div className="progress-labels">
                <span>
                  Window {formatInteger(latest.current_window)} / {formatInteger(latest.total_windows)}
                </span>
                <span>{progress === null ? "—" : formatPercent(progress, 0)}</span>
              </div>
              <div
                className="progress-track"
                role="progressbar"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={progress ?? 0}
              >
                <div className="progress-fill" style={{ width: `${progress ?? 0}%` }} />
              </div>
            </div>
            <dl className="meta-grid">
              <div>
                <dt>Workload</dt>
                <dd>{latest.current_workload ?? "—"}</dd>
              </div>
              <div>
                <dt>Concurrency</dt>
                <dd>{formatInteger(latest.current_concurrency)}</dd>
              </div>
              <div>
                <dt>Repeat</dt>
                <dd>{formatInteger(latest.current_repeat)}</dd>
              </div>
              <div>
                <dt>Window seconds</dt>
                <dd>{formatDuration(latest.window_seconds)}</dd>
              </div>
              <div>
                <dt>Elapsed</dt>
                <dd>{formatDuration(latest.elapsed_seconds)}</dd>
              </div>
              <div>
                <dt>Measurement elapsed</dt>
                <dd>{formatDuration(latest.measurement_elapsed_seconds)}</dd>
              </div>
              <div>
                <dt>Snapshot time</dt>
                <dd>{formatDateTime(latest.timestamp_utc)}</dd>
              </div>
              <div>
                <dt>Run status</dt>
                <dd className="capitalize">{latest.experiment_status.replaceAll("_", " ")}</dd>
              </div>
            </dl>
            {latest.note ? <p className="inline-note">{latest.note}</p> : null}
          </SectionCard>

          <div className="two-column-grid">
            <SectionCard
              title="Throughput trend"
              description="Rolling throughput from each SSE snapshot, ordered by sequence."
            >
              <div className="chart-box">
                <ResponsiveContainer width="100%" height={260}>
                  <LineChart data={series} margin={{ top: 8, right: 12, bottom: 4, left: -10 }}>
                    <CartesianGrid stroke="#1e2b42" strokeDasharray="3 3" vertical={false} />
                    <XAxis
                      dataKey="sequence"
                      tick={{ fill: "#94a3b8", fontSize: 11 }}
                      tickLine={false}
                      axisLine={{ stroke: "#24324a" }}
                    />
                    <YAxis
                      tick={{ fill: "#94a3b8", fontSize: 12 }}
                      tickLine={false}
                      axisLine={false}
                    />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Line
                      type="monotone"
                      dataKey="throughput"
                      name="Throughput (req/s)"
                      stroke="#34d399"
                      strokeWidth={2}
                      dot={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </SectionCard>

            <SectionCard
              title="Latency trend"
              description="Rolling latency summary from each SSE snapshot."
            >
              <div className="chart-box">
                <ResponsiveContainer width="100%" height={260}>
                  <LineChart data={series} margin={{ top: 8, right: 12, bottom: 4, left: -8 }}>
                    <CartesianGrid stroke="#1e2b42" strokeDasharray="3 3" vertical={false} />
                    <XAxis
                      dataKey="sequence"
                      tick={{ fill: "#94a3b8", fontSize: 11 }}
                      tickLine={false}
                      axisLine={{ stroke: "#24324a" }}
                    />
                    <YAxis
                      tick={{ fill: "#94a3b8", fontSize: 12 }}
                      tickLine={false}
                      axisLine={false}
                      unit=" ms"
                    />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Legend wrapperStyle={{ fontSize: 12 }} />
                    <Line
                      type="monotone"
                      dataKey="mean"
                      name="Mean"
                      stroke="#818cf8"
                      strokeWidth={2}
                      dot={false}
                    />
                    <Line
                      type="monotone"
                      dataKey="median"
                      name="Median"
                      stroke="#38bdf8"
                      strokeWidth={2}
                      dot={false}
                    />
                    <Line
                      type="monotone"
                      dataKey="p95"
                      name="P95"
                      stroke="#f472b6"
                      strokeWidth={2}
                      dot={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </SectionCard>
          </div>

          <div className="two-column-grid">
            <SectionCard title="CPU trend" description="Whole-machine CPU reported by the OS monitor.">
              <div className="chart-box">
                <ResponsiveContainer width="100%" height={240}>
                  <LineChart data={series} margin={{ top: 8, right: 12, bottom: 4, left: -10 }}>
                    <CartesianGrid stroke="#1e2b42" strokeDasharray="3 3" vertical={false} />
                    <XAxis
                      dataKey="sequence"
                      tick={{ fill: "#94a3b8", fontSize: 11 }}
                      tickLine={false}
                      axisLine={{ stroke: "#24324a" }}
                    />
                    <YAxis
                      tick={{ fill: "#94a3b8", fontSize: 12 }}
                      tickLine={false}
                      axisLine={false}
                      unit="%"
                    />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Line
                      type="monotone"
                      dataKey="cpu"
                      name="CPU %"
                      stroke="#f59e0b"
                      strokeWidth={2}
                      dot={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </SectionCard>

            <SectionCard title="RAM trend" description="OS-reported used RAM percentage.">
              <div className="chart-box">
                <ResponsiveContainer width="100%" height={240}>
                  <LineChart data={series} margin={{ top: 8, right: 12, bottom: 4, left: -10 }}>
                    <CartesianGrid stroke="#1e2b42" strokeDasharray="3 3" vertical={false} />
                    <XAxis
                      dataKey="sequence"
                      tick={{ fill: "#94a3b8", fontSize: 11 }}
                      tickLine={false}
                      axisLine={{ stroke: "#24324a" }}
                    />
                    <YAxis
                      tick={{ fill: "#94a3b8", fontSize: 12 }}
                      tickLine={false}
                      axisLine={false}
                      unit="%"
                    />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Line
                      type="monotone"
                      dataKey="ramPct"
                      name="RAM used %"
                      stroke="#a78bfa"
                      strokeWidth={2}
                      dot={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </SectionCard>
          </div>
          <SectionCard
            title="SQL Server metrics"
            description="Only values reported by the Python SQL monitor are shown. Missing values stay unavailable."
          >
            {hasSqlMetrics ? (
              <div className="counter-grid">
                <div>
                  <span>Memory in use</span>
                  <strong>{formatMiB(sqlMetrics?.memory_mib)}</strong>
                </div>
                <div>
                  <span>Batch requests/s</span>
                  <strong>{formatNumber(sqlMetrics?.batch_requests_per_sec, 2)}</strong>
                </div>
                <div>
                  <span>Page life expectancy</span>
                  <strong>{formatNumber(sqlMetrics?.page_life_expectancy_sec, 0)} s</strong>
                </div>
                <div>
                  <span>DMV read time</span>
                  <strong>{formatNumber(sqlMetrics?.read_duration_ms, 2)} ms</strong>
                </div>
                <div>
                  <span>Sample age</span>
                  <strong>{formatNumber(sqlMetrics?.sample_age_seconds, 1)} s</strong>
                </div>
              </div>
            ) : (
              <p className="inline-note">
                <Server size={15} />
                SQL Server metrics are not reported in the current snapshots.
              </p>
            )}
            {sqlMetrics?.error ? (
              <p className="inline-note">
                <AlertTriangle size={15} />
                SQL monitor error: {sqlMetrics.error}
              </p>
            ) : null}
            {osMetrics?.error ? (
              <p className="inline-note">
                <AlertTriangle size={15} />
                OS monitor error: {osMetrics.error}
              </p>
            ) : null}
          </SectionCard>

          <div className="stat-grid">
            <StatCard
              icon={Activity}
              label="Rolling throughput"
              value={`${formatNumber(workload?.rolling_throughput_req_sec, 3)} req/s`}
              hint={`Overall ${formatNumber(workload?.throughput_req_sec, 3)} req/s`}
              tone="success"
            />
            <StatCard
              icon={Timer}
              label="Mean latency"
              value={`${formatNumber(workload?.rolling_latency_ms.mean, 2)} ms`}
              hint={`${formatInteger(workload?.rolling_latency_ms.sample_count)} samples`}
            />
            <StatCard
              icon={Gauge}
              label="P95 latency"
              value={`${formatNumber(workload?.rolling_latency_ms.p95, 2)} ms`}
              hint={`Median ${formatNumber(workload?.rolling_latency_ms.median, 2)} ms`}
              tone="warning"
            />
            <StatCard
              icon={Clock}
              label="Admitted requests"
              value={formatInteger(workload?.admitted_requests)}
              hint={`${formatInteger(workload?.completed_requests)} completed`}
              tone="accent"
            />
            <StatCard
              icon={Cpu}
              label="CPU"
              value={formatPercent(osMetrics?.cpu_total_pct)}
              hint={`SQL process ${formatPercent(osMetrics?.sql_process_cpu_pct_of_vm)}`}
            />
            <StatCard
              icon={MemoryStick}
              label="RAM used"
              value={formatPercent(osMetrics?.ram_used_pct)}
              hint={`${formatMiB(osMetrics?.ram_used_mib)} used`}
              tone="neutral"
            />
          </div>

          <SectionCard
            title="Request counters"
            description="Cumulative values from the latest snapshot for the active rollout."
          >
            <div className="counter-grid">
              <div>
                <span>Admitted</span>
                <strong>{formatInteger(workload?.admitted_requests)}</strong>
              </div>
              <div>
                <span>Completed</span>
                <strong>{formatInteger(workload?.completed_requests)}</strong>
              </div>
              <div>
                <span>Successful</span>
                <strong>{formatInteger(workload?.successful_requests)}</strong>
              </div>
              <div>
                <span>Failed</span>
                <strong>{formatInteger(workload?.failed_requests)}</strong>
              </div>
              <div>
                <span>In window</span>
                <strong>{formatInteger(workload?.successful_within_window)}</strong>
              </div>
              <div>
                <span>Late completions</span>
                <strong>{formatInteger(workload?.completed_after_window)}</strong>
              </div>
              <div>
                <span>Active workers</span>
                <strong>{formatInteger(workload?.active_workers)}</strong>
              </div>
            </div>
          </SectionCard>
        </>
      ) : null}
    </div>
  );
}
