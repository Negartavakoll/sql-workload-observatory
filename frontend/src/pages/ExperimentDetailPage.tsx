import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  Cpu,
  FileText,
  Gauge,
  GitCompare,
  Layers,
  MemoryStick,
  RefreshCw,
  Timer,
} from "lucide-react";
import { useMemo } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Bar,
  BarChart,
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
import { errorMessage, useApiData } from "../hooks/useApiData";
import { aggregateSummary } from "../lib/analytics";
import {
  countValue,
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

export function ExperimentDetailPage() {
  const { experimentId = "" } = useParams<{ experimentId: string }>();
  const state = useApiData(async () => {
    if (!experimentId) {
      throw new Error("Missing experiment id.");
    }
    const [metadataResult, manifestResult, summaryResult, windowsResult] = await Promise.allSettled(
      [
        experimentsApi.get(experimentId),
        experimentsApi.getManifest(experimentId),
        experimentsApi.getSummary(experimentId),
        experimentsApi.getWindows(experimentId),
      ] as const,
    );
    if (metadataResult.status === "rejected") {
      throw metadataResult.reason;
    }
    return {
      metadata: metadataResult.value,
      manifest: manifestResult.status === "fulfilled" ? manifestResult.value : null,
      manifestError:
        manifestResult.status === "rejected" ? errorMessage(manifestResult.reason) : null,
      summary: summaryResult.status === "fulfilled" ? summaryResult.value : null,
      summaryError:
        summaryResult.status === "rejected" ? errorMessage(summaryResult.reason) : null,
      windows: windowsResult.status === "fulfilled" ? windowsResult.value : null,
      windowsError:
        windowsResult.status === "rejected" ? errorMessage(windowsResult.reason) : null,
    };
  }, [experimentId]);

  const detail = state.data;
  const metadata = detail?.metadata ?? null;
  const summaryRows = useMemo(
    () =>
      [...(detail?.summary?.rows ?? [])].sort(
        (left, right) =>
          left.Workload.localeCompare(right.Workload) || left.Concurrency - right.Concurrency,
      ),
    [detail?.summary?.rows],
  );
  const windowRows = useMemo(
    () => [...(detail?.windows?.rows ?? [])].sort((left, right) => left.WindowIndex - right.WindowIndex),
    [detail?.windows?.rows],
  );
  const aggregate = useMemo(
    () => (detail?.summary ? aggregateSummary(experimentId, summaryRows) : null),
    [detail?.summary, experimentId, summaryRows],
  );

  const windowSeries = useMemo(
    () =>
      windowRows.map((row) => ({
        window: row.WindowIndex,
        label: `${row.Workload} c${row.Concurrency}`,
        mean: row.MeanMs,
        median: row.MedianMs,
        p95: row.P95Ms,
        throughput: row.ThroughputReqSec,
      })),
    [windowRows],
  );

  const resourceSeries = useMemo(
    () =>
      summaryRows.map((row) => ({
        name: `${row.Workload} c${row.Concurrency}`,
        cpu: row.MeanVMCPU,
        sqlCpu: row.MeanSQLProcessCPU,
        ram: row.MeanRamUsedMiB,
      })),
    [summaryRows],
  );

  const manifestText = useMemo(
    () => (detail?.manifest ? JSON.stringify(detail.manifest, null, 2) : ""),
    [detail?.manifest],
  );

  const diagnostics = useMemo(() => {
    if (!metadata) {
      return [] as Array<{ kind: string; message: string }>;
    }
    return [
      ...metadata.problems.map((message) => ({ kind: "problem", message })),
      ...metadata.errors.map((message) => ({ kind: "error", message })),
      ...metadata.warnings.map((message) => ({ kind: "warning", message })),
      ...metadata.outputValidation.map((message) => ({ kind: "validation", message })),
    ];
  }, [metadata]);

  return (
    <div className="page-stack">
      <PageHeader
        eyebrow="Experiment report"
        title={experimentId ? shortExperimentId(experimentId) : "Experiment details"}
        description={
          metadata
            ? `Started ${formatDateTime(metadata.startedUtc)} · ${metadata.storageLocation}`
            : "Metadata, manifest, and CSV report data served by the backend."
        }
        actions={
          <div className="button-row">
            <Link className="button button-ghost" to="/experiments">
              <ArrowLeft size={15} />
              Back
            </Link>
            {metadata?.liveSnapshotsPresent ? (
              <Link
                className="button button-secondary"
                to={`/live/${encodeURIComponent(experimentId)}`}
              >
                <Activity size={15} />
                Live
              </Link>
            ) : null}
            <Link
              className="button button-secondary"
              to={`/compare?ids=${encodeURIComponent(experimentId)}`}
            >
              <GitCompare size={15} />
              Compare
            </Link>
            <button className="button button-secondary" type="button" onClick={state.reload}>
              <RefreshCw size={15} />
              Refresh
            </button>
          </div>
        }
      />

      {state.loading ? <LoadingState label="Loading experiment report…" /> : null}
      {state.error ? <ErrorState message={state.error} onRetry={state.reload} /> : null}

      {!state.loading && !state.error && detail && metadata ? (
        <>
          <SectionCard
            title="Metadata"
            description={metadata.directoryName}
            actions={<StatusBadge status={metadata.status} />}
          >
            <dl className="meta-grid">
              <div>
                <dt>Storage</dt>
                <dd className="capitalize">{metadata.storageLocation}</dd>
              </div>
              <div>
                <dt>Status source</dt>
                <dd className="capitalize">{metadata.statusSource.replaceAll("_", " ")}</dd>
              </div>
              <div>
                <dt>Started</dt>
                <dd>{formatDateTime(metadata.startedUtc)}</dd>
              </div>
              <div>
                <dt>Ended</dt>
                <dd>{formatDateTime(metadata.endedUtc)}</dd>
              </div>
              <div>
                <dt>Duration</dt>
                <dd>{formatDuration(metadata.durationSeconds)}</dd>
              </div>
              <div>
                <dt>Latest snapshot</dt>
                <dd>
                  {formatInteger(metadata.latestSequence)}
                  <span className="muted"> · {formatDateTime(metadata.latestSnapshotTimestampUtc)}</span>
                </dd>
              </div>
              <div>
                <dt>Completed windows</dt>
                <dd>
                  {formatInteger(countValue(metadata.counts, "completed_windows"))}
                  <span className="muted">
                    {" "}
                    / {formatInteger(countValue(metadata.counts, "expected_windows"))}
                  </span>
                </dd>
              </div>
              <div>
                <dt>Request rows</dt>
                <dd>{formatInteger(countValue(metadata.counts, "request_rows"))}</dd>
              </div>
              <div>
                <dt>Manifest</dt>
                <dd>
                  {metadata.manifestValid ? "Valid" : metadata.manifestPresent ? "Invalid" : "Missing"}
                </dd>
              </div>
              <div>
                <dt>Live snapshots</dt>
                <dd>{metadata.liveSnapshotsPresent ? "Present" : "Missing"}</dd>
              </div>
            </dl>
          </SectionCard>

          {diagnostics.length > 0 ? (
            <SectionCard
              title="Diagnostics"
              description="Reported by the manifest and backend discovery. Problem text is not altered by the UI."
            >
              <ul className="diagnostic-list">
                {diagnostics.map((item, index) => (
                  <li key={`${item.kind}-${index}`}>
                    <span className={`diagnostic-kind kind-${item.kind}`}>{item.kind}</span>
                    <code>{item.message}</code>
                  </li>
                ))}
              </ul>
            </SectionCard>
          ) : null}

          {aggregate ? (
            <div className="stat-grid">
              <StatCard
                icon={Activity}
                label="Throughput"
                value={`${formatNumber(aggregate.throughputReqSec, 3)} req/s`}
                hint={`${formatInteger(aggregate.successfulWithinWindow)} in-window requests`}
                tone="success"
              />
              <StatCard
                icon={Timer}
                label="Average latency"
                value={`${formatNumber(aggregate.meanLatencyMs, 2)} ms`}
                hint={`${formatInteger(aggregate.latencySamples)} successful samples`}
              />
              <StatCard
                icon={Gauge}
                label="Median latency"
                value={`${formatNumber(aggregate.medianOfMediansMs, 2)} ms`}
                hint="Weighted average of summary medians"
                tone="neutral"
              />
              <StatCard
                icon={Gauge}
                label="P95 latency"
                value={`${formatNumber(aggregate.averageP95Ms, 2)} ms`}
                hint="Weighted average of summary P95 rows"
                tone="warning"
              />
              <StatCard
                icon={Cpu}
                label="Mean CPU"
                value={formatPercent(aggregate.cpuPct)}
                hint={`SQL process ${formatPercent(aggregate.sqlProcessCpuPct)}`}
                tone="accent"
              />
              <StatCard
                icon={MemoryStick}
                label="Memory used"
                value={formatMiB(aggregate.memoryUsedMiB)}
                hint={`${formatMiB(aggregate.memoryAvailableMiB)} available`}
                tone="neutral"
              />
            </div>
          ) : null}

          {detail.summaryError ? (
            <SectionCard title="Summary report unavailable">
              <ErrorState
                title="Could not read experiment_summary.csv"
                message={detail.summaryError}
                onRetry={state.reload}
              />
            </SectionCard>
          ) : null}

          <div className="two-column-grid">
            <SectionCard
              title="Latency by measurement window"
              description="Values are copied from windows.csv. Null values remain gaps."
            >
              {windowSeries.length === 0 ? (
                <EmptyState
                  icon={Timer}
                  title="No window rows"
                  description={
                    detail.windowsError ?? "windows.csv contains no measurement windows for this run."
                  }
                />
              ) : (
                <div className="chart-box">
                  <ResponsiveContainer width="100%" height={300}>
                    <LineChart data={windowSeries} margin={{ top: 8, right: 12, bottom: 4, left: -8 }}>
                      <CartesianGrid stroke="#1e2b42" strokeDasharray="3 3" vertical={false} />
                      <XAxis
                        dataKey="window"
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
              )}
            </SectionCard>

            <SectionCard
              title="Throughput by measurement window"
              description="Successful in-window requests divided by window seconds."
            >
              {windowSeries.length === 0 ? (
                <EmptyState
                  icon={Activity}
                  title="No throughput samples"
                  description={detail.windowsError ?? "No measurement windows were available."}
                />
              ) : (
                <div className="chart-box">
                  <ResponsiveContainer width="100%" height={300}>
                    <LineChart data={windowSeries} margin={{ top: 8, right: 12, bottom: 4, left: -8 }}>
                      <CartesianGrid stroke="#1e2b42" strokeDasharray="3 3" vertical={false} />
                      <XAxis
                        dataKey="window"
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
                      <Legend wrapperStyle={{ fontSize: 12 }} />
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
              )}
            </SectionCard>
          </div>

          <div className="two-column-grid">
            <SectionCard
              title="CPU by workload group"
              description="Mean values from experiment_summary.csv, pooled over monitor samples."
            >
              {resourceSeries.length === 0 ? (
                <EmptyState
                  icon={Cpu}
                  title="No CPU summary rows"
                  description={detail.summaryError ?? "No summary rows were available for this run."}
                />
              ) : (
                <div className="chart-box">
                  <ResponsiveContainer width="100%" height={280}>
                    <BarChart data={resourceSeries} margin={{ top: 8, right: 8, bottom: 46, left: -12 }}>
                      <CartesianGrid stroke="#1e2b42" strokeDasharray="3 3" vertical={false} />
                      <XAxis
                        dataKey="name"
                        angle={-28}
                        textAnchor="end"
                        height={58}
                        tick={{ fill: "#94a3b8", fontSize: 10 }}
                        tickLine={false}
                        axisLine={{ stroke: "#24324a" }}
                      />
                      <YAxis
                        tick={{ fill: "#94a3b8", fontSize: 12 }}
                        tickLine={false}
                        axisLine={false}
                        unit="%"
                      />
                      <Tooltip contentStyle={TOOLTIP_STYLE} cursor={{ fill: "rgba(245, 158, 11, 0.08)" }} />
                      <Legend wrapperStyle={{ fontSize: 12 }} />
                      <Bar
                        dataKey="cpu"
                        name="VM CPU %"
                        fill="#f59e0b"
                        radius={[5, 5, 0, 0]}
                        isAnimationActive={false}
                      />
                      <Bar
                        dataKey="sqlCpu"
                        name="SQL process CPU %"
                        fill="#fb923c"
                        radius={[5, 5, 0, 0]}
                        isAnimationActive={false}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </SectionCard>

            <SectionCard
              title="Memory by workload group"
              description="Mean used RAM from experiment_summary.csv, weighted by OS sample count."
            >
              {resourceSeries.length === 0 ? (
                <EmptyState
                  icon={MemoryStick}
                  title="No memory summary rows"
                  description={detail.summaryError ?? "No summary rows were available for this run."}
                />
              ) : (
                <div className="chart-box">
                  <ResponsiveContainer width="100%" height={280}>
                    <BarChart data={resourceSeries} margin={{ top: 8, right: 8, bottom: 46, left: -4 }}>
                      <CartesianGrid stroke="#1e2b42" strokeDasharray="3 3" vertical={false} />
                      <XAxis
                        dataKey="name"
                        angle={-28}
                        textAnchor="end"
                        height={58}
                        tick={{ fill: "#94a3b8", fontSize: 10 }}
                        tickLine={false}
                        axisLine={{ stroke: "#24324a" }}
                      />
                      <YAxis
                        tick={{ fill: "#94a3b8", fontSize: 12 }}
                        tickLine={false}
                        axisLine={false}
                        unit=" MiB"
                      />
                      <Tooltip contentStyle={TOOLTIP_STYLE} cursor={{ fill: "rgba(167, 139, 250, 0.08)" }} />
                      <Legend wrapperStyle={{ fontSize: 12 }} />
                      <Bar
                        dataKey="ram"
                        name="RAM used (MiB)"
                        fill="#a78bfa"
                        radius={[5, 5, 0, 0]}
                        isAnimationActive={false}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </SectionCard>
          </div>

          <SectionCard
            title="Summary measurements"
            description="One row per workload and concurrency pair from experiment_summary.csv."
            actions={<Layers size={17} className="muted-icon" />}
          >
            {summaryRows.length === 0 ? (
              <EmptyState
                icon={FileText}
                title="No summary rows"
                description={detail.summaryError ?? "experiment_summary.csv contains no data rows."}
              />
            ) : (
              <div className="table-scroll table-tall">
                <table className="data-table compact-table">
                  <thead>
                    <tr>
                      <th>Workload</th>
                      <th>Conc.</th>
                      <th>Reps</th>
                      <th>Seconds</th>
                      <th>Success</th>
                      <th>Throughput</th>
                      <th>Mean ms</th>
                      <th>Median ms</th>
                      <th>P95 ms</th>
                      <th>CPU %</th>
                      <th>RAM</th>
                      <th>SQL req/s</th>
                      <th>SQL read ms</th>
                      <th>Drain s</th>
                    </tr>
                  </thead>
                  <tbody>
                    {summaryRows.map((row) => (
                      <tr key={`${row.Workload}-${row.Concurrency}`}>
                        <td>{row.Workload}</td>
                        <td>{row.Concurrency}</td>
                        <td>{row.Repetitions}</td>
                        <td>{formatNumber(row.MeasurementSeconds, 0)}</td>
                        <td>{formatInteger(row.TotalSuccessfulWithinWindow)}</td>
                        <td>{formatNumber(row.ThroughputReqSec, 3)}</td>
                        <td>{formatNumber(row.MeanMs, 2)}</td>
                        <td>{formatNumber(row.MedianMs, 2)}</td>
                        <td>{formatNumber(row.P95Ms, 2)}</td>
                        <td>{formatPercent(row.MeanVMCPU)}</td>
                        <td>{formatMiB(row.MeanRamUsedMiB)}</td>
                        <td>{formatNumber(row.MeanBatchRequestsPerSec, 2)}</td>
                        <td>{formatNumber(row.MeanSQLReadMs, 2)}</td>
                        <td>{formatNumber(row.MaxDrainSeconds, 2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </SectionCard>

          <SectionCard
            title="Measurement windows"
            description={`${windowRows.length} rows from windows.csv, ordered by WindowIndex.`}
          >
            {windowRows.length === 0 ? (
              <EmptyState
                icon={FileText}
                title="No measurement windows"
                description={detail.windowsError ?? "windows.csv contains no measurement rows."}
              />
            ) : (
              <div className="table-scroll table-tall">
                <table className="data-table compact-table">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Workload</th>
                      <th>Conc.</th>
                      <th>Block</th>
                      <th>Order</th>
                      <th>Started</th>
                      <th>Sec</th>
                      <th>Success</th>
                      <th>Failed</th>
                      <th>Late</th>
                      <th>Drain s</th>
                      <th>Throughput</th>
                      <th>Mean ms</th>
                      <th>Median ms</th>
                      <th>P95 ms</th>
                    </tr>
                  </thead>
                  <tbody>
                    {windowRows.map((row) => (
                      <tr key={row.WindowIndex}>
                        <td className="mono">{row.WindowIndex}</td>
                        <td>{row.Workload}</td>
                        <td>{row.Concurrency}</td>
                        <td>{row.Block}</td>
                        <td>{row.OrderInBlock}</td>
                        <td className="muted">{formatDateTime(row.WindowStartUTC)}</td>
                        <td>{row.WindowSeconds}</td>
                        <td>{formatInteger(row.SuccessfulWithinWindow)}</td>
                        <td>{formatInteger(row.FailedAdmitted)}</td>
                        <td>{formatInteger(row.CompletedAfterWindow)}</td>
                        <td>{formatNumber(row.DrainSeconds, 2)}</td>
                        <td>{formatNumber(row.ThroughputReqSec, 3)}</td>
                        <td>{formatNumber(row.MeanMs, 2)}</td>
                        <td>{formatNumber(row.MedianMs, 2)}</td>
                        <td>{formatNumber(row.P95Ms, 2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </SectionCard>

          <SectionCard
            title="Manifest"
            description="Raw manifest.json returned by the backend, including fields the UI does not interpret."
            actions={<FileText size={17} className="muted-icon" />}
          >
            {detail.manifest ? (
              <details className="manifest-panel">
                <summary>Show raw manifest.json</summary>
                <pre>{manifestText}</pre>
              </details>
            ) : (
              <EmptyState
                icon={AlertTriangle}
                title="Manifest unavailable"
                description={detail.manifestError ?? "manifest.json was not found for this experiment."}
              />
            )}
          </SectionCard>
        </>
      ) : null}
    </div>
  );
}
