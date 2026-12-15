import { useCallback, useEffect, useState } from "react";
import { liveStreamUrl } from "../api/experiments";
import type { LiveSnapshot } from "../api/types";

export type LiveConnectionState =
  | "idle"
  | "connecting"
  | "live"
  | "reconnecting"
  | "ended"
  | "error";

export interface LiveSnapshotState {
  connection: LiveConnectionState;
  snapshots: LiveSnapshot[];
  latest: LiveSnapshot | null;
  error: string | null;
}

const INITIAL_STATE: LiveSnapshotState = {
  connection: "idle",
  snapshots: [],
  latest: null,
  error: null,
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isLiveSnapshot(value: unknown): value is LiveSnapshot {
  if (!isRecord(value)) {
    return false;
  }
  return (
    typeof value.sequence === "number" &&
    typeof value.run_id === "string" &&
    typeof value.experiment_status === "string" &&
    typeof value.is_final === "boolean" &&
    isRecord(value.os) &&
    isRecord(value.sql_server) &&
    isRecord(value.workload)
  );
}

export function useLiveSnapshots(experimentId: string | null, enabled: boolean) {
  const [state, setState] = useState<LiveSnapshotState>(INITIAL_STATE);
  const [generation, setGeneration] = useState(0);

  useEffect(() => {
    if (!experimentId || !enabled) {
      setState(INITIAL_STATE);
      return;
    }

    let disposed = false;
    let finalReceived = false;
    setState({ connection: "connecting", snapshots: [], latest: null, error: null });

    const source = new EventSource(liveStreamUrl(experimentId));

    const handleSnapshot = (event: Event) => {
      if (disposed) {
        return;
      }
      const message = event as MessageEvent<string>;
      try {
        const parsed: unknown = JSON.parse(message.data);
        if (!isLiveSnapshot(parsed)) {
          throw new Error("The snapshot payload is missing required fields.");
        }
        setState((previous) => {
          const snapshots = [...previous.snapshots, parsed].slice(-240);
          return {
            connection: parsed.is_final ? "ended" : "live",
            snapshots,
            latest: parsed,
            error: null,
          };
        });
        if (parsed.is_final) {
          finalReceived = true;
          source.close();
        }
      } catch (error) {
        setState((previous) => ({
          ...previous,
          connection: "error",
          error:
            error instanceof Error
              ? `Invalid live snapshot: ${error.message}`
              : "Invalid live snapshot received.",
        }));
      }
    };

    source.addEventListener("snapshot", handleSnapshot);
    source.onopen = () => {
      if (!disposed) {
        setState((previous) => ({ ...previous, connection: "live", error: null }));
      }
    };
    source.onerror = () => {
      if (disposed || finalReceived) {
        return;
      }
      setState((previous) => {
        if (previous.latest) {
          return { ...previous, connection: "ended" };
        }
        if (source.readyState === EventSource.CLOSED) {
          return {
            ...previous,
            connection: "error",
            error:
              "The live stream closed before a snapshot was received. " +
              "The experiment may have no live_snapshots.jsonl data.",
          };
        }
        return { ...previous, connection: "reconnecting" };
      });
    };

    return () => {
      disposed = true;
      source.removeEventListener("snapshot", handleSnapshot);
      source.close();
    };
  }, [experimentId, enabled, generation]);

  const reconnect = useCallback(() => {
    setGeneration((value) => value + 1);
  }, []);

  return { ...state, reconnect };
}
