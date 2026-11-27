// One small fetch wrapper. Every failure becomes an ApiError with a message fit to show.

export class ApiError extends Error {
  code: string;
  status: number;
  fields: Record<string, string>;

  constructor(status: number, code: string, message: string, fields: Record<string, string> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

async function parseError(response: Response): Promise<ApiError> {
  try {
    const body: { error?: { code?: string; message?: string; fields?: Record<string, string> } } = await response.json();
    const code: string = body.error?.code ?? "http_" + response.status;
    const message: string = body.error?.message ?? "The request failed (" + response.status + ").";
    return new ApiError(response.status, code, message, body.error?.fields ?? {});
  } catch {
    return new ApiError(response.status, "http_" + response.status, "The request failed (" + response.status + ").");
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const options: RequestInit = { method, credentials: "same-origin", headers: {} };
  if (method !== "GET") {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body ?? {});
  }
  let response: Response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new ApiError(0, "offline", "The control center is not responding. Is it still running?");
  }
  if (!response.ok) {
    throw await parseError(response);
  }
  return (await response.json()) as T;
}

export function apiGet<T>(path: string): Promise<T> {
  return request<T>("GET", path);
}

export function apiPost<T>(path: string, body?: unknown): Promise<T> {
  return request<T>("POST", path, body);
}

export function apiPut<T>(path: string, body?: unknown): Promise<T> {
  return request<T>("PUT", path, body);
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}
