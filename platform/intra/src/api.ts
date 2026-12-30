import { createClient, HTTPError } from "reboop";

const client = createClient({
  baseUrl: window.location.origin,
  headers: { "Content-Type": "application/json", "X-Requested-With": "Intra" },
});

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function request<T>(path: string, method = "GET", body?: unknown, version?: string): Promise<T> {
  const signal = AbortSignal.timeout(30_000);
  try {
    return await client.read("/api/" + path, response => response.json() as Promise<T>, {
      method,
      headers: version ? { "If-Match": '"' + version + '"' } : {},
      credentials: "same-origin",
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
      retries: 0,
    });
  } catch (error) {
    if (error instanceof HTTPError) {
      const { status } = error.response;
      if (status === 401 && path !== "session") window.dispatchEvent(new Event("intra-expired"));
      const data = await error.response.json().catch(() => null);
      throw new ApiError(status, typeof data?.detail === "string" ? data.detail :
        status === 429 ? "Слишком много попыток. Повторите позже." : "Не удалось выполнить запрос.");
    }
    throw new ApiError(0, "Нет ответа от Intra. Проверьте подключение и обновите страницу.");
  }
}
