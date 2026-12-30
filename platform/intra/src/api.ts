import { createClient, HTTPError } from "reboop";

const client = createClient({
  baseUrl: window.location.origin,
  headers: { "Content-Type": "application/json", "X-Requested-With": "Intra" },
});

// Only requests issued during the current login may expire it.
let sessionVersion = 0;
let currentLogin: string | null | undefined;
const changes = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel("intra-session");
changes?.addEventListener("message", event => {
  // A tab already on the login form may have a sign-in queued behind this logout.
  if (event.data === "logout" && currentLogin === null) return;
  window.location.reload();
});

export function trackLogin(login: string | null, notify: boolean) {
  currentLogin = login;
  sessionVersion++;
  if (notify) changes?.postMessage(login ? "login" : "logout");
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function request<T>(path: string, method = "GET", body?: unknown, version?: string, creationKey?: string): Promise<T> {
  const signal = AbortSignal.timeout(30_000);
  const startedIn = sessionVersion;
  const headers: Record<string, string> = {};
  if (version) headers["If-Match"] = '"' + version + '"';
  if (creationKey) headers["Idempotency-Key"] = creationKey;
  if (currentLogin) headers["X-Intra-Login"] = currentLogin;
  try {
    const send = () => client.read("/api/" + path, response => response.json() as Promise<T>, {
      method,
      headers,
      credentials: "same-origin",
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
      retries: 0,
    });
    // Serialize responses that replace the shared cookie, including across
    // tabs. A late logout must not clear a newly issued cookie.
    const changesCookie = path === "login" || (path === "session" && method === "DELETE");
    return await (changesCookie && navigator.locks
      ? navigator.locks.request("intra-session", { signal }, send)
      : send());
  } catch (error) {
    if (error instanceof HTTPError) {
      const { status } = error.response;
      if (status === 401 && path !== "session" && path !== "login" && startedIn === sessionVersion) {
        window.dispatchEvent(new Event("intra-expired"));
      }
      const data = await error.response.json().catch(() => null);
      throw new ApiError(status, typeof data?.detail === "string" ? data.detail :
        status === 429 ? "Слишком много попыток. Повторите позже." : "Не удалось выполнить запрос.");
    }
    throw new ApiError(0, creationKey
      ? "Нет ответа от Intra. Проверьте подключение и повторите отправку из этой же формы."
      : "Нет ответа от Intra. Проверьте подключение и обновите страницу.");
  }
}
