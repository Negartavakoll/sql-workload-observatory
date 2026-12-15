import type { ApiErrorBody } from "./types";

const configuredBaseUrl = import.meta.env.VITE_API_BASE_URL?.trim() ?? "";

export const API_BASE_URL = configuredBaseUrl.replace(/\/+$/, "");

export function apiUrl(path: string): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${API_BASE_URL}${normalizedPath}`;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly path: string;
  readonly details: string[];

  constructor(
    message: string,
    status: number,
    code: string,
    path: string,
    details: string[] = [],
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.path = path;
    this.details = details;
  }
}

async function readErrorBody(response: Response): Promise<ApiErrorBody | null> {
  try {
    return (await response.json()) as ApiErrorBody;
  } catch {
    return null;
  }
}

async function throwResponseError(response: Response, path: string): Promise<never> {
  const body = await readErrorBody(response);
  const message =
    body?.message?.trim() ||
    `The API returned HTTP ${response.status} ${response.statusText}`.trim();
  throw new ApiError(
    message,
    response.status,
    body?.code?.trim() || "HTTP_ERROR",
    body?.path || path,
    body?.details ?? [],
  );
}

export async function apiGet<T>(path: string, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(apiUrl(path), {
      method: "GET",
      headers: { Accept: "application/json" },
      signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    throw new ApiError(
      `Unable to reach the API at ${API_BASE_URL || window.location.origin}. ` +
        "Start the Spring Boot backend on port 8080 and try again.",
      0,
      "NETWORK_ERROR",
      path,
    );
  }

  if (!response.ok) {
    await throwResponseError(response, path);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}
