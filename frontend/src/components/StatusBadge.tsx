import { humanizeStatus } from "../lib/format";

const STATUS_TONES: Record<string, string> = {
  completed: "success",
  completed_with_warnings: "warning",
  failed: "danger",
  running: "info",
  unknown: "neutral",
};

export function StatusBadge({ status }: { status: string }) {
  const tone = STATUS_TONES[status] ?? "neutral";
  return (
    <span className={`status-badge status-${tone}`}>
      <span className="status-dot" aria-hidden="true" />
      {humanizeStatus(status)}
    </span>
  );
}
