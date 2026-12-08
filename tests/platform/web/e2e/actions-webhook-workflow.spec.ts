import { selectLanguage } from "./header-controls";
import { execFileSync } from "node:child_process";
import { test, expect, login } from "./fixtures";
import { actionsPeer, binding, repositoryURL } from "./actions-peer";

// The browser sees the platform's actual generated YAML, rather than a second
// hand-written template that could hide a generator regression.
const workflow = execFileSync("../api/.venv/bin/python", ["-c", `
from types import SimpleNamespace
from throng_api.ci_workflow import render
print(render(SimpleNamespace(id="${binding.id}", ref="refs/heads/main",
    workflow_path=".github/workflows/ci.yml", job_key="test",
    timeout_seconds=3600)))
`], { encoding: "utf8" });

test("Actions prepares a self-hosted job through GitHub webhooks", async ({ page, account }) => {
  const peer = await actionsPeer(page);
  peer.bindings = [{ ...binding }];
  const matrixRun = "https://github.com/mutating/ci-sandbox/actions/runs/756";
  const legacy = { id: "legacy-exited", run_id: 750, run_attempt: 1, status: "completed", reason: "runner_exited", url: "https://github.com/mutating/ci-sandbox/actions/runs/750", created_at: "2026-10-07T12:00:00Z" };
  peer.runs = [
    legacy,
    { id: "run-awaiting", run_id: 751, run_attempt: 1, status: "completed", reason: "github_outcome_pending", url: "https://github.com/mutating/ci-sandbox/actions/runs/751" },
    { id: "run-unavailable", run_id: 752, run_attempt: 1, status: "completed", reason: "github_outcome_unavailable", url: "https://github.com/mutating/ci-sandbox/actions/runs/752" },
    { id: "run-mismatch", run_id: 753, run_attempt: 1, status: "cancelled", reason: "workflow_identity_changed", url: "https://github.com/mutating/ci-sandbox/actions/runs/753" },
    { id: "run-exited", run_id: 754, run_attempt: 1, status: "completed", reason: "runner_exited", url: "https://github.com/mutating/ci-sandbox/actions/runs/754", github_job_id: "899" },
    { id: "run-preparation-failed", run_id: 755, run_attempt: 1, status: "failed", reason: "runner_exited", url: "https://github.com/mutating/ci-sandbox/actions/runs/755" },
    ...["failure", "success"].map((conclusion, index) => ({ id: `matrix-${1 - index}`, run_id: 756, run_attempt: 1, status: "completed", reason: `github_${conclusion}`, url: `${matrixRun}/attempts/1`, github_job_id: String(900 + index), job_url: `${matrixRun}/job/${900 + index}`, created_at: `2026-10-08T12:00:00.12345${index}+00:00` })),
  ].map(run => {
    const createdAt = "created_at" in run && run.created_at ? run.created_at : "2026-10-08T12:00:00.000000+00:00";
    const sortKey = `${createdAt}/${String(run.run_id).padStart(19, "0")}/${String(run.run_attempt).padStart(10, "0")}/${run.id}`;
    return { ...run, created_at: createdAt, sort_key: sortKey };
  });
  peer.custom = async (route, url) => {
    if (!url.pathname.endsWith("/workflow")) return false;
    await route.fulfill({ json: { yaml: workflow } }); return true;
  };
  await login(page, account); await page.goto(repositoryURL);
  const detail = page.locator(".repository-yaml");
  await expect(detail.getByText(/Скопируйте runs-on, timeout-minutes и if/)).toBeVisible();
  await expect(detail.getByText(/Объедините if с текущим условием/)).toBeVisible();
  await expect(detail).toContainText(/Восстановите исходные needs, name, strategy/);
  await expect(detail).toContainText(/push или workflow_dispatch на выбранной ветке/);
  await detail.locator("details > summary").click();
  await expect(detail).toContainText(/Для pull_request и merge_group сохраните существующие проверки/);
  await expect(detail).toContainText(/разделите её по github\.event_name и обновите needs и ссылки на outputs/);
  await expect(detail).toContainText(/При переименовании файла workflow выберите новый путь и скопируйте новый runs-on/);
  await expect(detail).toContainText(/всю матрицу в очередь сразу, даже при strategy.max-parallel/);
  await expect(detail).toContainText(/оставить задачу в очереди до 24 часов/);
  const yaml = page.getByRole("textbox", { name: "Workflow YAML", exact: true });
  await expect(yaml).toHaveValue(/runs-on:.*github.run_id, github.run_attempt/);
  await expect(yaml).not.toHaveValue(/ubuntu-24.04-arm|powercell_route|queue_guard|id-token/);
  const history = page.locator(".repository-runs");
  await expect(history.locator(".actions-ci-runs > p").first().getByRole("link", { name: "#756 / 1 · Задание #901" })).toBeVisible();
  await expect(history.locator(".actions-ci-runs > p").last().getByRole("link", { name: "#750 / 1" })).toBeVisible();
  expect(peer.calls.some(call => call.path.endsWith("/runs") && call.query.get("order") === "received_at")).toBe(true);
  await expect(history.getByText("Ожидается результат GitHub", { exact: true })).toHaveCount(2);
  await expect(history.getByText("Завершён", { exact: true })).toHaveCount(1);
  await expect(history.getByText("Ошибка", { exact: true })).toHaveCount(2);
  await expect(history.getByRole("link", { name: "#756 / 1 · Задание #900" })).toHaveAttribute("href", `${matrixRun}/job/900`);
  await expect(history.getByRole("link", { name: "#756 / 1 · Задание #901" })).toHaveAttribute("href", `${matrixRun}/job/901`);
  await expect(page.getByRole("link", { name: /Последнее задание Mutating Compute · Успешно/ })).toHaveAttribute("href", `${matrixRun}/job/901`);
  await expect(history.getByText("Результат GitHub недоступен", { exact: true })).toBeVisible();
  await expect(history.getByText("Задание GitHub не соответствует настройкам привязки", { exact: true })).toBeVisible();
  await selectLanguage(page);
  await expect(detail.getByText(/Copy runs-on, timeout-minutes, and if/)).toBeVisible();
  await expect(detail.getByText(/Combine if with the existing condition/)).toBeVisible();
  await expect(detail).toContainText(/Restore the original needs, name, strategy/);
  await expect(detail).toContainText(/push or workflow_dispatch on the selected branch/);
  await expect(detail).toContainText(/Keep existing checks for pull_request and merge_group/);
  await expect(detail).toContainText(/split it by github\.event_name and update the needs and output references/);
  await expect(detail).toContainText(/If you rename the workflow file, select the new path and copy its runs-on/);
  await expect(detail).toContainText(/GitHub can keep the job queued for up to 24 hours/);
  await expect(history.getByText("Awaiting GitHub result", { exact: true })).toHaveCount(2);
  await expect(history.getByText("Completed", { exact: true })).toHaveCount(1);
  await expect(history.getByText("Failed", { exact: true })).toHaveCount(2);
  await expect(history.getByText("GitHub result unavailable", { exact: true })).toBeVisible();
  await expect(history.getByText("The GitHub job does not match the binding settings", { exact: true })).toBeVisible();
  await page.goto("/actions");
  await expect(page.getByRole("link", { name: /Latest Mutating Compute job · Succeeded/ })).toHaveAttribute("href", `${matrixRun}/job/901`);
  peer.runs = [legacy];
  await page.reload();
  await expect(page.getByRole("link", { name: /^Completed · / })).toHaveAttribute("href", legacy.url);
});
