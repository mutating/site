import { randomUUID } from "node:crypto";
import type { APIRequestContext, Locator, Page } from "@playwright/test";
import { API, expect, headers, type Account } from "./fixtures";

export const GiB = 1024 ** 3;
export const historyNow = new Date("2026-01-08T00:00:00Z");

async function useHistoricalCapacity(page: Page, pool: string, end = historyNow) {
  const path = `${API}/${pool}/resources/availability-history`;
  const from = new Date(end.getTime() - 7 * 86_400_000);
  const query = new URLSearchParams({ from: from.toISOString(), to: end.toISOString() });
  await page.route((url) => url.origin + url.pathname === path, (route) =>
    route.continue({ url: `${path}?${query}` }));
}

export const useHistoricalPersonalCapacity = (page: Page, userId: string, end = historyNow) =>
  useHistoricalCapacity(page, `users/${userId}`, end);
export const useHistoricalOrganizationCapacity = (page: Page, companyId: string, end = historyNow) =>
  useHistoricalCapacity(page, `companies/${companyId}`, end);

const chartColors = {
  light: {
    cpu_millis: "rgb(200, 35, 112)",
    cpu_occupied_millis: "rgb(134, 35, 78)",
    memory_bytes: "rgb(117, 70, 181)",
    memory_occupied_bytes: "rgb(80, 39, 133)",
  },
  dark: {
    cpu_millis: "rgb(255, 112, 176)",
    cpu_occupied_millis: "rgb(255, 209, 230)",
    memory_bytes: "rgb(196, 164, 251)",
    memory_occupied_bytes: "rgb(211, 198, 255)",
  },
} as const;

export async function expectCapacityChartColors(chart: Locator, scheme: keyof typeof chartColors = "light") {
  const expected = chartColors[scheme];
  for (const [field, color] of Object.entries(expected)) {
    await expect(chart.locator(`path[data-series="${field}"]`)).toHaveCSS("stroke", color);
  }
  for (const [resource, capacity, reserved] of [
    ["cpu", "cpu_millis", "cpu_occupied_millis"],
    ["memory", "memory_bytes", "memory_occupied_bytes"],
  ] as const) {
    const group = chart.locator(`.chart-legend-group.chart-series--${resource}`);
    await expect(group.locator(":scope > span")).toHaveCSS("color", expected[capacity]);
    await expect(group.locator(".chart-swatch:not(.chart-swatch--reserved)").first())
      .toHaveCSS("background-color", expected[capacity]);
    expect(await group.locator(".chart-swatch--reserved").evaluate((element) =>
      getComputedStyle(element).backgroundImage)).toContain(expected[reserved]);
  }
}

// Exercise real scheduling/reservations, without an executing agent or fabricated responses.
export async function reserve(
  request: APIRequestContext,
  account: Account,
  cpu: number,
  memory: number,
  companyId?: string,
) {
  const owner: Record<string, string> = companyId
    ? { company_id: companyId }
    : {};
  const artifact = await request.post(`${API}/artifacts`, {
    headers: {
      ...headers(account),
      "Content-Type": "application/octet-stream",
    },
    params: { filename: "state.tar", ...owner },
    data: Buffer.from("initial state"),
  });
  expect(artifact.status()).toBe(201);
  const response = await request.post(`${API}/isolates`, {
    headers: { ...headers(account), "Idempotency-Key": randomUUID() },
    data: {
      ...owner,
      state_artifact_id: (await artifact.json()).id,
      image: "python:3.12",
      os: "linux",
      architecture: "amd64",
      runtime: "oci",
      cpu_millis: cpu,
      memory_bytes: memory,
      disk_bytes: 4096,
    },
  });
  expect(response.status()).toBe(202);
  const isolate = await response.json();
  await expect
    .poll(
      async () =>
        (
          await (
            await request.get(`${API}/isolates/${isolate.id}`, {
              headers: headers(account),
            })
          ).json()
        ).reserved,
    )
    .toBe(true);
}

export async function seedHistory(
  request: APIRequestContext,
  computerId: string,
  pattern: "full" | "sparse" = "full",
) {
  const response = await request.post(
    "http://127.0.0.1:18100/__test__/history",
    {
      data: { computer_id: computerId, pattern },
    },
  );
  expect(response.status()).toBe(200);
}
