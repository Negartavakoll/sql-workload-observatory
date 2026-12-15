import { GitCompare, RefreshCw, SlidersHorizontal } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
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
import { StatusBadge } from "../components/StatusBadge";
import { errorMessage, useApiData } from "../hooks/useApiData";
import {
  aggregateSummary,
  COMPARISON_METRICS,
  isCompletedStatus,
  type ComparisonMetric,
} from "../lib/analytics";
import {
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

const MAX_SELECTION = 4;

function parseIds(value: string | null): string[] {
  if (!value) {
    return [];
  }
  return Array.from(new Set(value.split(",").map((id) => id.trim()).filter(Boolean))).slice(
    0,
    MAX_SELECTION,
  );
}

function activeIdsKey(ids: string[]): string {
  return ids.join(",");
}

function metricCell(value: number | null, key: ComparisonMetric): string {
  if (key === "memoryUsedMiB") {
    return formatMiB(value);
  }
  if (key === "cpuPct") {
    return formatPercent(value);
  }
  if (key === "throughputReqSec") {
    return formatNumber(value, 3);
  }
  return formatNumber(value, 2);
}

export function ComparePage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const experimentsState = useApiData(
    () => experimentsApi.list().then((response) => response.experiments),
    [],
  );
  const experiments = useMemo(
    () => experimentsState.data ?? [],
    [experimentsState.data],
  );
  const sortedExperiments = useMemo(
    () => [...experiments].sort((a, b) => b.experimentId.localeCompare(a.experimentId)),
    [experiments],
  );
  const [selectedIds, setSelectedIds] = useState<string[]>(() => parseIds(searchParams.get("ids")));
  const [metric, setMetric] = useState<ComparisonMetric>("averageP95Ms");
  const initialized = useRef(false);

  useEffect(() => {
    if (initialized.current || experiments.length === 0) {
      return;
    }
    initialized.current = true;
    if (selectedIds.length > 0) {
      return;
    }
    const defaults = sortedExperiments
      .filter((experiment) => experiment.manifestValid && isCompletedStatus(experiment.status))
      .slice(0, 2)
      .map((experiment) => experiment.experimentId);
    if (defaults.length > 0) {
      setSelectedIds(defaults);
    }
  }, [experiments.length, selectedIds.length, sortedExperiments]);

  useEffect(() => {
    if (activeIdsKey(selectedIds) === activeIdsKey(parseIds(searchParams.get("ids")))) {
      return;
    }
    setSearchParams(selectedIds.length > 0 ? { ids: selectedIds.join(",") } : {}, { replace: true });
  }, [searchParams, selectedIds, setSearchParams]);

  const selectionKey = selectedIds.join("|");
  const summariesState = useApiData(async () => {
    if (selectedIds.length === 0) {
      return [];
    }
    const results = await Promise.allSettled(
      selectedIds.map((experimentId) => experimentsApi.getSummary(experimentId)),
    );
    return results.map((result, index) => {
      const experimentId = selectedIds[index];
      return {
        experimentId,
        metadata: experiments.find((experiment) => experiment.experimentId === experimentId) ?? null,
        aggregate:
          result.status === "fulfilled"
            ? aggregateSummary(experimentId, result.value.rows)
            : null,
        error: result.status === "rejected" ? errorMessage(result.reason) : null,
      };
    });
  }, [selectionKey, experiments.length]);

  const comparisonRows = summariesState.data ?? [];
  const metricDefinition =
    COMPARISON_METRICS.find((definition) => definition.key === metric) ?? COMPARISON_METRICS[0];
  const chartData = comparisonRows
    .filter((row) => row.aggregate !== null)
    .map((row) => ({
      name: shortExperimentId(row.experimentId),
      value: row.aggregate?.[metric] ?? null,
    }))
    .filter((point) => point.value !== null);
  const selectedExperiments = selectedIds
    .map((experimentId) => sortedExperiments.find((experiment) => experiment.experimentId === experimentId))
    .filter((experiment) => experiment !== undefined);
  const comparisonErrors = comparisonRows.filter((row) => row.error !== null);

  const toggleSelection = (experimentId: string) => {
    setSelectedIds((previous) => {
      if (previous.includes(experimentId)) {
        return previous.filter((id) => id !== experimentId);
      }
      if (previous.length >= MAX_SELECTION) {
        return previous;
      }
      return [...previous, experimentId];
    });
  };

  const refresh = () => {
    experimentsState.reload();
    summariesState.reload();
  };

  return (
    <div className="page-stack">
      <PageHeader
        eyebrow="Analysis"
        title="Compare experiments"
        description="Compare pooled latency, throughput, CPU, and memory from real summary reports."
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
        <SectionCard
          title="Select experiments"
          description={`Choose up to ${MAX_SELECTION}. Only experiments with readable summary reports produce values.`}
          actions={
            selectedIds.length > 0 ? (
              <button className="button button-ghost" type="button" onClick={() => setSelectedIds([])}>
                Clear selection
              </button>
            ) : null
          }
        >
          {sortedExperiments.length === 0 ? (
            <EmptyState
              icon={GitCompare}
              title="No experiments to compare"
              description="Run an experiment first. Comparison uses experiment_summary.csv rows from the backend."
            />
          ) : (
            <ul className="selection-list">
              {sortedExperiments.map((experiment) => {
                const checked = selectedIds.includes(experiment.experimentId);
                const disabled = !checked && selectedIds.length >= MAX_SELECTION;
                return (
                  <li
                    className={`selection-row ${checked ? "selection-row-checked" : ""} ${
                      disabled ? "selection-row-disabled" : ""
                    }`}
                    key={experiment.experimentId}
                  >
                    <label className="selection-label">
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={disabled}
                        onChange={() => toggleSelection(experiment.experimentId)}
                      />
                      <span className="mono selection-id" title={experiment.experimentId}>
                        {shortExperimentId(experiment.experimentId)}
                      </span>
                      <StatusBadge status={experiment.status} />
                      <span className="muted selection-storage">{experiment.storageLocation}</span>
                    </label>
                    <Link
                      className="icon-link"
                      to={`/experiments/${encodeURIComponent(experiment.experimentId)}`}
                      aria-label={`Open ${experiment.experimentId}`}
                    >
                      <SlidersHorizontal size={16} />
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
        </SectionCard>
      ) : null}

      {selectedIds.length < 2 ? (
        <EmptyState
          icon={GitCompare}
          title="Select at least two experiments"
          description="The comparison chart and metric table appear after two experiments are selected."
        />
      ) : null}

      {selectedIds.length >= 2 && summariesState.loading ? (
        <LoadingState label="Loading summary reports…" />
      ) : null}
      {selectedIds.length >= 2 && summariesState.error ? (
        <ErrorState
          title="Comparison data unavailable"
          message={summariesState.error}
          onRetry={summariesState.reload}
        />
      ) : null}

      {selectedIds.length >= 2 &&
      !summariesState.loading &&
      !summariesState.error &&
      comparisonErrors.length > 0 ? (
        <SectionCard
          title="Some summaries are unavailable"
          description="The remaining experiments still use their real summary rows."
        >
          <ul className="diagnostic-list">
            {comparisonErrors.map((row) => (
              <li key={row.experimentId}>
                <span className="diagnostic-kind kind-error">summary</span>
                <code>
                  {row.experimentId}: {row.error}
                </code>
              </li>
            ))}
          </ul>
        </SectionCard>
      ) : null}

      {selectedIds.length >= 2 && !summariesState.loading && !summariesState.error ? (
        chartData.length === 0 ? (
          <EmptyState
            icon={GitCompare}
            title="No comparable metric values"
            description="The selected experiments have no readable summary rows for this metric."
          />
        ) : (
          <SectionCard
            title="Metric comparison"
            description="Values are pooled from experiment_summary.csv. Median and P95 are weighted averages of summary groups, not pooled raw requests."
            actions={
              <select
                className="select-compact"
                value={metric}
                onChange={(event) => setMetric(event.target.value as ComparisonMetric)}
                aria-label="Comparison metric"
              >
                {COMPARISON_METRICS.map((definition) => (
                  <option key={definition.key} value={definition.key}>
                    {definition.label}
                  </option>
                ))}
              </select>
            }
          >
            <div className="chart-box">
              <ResponsiveContainer width="100%" height={320}>
                <BarChart data={chartData} margin={{ top: 8, right: 12, bottom: 8, left: 0 }}>
                  <CartesianGrid stroke="#1e2b42" strokeDasharray="3 3" vertical={false} />
                  <XAxis
                    dataKey="name"
                    tick={{ fill: "#94a3b8", fontSize: 11 }}
                    tickLine={false}
                    axisLine={{ stroke: "#24324a" }}
                  />
                  <YAxis
                    tick={{ fill: "#94a3b8", fontSize: 12 }}
                    tickLine={false}
                    axisLine={false}
                    unit={metricDefinition.unit ? ` ${metricDefinition.unit}` : undefined}
                  />
                  <Tooltip contentStyle={TOOLTIP_STYLE} cursor={{ fill: "rgba(56, 189, 248, 0.08)" }} />
                  <Bar
                    dataKey="value"
                    name={metricDefinition.label}
                    fill="#38bdf8"
                    radius={[6, 6, 0, 0]}
                    isAnimationActive={false}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </SectionCard>
        )
      ) : null}

      {selectedIds.length >= 2 && !summariesState.loading && !summariesState.error ? (
        <SectionCard
          title="Metric table"
          description="Average uses pooled sample weights. Median* and P95* are weighted averages of the summary group values because the API does not return a pooled raw-request distribution."
        >
          <div className="table-scroll">
            <table className="data-table compact-table">
              <thead>
                <tr>
                  <th>Experiment</th>
                  <th>Status</th>
                  <th className="hide-sm">Workloads</th>
                  <th>Avg latency</th>
                  <th>Median*</th>
                  <th>P95*</th>
                  <th>Throughput</th>
                  <th>CPU</th>
                  <th>RAM</th>
                  <th>Samples</th>
                </tr>
              </thead>
              <tbody>
                {comparisonRows.map((row) => {
                  const aggregate = row.aggregate;
                  return (
                    <tr key={row.experimentId} title={row.error ?? undefined}>
                      <td>
                        <Link
                          className="table-link mono"
                          to={`/experiments/${encodeURIComponent(row.experimentId)}`}
                          title={row.experimentId}
                        >
                          {shortExperimentId(row.experimentId)}
                        </Link>
                      </td>
                      <td>
                        {row.metadata ? (
                          <StatusBadge status={row.metadata.status} />
                        ) : (
                          <span className="muted">Unavailable</span>
                        )}
                      </td>
                      <td className="hide-sm">
                        {aggregate ? aggregate.workloads.join(", ") : <span className="muted">No summary</span>}
                      </td>
                      <td>{metricCell(aggregate?.meanLatencyMs ?? null, "meanLatencyMs")}</td>
                      <td>{metricCell(aggregate?.medianOfMediansMs ?? null, "medianOfMediansMs")}</td>
                      <td>{metricCell(aggregate?.averageP95Ms ?? null, "averageP95Ms")}</td>
                      <td>{metricCell(aggregate?.throughputReqSec ?? null, "throughputReqSec")}</td>
                      <td>{metricCell(aggregate?.cpuPct ?? null, "cpuPct")}</td>
                      <td>{metricCell(aggregate?.memoryUsedMiB ?? null, "memoryUsedMiB")}</td>
                      <td>{aggregate ? formatInteger(aggregate.latencySamples) : "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </SectionCard>
      ) : null}

      {selectedExperiments.length > 0 ? (
        <p className="footnote">
          Selected: {selectedExperiments.map((experiment) => experiment.experimentId).join(" · ")}
        </p>
      ) : null}
    </div>
  );
}
