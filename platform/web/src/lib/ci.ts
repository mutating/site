import type { MessageKey } from "./i18n";
import type { CIRun, RepositoryState } from "./github";
export const connectionLabel: Record<RepositoryState, MessageKey> = { unconfigured: "repositoryUnconfigured", pending: "repositoryPending", connected: "repositoryConnected", disabled: "repositoryDisabled" };
export function runLabel(run: Pick<CIRun, "status" | "reason" | "github_job_id">): MessageKey {
  if (run.github_job_id && run.status === "completed" && run.reason === "runner_exited") return "ciOutcomePending";
  const reasons: Record<string, MessageKey> = {
    github_success: "ciSucceeded", github_failure: "ciFailed", github_cancelled: "ciCancelled",
    github_timed_out: "ciTimedOut", github_skipped: "ciSkipped", github_neutral: "ciNeutral",
    github_action_required: "ciActionRequired", github_stale: "ciStale", github_startup_failure: "ciFailed",
    github_outcome_pending: "ciOutcomePending",
    github_outcome_unavailable: "ciOutcomeUnavailable",
  };
  const statuses: Record<string, MessageKey> = { preparing: "ciPreparing", ready: "ciSelected", selected: "ciSelected", running: "ciRunning", completed: "ciCompleted", cancelled: "ciCancelled", timed_out: "ciTimedOut", failed: "ciFailed" };
  return reasons[run.reason ?? ""] ?? statuses[run.status] ?? "ciDetailsInGitHub";
}
export function runReason(reason: string | null): MessageKey | null {
  const labels: Record<string, MessageKey> = {
    no_capacity: "ciNoCapacity", concurrency_limit: "ciConcurrencyLimit",
    preparation_timeout: "ciPreparationTimeout", bootstrap_cancelled: "ciPreparationCancelled",
    route_disabled: "ciRouteDisabled", authorization_revoked: "ciAuthorizationChanged",
    workflow_identity_changed: "ciWorkflowIdentityChanged", github_unavailable: "ciGitHubUnavailable",
    runner_unavailable: "ciRunnerUnavailable", runner_timeout: "ciTimedOut",
    isolate_unavailable: "ciIsolateUnavailable", isolate_quota: "ciIsolateQuota",
    state_unavailable: "ciStateUnavailable",
  };
  return labels[reason ?? ""] ?? null;
}
export function catalogReturn(value: string | null) { return value === "/actions" || value?.startsWith("/actions?") ? value : "/actions"; }
