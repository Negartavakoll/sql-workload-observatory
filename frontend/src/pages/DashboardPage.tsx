import {
  Activity,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  FlaskConical,
  RefreshCw,
} from "lucide-react";
import { useMemo } from "react";
import { Link } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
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
import { aggregateByWorkload, computeExperimentStats, isCompletedStatus } from "../lib/analytics";
import {
  countValue,
  formatDateTime,
  formatDuration,
  formatNumber,
  shortExperimentId,
} from "../lib/format";

const TOOLTIP_STYLE = {
  background: "#0f1a2e",
  border: "1px solid #24324a",
  borderRadius: 10,
  color: "#e2e8f0",
};

export function DashboardPage() {
  const experimentsState = useApiData(
    () => experimentsApi.list().then((response) => response.experiments),
    [],
  );
  const experiments = useMemo(() => experimentsState.data ?? [], [experimentsState.data]);

  const sortedExperiments = useMemo(
    () => [...experiments].sort((a, b) => b.experimentId.localeCompare(a.experimentId)),
    [experiments],
  );
  const recentExperiments = sortedExperiments.slice(0, 8);
  const stats = useMemo(() => computeExperimentStats(experiments), [experiments]);

  const chartCandidates = useMemo(
    () =>
      sortedExperiments
        .filter(
          (experiment) =>
            experiment.manifestValid &&
            isCompletedStatus(experiment.status) &&
            experiment.storageLocation !== "staging",
        )
        .slice(0, 4),
    [sortedExperiments],
  );
  const candidateKey = chartCandidates.map((experiment) => experiment.experimentId).join("|");

  const performanceState = useApiData(async () => {
    if (chartCandidates.length === 0) {
      return [];
    }
    const settled = await Promise.allSettled(
      chartCandidates.map((experiment) => experimentsApi.getSummary(experiment.experimentId)),
    );
    const summaries = settled.flatMap((result, index) =>
      result.status === "fulfilled"
        ? [{ experimentId: chartCandidates[index].experimentId, rows: result.value.rows }]
        : [],
    );
    return aggregateByWorkload(summaries);
  }, [candidateKey]);

  const performance = performanceState.data ?? [];
  const refresh = () => {
    experimentsState.reload();
    performanceState.reload();
  };

  return (
    <div className="page-stack">
      <PageHeader
        eyebrow="Overview"
        title="Workload dashboard"
        description="Experiment inventory and pooled performance summaries served by the Spring Boot API."
        actions={
          <button className="button button-secondary" type="button" onClick={refresh}>
            <RefreshCw size={15} />
            Refresh
          </button>
        }
      />

      {experimentsState.loading ? <LoadingState label="Loading experiments…" /> : null}
      {experimentsState.error ? (
        <ErrorState message={experimentsState.error} onRetry={experimentsState.reload} />
      ) : null}

      {!experimentsState.loading && !experimentsState.error ? (
        <>
          <div className="stat-grid">
            <StatCard
              icon={FlaskConical}
              label="Experiments"
              value={stats.total}
              hint={`${stats.withProblems} with diagnostics`}
            />
            <StatCard
              icon={CheckCircle2}
              label="Completed"
              value={stats.completed}
              hint="Final reports available"
              tone="success"
            />
            <StatCard
              icon={Activity}
              label="Running"
              value={stats.running}
              hint={`${stats.staging} staging`}
              tone="accent"
            />
            <StatCard
              icon={AlertTriangle}
              label="Failed"
              value={stats.failed}
              hint="Inspect reports and diagnostics"
              tone="danger"
            />
            <StatCard
              icon={Clock}
              label="Unknown"
              value={stats.unknown}
              hint="No valid status source"
              tone="neutral"
            />
          </div>

          <div className="two-column-grid">
            <SectionCard
              title="P95 latency by workload"
              description="Sample-weighted across summary rows from recent completed experiments."
            >
              {performanceState.loading ? <LoadingState label="Loading summary data…" /> : null}
              {performanceState.error ? (
                <ErrorState
                  title="Summary data unavailable"
                  message={performanceState.error}
                  onRetry={performanceState.reload}
                />
              ) : null}
              {!performanceState.loading && !performanceState.error && performance.length === 0 ? (
                <EmptyState
                  icon={FlaskConical}
                  title="No completed summaries yet"
                  description="Charts appear after the backend discovers a completed experiment with readable CSV reports."
                />
              ) : null}
              {performance.length > 0 ? (
                <div className="chart-box">
                  <ResponsiveContainer width="100%" height={280}>
                    <BarChart data={performance} margin={{ top: 8, right: 8, bottom: 4, left: -12 }}>
                      <CartesianGrid stroke="#1e2b42" strokeDasharray="3 3" vertical={false} />
                      <XAxis
                        dataKey="workload"
                        tick={{ fill: "#94a3b8", fontSize: 12 }}
                        tickLine={false}
                        axisLine={{ stroke: "#24324a" }}
                      />
                      <YAxis
                        tick={{ fill: "#94a3b8", fontSize: 12 }}
                        tickLine={false}
                        axisLine={false}
                        unit=" ms"
                      />
                      <Tooltip contentStyle={TOOLTIP_STYLE} cursor={{ fill: "rgba(56, 189, 248, 0.08)" }} />
                      <Bar
                        dataKey="p95LatencyMs"
                        name="P95 latency (ms)"
                        fill="#38bdf8"
                        radius={[6, 6, 0, 0]}
                        isAnimationActive={false}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : null}
            </SectionCard>

            <SectionCard
              title="Throughput by workload"
              description="Successful in-window requests divided by pooled measurement seconds."
            >
              {performanceState.loading ? <LoadingState label="Loading summary data…" /> : null}
              {!performanceState.loading && performance.length === 0 && !performanceState.error ? (
                <EmptyState
                  icon={Activity}
                  title="No throughput samples yet"
                  description="Throughput is computed from real summary rows without recalculating the backend metrics."
                />
              ) : null}
              {performance.length > 0 ? (
                <div className="chart-box">
                  <ResponsiveContainer width="100%" height={280}>
                    <BarChart data={performance} margin={{ top: 8, right: 8, bottom: 4, left: -12 }}>
                      <CartesianGrid stroke="#1e2b42" strokeDasharray="3 3" vertical={false} />
                      <XAxis
                        dataKey="workload"
                        tick={{ fill: "#94a3b8", fontSize: 12 }}
                        tickLine={false}
                        axisLine={{ stroke: "#24324a" }}
                      />
                      <YAxis
                        tick={{ fill: "#94a3b8", fontSize: 12 }}
                        tickLine={false}
                        axisLine={false}
                      />
                      <Tooltip contentStyle={TOOLTIP_STYLE} cursor={{ fill: "rgba(52, 211, 153, 0.08)" }} />
                      <Bar
                        dataKey="throughputReqSec"
                        name="Throughput (req/s)"
                        fill="#34d399"
                        radius={[6, 6, 0, 0]}
                        isAnimationActive={false}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : null}
            </SectionCard>
          </div>

          <SectionCard
            title="Recent experiments"
            description={`Latest ${recentExperiments.length} of ${experiments.length} discovered experiments.`}
            actions={
              <Link className="button button-ghost" to="/experiments">
                View all
                <ArrowRight size={15} />
              </Link>
            }
          >
            {recentExperiments.length === 0 ? (
              <EmptyState
                icon={FlaskConical}
                title="No experiments discovered"
                description="Run the Python workload engine, then refresh. The backend reads the experiments directory directly."
              />
            ) : (
              <div className="table-scroll">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Experiment</th>
                      <th>Status</th>
                      <th className="hide-sm">Storage</th>
                      <th className="hide-md">Started</th>
                      <th className="hide-sm">Duration</th>
                      <th>Windows</th>
                      <th aria-label="Open" />
                    </tr>
                  </thead>
                  <tbody>
                    {recentExperiments.map((experiment) => (
                      <tr key={experiment.experimentId}>
                        <td>
                          <Link
                            className="table-link mono"
                            to={`/experiments/${encodeURIComponent(experiment.experimentId)}`}
                            title={experiment.experimentId}
                          >
                            {shortExperimentId(experiment.experimentId)}
                          </Link>
                          {experiment.problems.length > 0 ? (
                            <span className="inline-warning" title={experiment.problems.join("\n")}>
                              <AlertTriangle size={13} />
                            </span>
                          ) : null}
                        </td>
                        <td>
                          <StatusBadge status={experiment.status} />
                        </td>
                        <td className="hide-sm">
                          <span className="capitalize">{experiment.storageLocation}</span>
                        </td>
                        <td className="hide-md muted">{formatDateTime(experiment.startedUtc)}</td>
                        <td className="hide-sm">{formatDuration(experiment.durationSeconds)}</td>
                        <td>
                          {formatNumber(
                            countValue(experiment.counts, "completed_windows") ??
                              countValue(experiment.counts, "expected_windows"),
                            0,
                          )}
                        </td>
                        <td>
                          <Link
                            className="icon-link"
                            to={`/experiments/${encodeURIComponent(experiment.experimentId)}`}
                            aria-label={`Open ${experiment.experimentId}`}
                          >
                            <ArrowRight size={16} />
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </SectionCard>
        </>
      ) : null}
    </div>
  );
}
