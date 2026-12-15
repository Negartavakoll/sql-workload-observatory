import {
  Activity,
  AlertTriangle,
  ArrowRight,
  FlaskConical,
  RefreshCw,
  Search,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { experimentsApi } from "../api/experiments";
import { EmptyState, ErrorState, LoadingState } from "../components/AsyncState";
import { PageHeader } from "../components/PageHeader";
import { SectionCard } from "../components/SectionCard";
import { StatusBadge } from "../components/StatusBadge";
import { useApiData } from "../hooks/useApiData";
import {
  countValue,
  formatDateTime,
  formatDuration,
  formatNumber,
  formatRelativeTime,
  humanizeStatus,
  shortExperimentId,
} from "../lib/format";

export function ExperimentsPage() {
  const state = useApiData(() => experimentsApi.list().then((response) => response.experiments), []);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [storageFilter, setStorageFilter] = useState("all");
  const [onlyProblems, setOnlyProblems] = useState(false);

  const experiments = useMemo(() => state.data ?? [], [state.data]);
  const sortedExperiments = useMemo(
    () => [...experiments].sort((a, b) => b.experimentId.localeCompare(a.experimentId)),
    [experiments],
  );
  const statuses = useMemo(
    () => Array.from(new Set(experiments.map((experiment) => experiment.status))).sort(),
    [experiments],
  );
  const storages = useMemo(
    () => Array.from(new Set(experiments.map((experiment) => experiment.storageLocation))).sort(),
    [experiments],
  );

  const filtered = useMemo(() => {
    const query = search.trim().toLowerCase();
    return sortedExperiments.filter((experiment) => {
      if (statusFilter !== "all" && experiment.status !== statusFilter) {
        return false;
      }
      if (storageFilter !== "all" && experiment.storageLocation !== storageFilter) {
        return false;
      }
      if (onlyProblems && experiment.problems.length === 0) {
        return false;
      }
      if (!query) {
        return true;
      }
      return [
        experiment.experimentId,
        experiment.directoryName,
        experiment.status,
        experiment.storageLocation,
        ...experiment.problems,
      ]
        .join(" ")
        .toLowerCase()
        .includes(query);
    });
  }, [onlyProblems, search, sortedExperiments, statusFilter, storageFilter]);

  const clearFilters = () => {
    setSearch("");
    setStatusFilter("all");
    setStorageFilter("all");
    setOnlyProblems(false);
  };

  return (
    <div className="page-stack">
      <PageHeader
        eyebrow="Inventory"
        title="Experiment history"
        description="Search discovered runs, filter by status or storage location, and open detailed reports."
        actions={
          <button className="button button-secondary" type="button" onClick={state.reload}>
            <RefreshCw size={15} />
            Refresh
          </button>
        }
      />

      <SectionCard>
        <div className="toolbar">
          <label className="search-field">
            <Search size={16} />
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search experiment id, status, or diagnostics"
              aria-label="Search experiments"
            />
          </label>
          <label className="field">
            <span>Status</span>
            <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
              <option value="all">All statuses</option>
              {statuses.map((status) => (
                <option key={status} value={status}>
                  {humanizeStatus(status)}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Storage</span>
            <select
              value={storageFilter}
              onChange={(event) => setStorageFilter(event.target.value)}
            >
              <option value="all">All locations</option>
              {storages.map((storage) => (
                <option key={storage} value={storage}>
                  {humanizeStatus(storage)}
                </option>
              ))}
            </select>
          </label>
          <label className="checkbox-field">
            <input
              type="checkbox"
              checked={onlyProblems}
              onChange={(event) => setOnlyProblems(event.target.checked)}
            />
            With diagnostics
          </label>
        </div>
      </SectionCard>

      {state.loading ? <LoadingState label="Loading experiment history…" /> : null}
      {state.error ? <ErrorState message={state.error} onRetry={state.reload} /> : null}

      {!state.loading && !state.error ? (
        <SectionCard
          title={`${filtered.length} experiment${filtered.length === 1 ? "" : "s"}`}
          description={
            filtered.length === experiments.length
              ? "Sorted newest first. All metadata comes from the backend discovery response."
              : `Filtered from ${experiments.length} discovered experiments.`
          }
        >
          {filtered.length === 0 ? (
            <EmptyState
              icon={FlaskConical}
              title={experiments.length === 0 ? "No experiments discovered" : "No matching experiments"}
              description={
                experiments.length === 0
                  ? "Run the Python workload engine and refresh. The backend does not invent experiment records."
                  : "Adjust the search text or filters to see more results."
              }
              action={
                experiments.length > 0 ? (
                  <button className="button button-secondary" type="button" onClick={clearFilters}>
                    Clear filters
                  </button>
                ) : null
              }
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
                    <th className="hide-md">Windows</th>
                    <th>Diagnostics</th>
                    <th aria-label="Actions" />
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((experiment) => {
                    const completedWindows = countValue(experiment.counts, "completed_windows");
                    const expectedWindows = countValue(experiment.counts, "expected_windows");
                    return (
                      <tr key={experiment.experimentId}>
                        <td>
                          <Link
                            className="table-link mono"
                            to={`/experiments/${encodeURIComponent(experiment.experimentId)}`}
                            title={experiment.experimentId}
                          >
                            {shortExperimentId(experiment.experimentId)}
                          </Link>
                          <span className="table-subtitle">
                            {formatRelativeTime(experiment.startedUtc)}
                          </span>
                        </td>
                        <td>
                          <StatusBadge status={experiment.status} />
                        </td>
                        <td className="hide-sm">
                          <span className="capitalize">{experiment.storageLocation}</span>
                        </td>
                        <td className="hide-md muted">{formatDateTime(experiment.startedUtc)}</td>
                        <td className="hide-sm">{formatDuration(experiment.durationSeconds)}</td>
                        <td className="hide-md">
                          {formatNumber(completedWindows ?? expectedWindows, 0)}
                          {expectedWindows !== null ? (
                            <span className="muted"> / {formatNumber(expectedWindows, 0)}</span>
                          ) : null}
                        </td>
                        <td>
                          {experiment.problems.length === 0 ? (
                            <span className="muted">None</span>
                          ) : (
                            <span className="problem-pill" title={experiment.problems[0]}>
                              <AlertTriangle size={13} />
                              {experiment.problems.length}
                            </span>
                          )}
                        </td>
                        <td>
                          <div className="row-actions">
                            {experiment.liveSnapshotsPresent ? (
                              <Link
                                className="icon-link"
                                to={`/live/${encodeURIComponent(experiment.experimentId)}`}
                                aria-label={`Open live monitoring for ${experiment.experimentId}`}
                                title="Live monitoring"
                              >
                                <Activity size={16} />
                              </Link>
                            ) : null}
                            <Link
                              className="icon-link"
                              to={`/experiments/${encodeURIComponent(experiment.experimentId)}`}
                              aria-label={`Open details for ${experiment.experimentId}`}
                              title="Experiment details"
                            >
                              <ArrowRight size={16} />
                            </Link>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </SectionCard>
      ) : null}
    </div>
  );
}
