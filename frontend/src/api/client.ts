import createClient from "openapi-fetch";
import type { Middleware } from "openapi-fetch";
import type { paths } from "./schema";

const TOKEN_STORAGE_KEY = "canary_api_token";

export function getApiToken(): string {
  const cached = window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
  if (cached) return cached;

  const fromUrl = new URLSearchParams(window.location.search).get("token") ?? "";
  if (fromUrl) {
    window.sessionStorage.setItem(TOKEN_STORAGE_KEY, fromUrl);
  }
  return fromUrl;
}

export const apiClient = createClient<paths>({
  baseUrl: window.location.origin,
  fetch: (request) => globalThis.fetch(request),
});

const authMiddleware: Middleware = {
  onRequest({ request }) {
    const token = getApiToken();
    if (token) {
      request.headers.set("Authorization", `Bearer ${token}`);
    }
    return request;
  },
};

apiClient.use(authMiddleware);

function errorMessage(detail: unknown): string {
 if (typeof detail === "string") return detail;
 if (Array.isArray(detail)) return detail.map(item=>errorMessage(item)).join("；");
 if (detail && typeof detail === "object") { const item = detail as Record<string,unknown>; return String(item.message ?? item.msg ?? item.reason ?? JSON.stringify(detail)); }
 return String(detail);
}

export async function assertOk<T>(result: {
  data?: T;
  error?: unknown;
  response: Response;
}): Promise<T> {
  if (result.error || !result.response.ok || result.data === undefined) {
    const message =
      typeof result.error === "object" && result.error && "detail" in result.error
        ? errorMessage((result.error as { detail: unknown }).detail)
        : `请求失败 (${result.response.status})`;
    throw new Error(message);
  }
  return result.data;
}

export function wsUrl(path: string): string {
  const token = getApiToken();
  const base = `${window.location.protocol === "https:" ? "wss" : "ws"}://${window.location.host}${path}`;
  return token ? `${base}?token=${encodeURIComponent(token)}` : base;
}
