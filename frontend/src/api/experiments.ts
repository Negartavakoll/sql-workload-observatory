import { apiGet, apiUrl } from "./client";
import type {
  ExperimentListResponse,
  ExperimentMetadata,
  ExperimentStatusResponse,
  ManifestDocument,
  RequestPageResponse,
  RequestQuery,
  SummaryResponse,
  WindowsResponse,
} from "./types";

function experimentPath(experimentId: string, suffix = ""): string {
  return `/api/experiments/${encodeURIComponent(experimentId)}${suffix}`;
}

export const experimentsApi = {
  list(signal?: AbortSignal): Promise<ExperimentListResponse> {
    return apiGet<ExperimentListResponse>("/api/experiments", signal);
  },

  get(experimentId: string, signal?: AbortSignal): Promise<ExperimentMetadata> {
    return apiGet<ExperimentMetadata>(experimentPath(experimentId), signal);
  },

  getStatus(experimentId: string, signal?: AbortSignal): Promise<ExperimentStatusResponse> {
    return apiGet<ExperimentStatusResponse>(experimentPath(experimentId, "/status"), signal);
  },

  getManifest(experimentId: string, signal?: AbortSignal): Promise<ManifestDocument> {
    return apiGet<ManifestDocument>(experimentPath(experimentId, "/manifest"), signal);
  },

  getSummary(experimentId: string, signal?: AbortSignal): Promise<SummaryResponse> {
    return apiGet<SummaryResponse>(experimentPath(experimentId, "/summary"), signal);
  },

  getWindows(experimentId: string, signal?: AbortSignal): Promise<WindowsResponse> {
    return apiGet<WindowsResponse>(experimentPath(experimentId, "/windows"), signal);
  },

  getRequests(
    experimentId: string,
    query: RequestQuery = {},
    signal?: AbortSignal,
  ): Promise<RequestPageResponse> {
    const params = new URLSearchParams();
    Object.entries(query).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== "") {
        params.set(key, String(value));
      }
    });
    const queryString = params.toString();
    return apiGet<RequestPageResponse>(
      experimentPath(experimentId, `/requests${queryString ? `?${queryString}` : ""}`),
      signal,
    );
  },
};

export function liveStreamUrl(experimentId: string, afterSequence?: number): string {
  const suffix =
    afterSequence !== undefined && afterSequence >= 0
      ? `?afterSequence=${encodeURIComponent(String(afterSequence))}`
      : "";
  return apiUrl(`/api/experiments/${encodeURIComponent(experimentId)}/live${suffix}`);
}
