import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { allPages, api, ApiError, json, request, withDeadline } from "../lib/api";
import { useData, useRefreshWhileVisible } from "../lib/useData";
import { useReloadOnComputerPoolChange } from "../lib/compute";
import { COMPUTE_RUNTIME } from "../lib/runtime";
import { useI18n } from "../lib/i18n";
import { useSession } from "../lib/session";
import { catalogReturn, connectionLabel, runLabel, runReason } from "../lib/ci";
import { GITHUB_DISCOVERY_TIMEOUT_MS, type CIProfile, type CIRoute, type CIRun, type RepositoryConfiguration } from "../lib/github";
import { ComputerSelection, WorkflowProfiles } from "../components/WorkflowProfiles";
import { Select } from "../components/Select";
import type { Company, Computer } from "../lib/types";
import { ErrorBox, Heading, Loading } from "../components/UI";

const GiB = 1024 ** 3;

function canManagePool(company: Company) {
  return company.my_permissions.includes("resources.manage") && company.my_permissions.includes("execution.run");
}

async function readPoolPages<T extends { id: string }>(path: string, signal: AbortSignal) {
  // Overlap pages by one ID so a membership or computer moving across
  // the boundary cannot silently disappear from the editor.
  const limit = 200;
  const separator = path.includes("?") ? "&" : "?";
  let previous: T[] | undefined;
  // A split page can interrupt the first read. Allow two complete reads
  // after it, even if heartbeats keep advancing the global revision.
  for (let attempt = 0; attempt < 3; attempt++) {
    const rows: T[] = [];
    let revision = -1;
    let changed = false;
    let total: number | null = null;
    for (let offset = 0; ; offset += limit - 1) {
      const page = await withDeadline(signal, pageSignal =>
        request<T[]>(`${path}${separator}limit=${limit}&offset=${offset}`, { signal: pageSignal }));
      total ??= page.total;
      if (page.total !== total || (offset && page.data[0]?.id !== rows[offset].id)) break;
      const checked = page.poolCheckRevision ?? -1;
      if (offset && revision !== checked) changed = true;
      revision = checked;
      rows.push(...page.data.slice(offset ? 1 : 0));
      if (page.data.length < limit || rows.length === total) {
        if (total !== null && rows.length !== total) break;
        // A swap within a page keeps both boundaries intact. The revision
        // includes unrelated writes, so two matching reads also suffice.
        if (!changed || (previous?.length === rows.length && previous.every((row, i) => row.id === rows[i].id))) {
          return { rows, revision };
        }
        previous = rows;
        break;
      }
    }
  }
  throw new Error("Pool data changed during pagination");
}

export function ActionRepository() {
  const { user } = useSession();
  const { repositoryId } = useParams();
  const [params] = useSearchParams();
  return <RepositoryEditor key={`${user!.id}/${repositoryId}/${params.get("installation")}`} />;
}

function RepositoryEditor() {
  const { repositoryId } = useParams();
  const [params, setParams] = useSearchParams();
  const { user } = useSession();
  const { t, locale } = useI18n();
  const [busy, setBusy] = useState(false);
  const toggling = useRef(false);
  const [error, setError] = useState<{ selection: string; failure: unknown } | null>(null);
  const [saveResult, setSaved] = useState<false | { selection: string; focusTarget: Element | null }>(false);
  const mounted = useRef(false);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const [refreshCount, setRefresh] = useState(0);
  const refreshMetadata = () => { setError(null); metadata.reload(); };
  const reload = () => { setSaved(false); refreshMetadata(); setRefresh(value => value + 1); };
  const installation = params.get("installation") ?? "";
  const branch = params.get("branch");
  const requestedBinding = params.get("binding")?.toLowerCase();
  const key = `${user!.id}/${repositoryId}/${installation}`;
  const metadata = useData(async signal => {
    const value = await api<RepositoryConfiguration>(`github/repositories/${repositoryId}/configuration?${new URLSearchParams({ installation_id: installation, ...(branch ? { branch } : {}), ...(params.get("binding") ? { binding_id: params.get("binding")! } : {}) })}`, { signal }, GITHUB_DISCOVERY_TIMEOUT_MS);
    return { key, binding: requestedBinding, branch: branch ?? value.bindings.find(row => row.id === value.binding_id)?.ref.replace(/^refs\/heads\//, "") ?? value.repository.default_branch, value };
  }, key, true);
  const data = metadata.data?.key === key && metadata.data.binding === requestedBinding && (!requestedBinding || metadata.data.value.bindings.some(row => row.id === requestedBinding)) ? metadata.data.value : null;
  const selection = JSON.stringify([branch, params.get("binding")]);
  const saved = saveResult && saveResult.selection === selection ? saveResult : false;
  const currentSelection = useRef(selection);
  currentSelection.current = selection;
  const lastSelection = useRef(selection);
  useEffect(() => { if (lastSelection.current !== selection) { lastSelection.current = selection; metadata.reload(); } }, [selection]);
  const companies = useData(async signal => (await readPoolPages<Company>("companies", signal)).rows, user!.id, true, { refreshKey: refreshCount });
  const binding = requestedBinding ? data?.bindings.find(row => row.id === requestedBinding) : data?.bindings.find(row => row.id === data.binding_id) ?? data?.bindings.find(row => row.installation_id === data.repository.installation_id);
  const currentInstallation = !binding || binding.installation_id === data?.repository.installation_id;
  const currentBranch = branch ?? binding?.ref.replace(/^refs\/heads\//, "") ?? data?.repository.default_branch;
  const hasSetup = !!binding?.enabled && currentInstallation && (!branch || `refs/heads/${branch}` === binding.ref) && metadata.data?.branch === currentBranch;
  const historyParams = new URLSearchParams(params);
  if (binding) historyParams.set("binding", binding.id);
  const canEditBinding = !binding?.company_id || !!companies.data?.some(row => row.id === binding.company_id && canManagePool(row));
  const poolsReady = !companies.loading && !companies.error;
  const checkingPoolAccess = !!binding?.company_id && !poolsReady;
  const canToggle = binding && !busy && (binding.enabled || !(checkingPoolAccess || binding.active_runs));
  const canManage = !!data?.repository.can_administer && canEditBinding;
  const setBranch = (value: string) => { setSaved(false); const next = new URLSearchParams(params); next.set("branch", value); setParams(next, { replace: true }); };
  const onSaved = (value: CIRoute, focusTarget: Element | null) => {
    if (!mounted.current) return;
    if (currentSelection.current !== selection) { metadata.reload(); return; }
    setError(null);
    metadata.update(previous => {
      if (!previous) return previous;
      const existing = previous.value.bindings.find(row => row.id === value.id);
      return { ...previous, binding: value.id, value: { ...previous.value, binding_id: value.id, state: !value.enabled ? "disabled" : existing?.revision === value.revision ? previous.value.state : "pending", bindings: [{ ...existing, ...value }, ...previous.value.bindings.filter(row => row.id !== value.id)] } };
    });
    const next = new URLSearchParams(params); next.set("binding", value.id); next.set("branch", value.ref.replace(/^refs\/heads\//, "")); setParams(next, { replace: true });
    setSaved({ selection: JSON.stringify([value.ref.replace(/^refs\/heads\//, ""), value.id]), focusTarget }); metadata.reload();
  };
  async function toggle() {
    if (!canToggle || toggling.current) return;
    const focusTarget = document.activeElement;
    toggling.current = true; setBusy(true); setError(null); setSaved(false);
    try { onSaved(await api<CIRoute>(`github/routes/${binding.id}`, json("PATCH", { revision: binding.revision, enabled: !binding.enabled })), focusTarget); }
    catch (failure) { setError({ selection, failure }); }
    finally { toggling.current = false; setBusy(false); }
  }
  return <div className="repository-settings-page">
    <Link className="text-link" to={catalogReturn(params.get("return"))}>← {t("repositoryBack")}</Link>
    <Heading index={`03 / ${t("actionsTag")}`} title={data?.repository.full_name ?? t("repositorySettings")}>{t("repositoryCatalogLead")}</Heading>
    <ErrorBox error={metadata.error} retry={refreshMetadata} />
    {!data ? metadata.loading && <Loading /> : <>
      <div className="repository-settings-toolbar"><span className={`repository-state state-${data.state}`}>{t(connectionLabel[data.state])}</span><div className="form-actions">{hasSetup && <a className="button secondary compact" href="#workflow-setup">{t("bindingJumpToSetup")}</a>}<button className="button secondary compact" disabled={metadata.loading} onClick={reload}>{t("refresh")}</button>{data.bindings.length > 0 && <Link className="button secondary compact" to={`history?${historyParams}`}>{t("bindingHistory")}</Link>}{binding && (binding.enabled ? canEditBinding : canManage && currentInstallation) && <button className="button secondary compact" aria-disabled={!canToggle} onClick={toggle}>{t(binding.enabled ? "bindingDisable" : "bindingEnable")}</button>}</div></div>
      {data.last_run && <p className="field-help"><a className="repository-run-result" data-status={data.last_run.status} data-result={data.last_run.reason ?? data.last_run.status} href={data.last_run.job_url ?? data.last_run.url} target="_blank" rel="noreferrer">{data.last_run.github_job_id ? `${t("repositoryLastJob")} · ` : `${t("repositoryLastRun")}: `}{t(runLabel(data.last_run))} · {new Intl.DateTimeFormat(locale, { dateStyle: "medium" }).format(new Date(data.last_run.created_at))}</a></p>}
      <ErrorBox error={error?.selection === selection ? error.failure : null} retry={refreshMetadata} conflict="bindingConflict" />
      {saved && <p role="status" className="binding-save-feedback">{t("bindingSaved")}</p>}
      <section className="panel repository-binding-panel"><h2>{t("repositorySettings")}</h2>
        {!data.repository.can_administer && <p role="status" className="muted">{t("ciAdminRequired")}</p>}
        {data.repository.can_administer && binding?.company_id && !companies.loading && !canManage && <p role="status" className="muted">{t("bindingPoolReadOnly")}</p>}
        {!currentInstallation && <p role="status" className="muted">{t("bindingOldInstallation")}</p>}
        {binding?.active_runs && <p role="status" className="muted">{t("bindingActiveHelp")}</p>}
        <ErrorBox error={companies.error} retry={companies.reload} />
        {companies.loading && !companies.data && <Loading />}
        {companies.data && <BindingForm permissions={companies} key={binding ? `${binding.id}/${binding.revision}` : `new/${repositoryId}`} metadata={data} binding={binding} branch={branch ?? binding?.ref.replace(/^refs\/heads\//, "") ?? data.repository.default_branch} onBranch={setBranch} onSaved={onSaved} busy={busy} setBusy={setBusy} refreshCount={refreshCount} readOnly={!canManage || !currentInstallation || !!binding?.active_runs || metadata.loading || !!metadata.error} />}
      </section>
      {binding && <RunHistory binding={binding} refreshCount={refreshCount} />}
      {binding?.enabled && currentInstallation && (branch && `refs/heads/${branch}` !== binding.ref ? <p role="status" className="field-help">{t("bindingSaveToSetup")}</p> : hasSetup && <WorkflowSetup key={`${binding.id}/${binding.revision}/${binding.ref}/${refreshCount}`} binding={binding} workflows={data.workflows} focusFrom={saved ? saved.focusTarget : undefined} />)}
      <p className="field-help repository-compatibility">{t("ciCompatibility")}</p>
    </>}
  </div>;
}

function BindingForm({ metadata, binding, permissions, branch, onBranch, onSaved, busy, setBusy, readOnly, refreshCount }: { metadata: RepositoryConfiguration; binding?: CIRoute; permissions: ReturnType<typeof useData<Company[]>>; branch: string; onBranch: (value: string) => void; onSaved: (value: CIRoute, focusTarget: Element | null) => void; busy: boolean; setBusy: (value: boolean) => void; readOnly: boolean; refreshCount: number }) {
  const { t } = useI18n();
  const { user } = useSession();
  const { loading: checkingPermissions, reload: reloadPermissions } = permissions;
  const companies = permissions.data ?? [];
  const [company, setCompany] = useState(binding?.company_id ?? "");
  const [computers, setComputers] = useState(binding?.computer_ids ?? []);
  const [profiles, setProfiles] = useState(binding?.workflow_profiles ?? {});
  const [defaults, setDefaults] = useState<CIProfile>({ cpu_millis: binding?.cpu_millis ?? 2000, memory_bytes: binding?.memory_bytes ?? 4 * GiB, disk_bytes: binding?.disk_bytes ?? 10 * GiB, preparation_seconds: binding?.preparation_seconds ?? 300, timeout_seconds: binding?.timeout_seconds ?? 3600, computer_ids: computers });
  const [paths, setPaths] = useState(binding?.workflow_paths ?? (binding ? [binding.workflow_path] : []));
  const [allWorkflows, setAllWorkflows] = useState(!binding || binding.workflow_paths?.length === 0);
  const [error, setError] = useState<unknown>(null);
  const inFlight = useRef(false);
  const [forgottenIds, setForgottenIds] = useState(() => new Set<string>());
  const selectedPool = companies.find(row => row.id === company);
  const canReadComputers = !company || !!selectedPool?.my_permissions.includes("resources.read");
  const pools = companies.filter(row => canManagePool(row) && row.my_permissions.includes("execution.read"));
  const canUsePool = !company || pools.some(row => row.id === company);
  const poolQuery = company ? `company_id=${company}` : `user_id=${user!.id}`;
  const targets = selectedComputers(computers, profiles);
  const lastInventory = useRef<{ pool: string; ids: Set<string>; revision: number; refreshCount: number } | null>(null);
  const checkBinding = !canReadComputers && targets.length > 0 && canUsePool && company === binding?.company_id;
  const inventory = useData(async signal => {
    if (canReadComputers) {
      const { rows, revision } = await readPoolPages<Computer>(`computers?${poolQuery}`, signal);
      if (!signal.aborted) lastInventory.current = {
        pool: poolQuery, revision, refreshCount, ids: new Set(rows.filter(row => row.runtime === COMPUTE_RUNTIME).map(row => row.id)),
      };
      return { computers: rows };
    }
    // Only saved targets can be checked without inventory access. An explicit
    // refresh expires old observations about the draft so the server can
    // validate a returning computer on save. Confirmed retirements stay final.
    const known = lastInventory.current?.pool === poolQuery ? lastInventory.current : null;
    if (known && known.refreshCount !== refreshCount) {
      known.ids = new Set(targets);
      known.refreshCount = refreshCount;
    }
    const saved = checkBinding && binding ? await withDeadline(signal, routeSignal =>
      api<CIRoute & { unavailable_computer_ids?: string[] }>(`github/routes/${binding.id}`, { signal: routeSignal })) : null;
    const checked = saved ? selectedComputers(saved.computer_ids, saved.workflow_profiles ?? {}) : [];
    const unavailable = known ? targets.filter(id => !checked.includes(id) && !known.ids.has(id)) : [];
    return { computers: [], unavailable: unavailable.concat(saved?.unavailable_computer_ids ?? []) };
  }, `${user!.id}/${company}/${canReadComputers}/${checkBinding}/${refreshCount}`, true, { retainError: true });
  useEffect(() => {
    if (company && inventory.error instanceof ApiError && [403, 404].includes(inventory.error.status)) reloadPermissions();
  }, [company, inventory.error, reloadPermissions]);
  useRefreshWhileVisible(inventory.reload, canReadComputers || checkBinding, undefined, inventory.loading);
  useRefreshWhileVisible(reloadPermissions, !canReadComputers, undefined, checkingPermissions);
  useReloadOnComputerPoolChange(user!.id, ({ forgotten, computerId, assignment }) => {
    if (forgotten) setForgottenIds(previous => new Set(previous).add(computerId));
    const known = lastInventory.current;
    if (company && assignment && known?.pool === poolQuery && assignment.revision > known.revision) {
      if (assignment.companyId === company && assignment.assigned !== false) known.ids.add(computerId);
      else known.ids.delete(computerId);
    }
    inventory.reload();
  }, company || null);
  const inventoryReadable = canReadComputers && !inventory.error;
  const options = inventoryReadable ? inventory.data?.computers.filter(row => row.runtime === COMPUTE_RUNTIME && !forgottenIds.has(row.id)) ?? [] : [];
  const inventoryUnavailable = !inventoryReadable || !inventory.data;
  // A confirmed retirement is known even without inventory permission.
  const unavailable = (id: string) => forgottenIds.has(id) || !!inventory.data?.unavailable?.includes(id) || (!inventoryUnavailable && !options.some(row => row.id === id));
  const poolVerified = (!checkingPermissions && !permissions.error) || (!binding?.company_id && !company);
  const verified = poolVerified && !!inventory.data && !inventory.loading && !inventory.error;
  const selection = { computers: options, unavailable, inventoryUnavailable, verified };
  const invalidSelection = targets.some(unavailable);
  const canSave = !busy && !readOnly && canUsePool && verified && !invalidSelection && (allWorkflows || paths.length > 0);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (inFlight.current || !canSave) return;
    const focusTarget = document.activeElement;
    const form = new FormData(event.currentTarget);
    const legacy = binding?.workflow_paths == null && !allWorkflows && paths.length === 1 && paths[0] === binding?.workflow_path;
    const configuration = {
      installation_id: metadata.repository.installation_id, repository_id: metadata.repository.id,
      workflow_paths: legacy ? null : allWorkflows ? [] : paths,
      ...(legacy ? { workflow_path: binding!.workflow_path, job_key: binding!.job_key } : {}),
      ref: `refs/heads/${branch}`, company_id: company || null, computer_ids: computers, workflow_profiles: profiles,
      cpu_millis: Math.round(Number(form.get("cpu")) * 1000), memory_bytes: Math.round(Number(form.get("memory")) * GiB), disk_bytes: Math.round(Number(form.get("disk")) * GiB), max_parallel: Number(form.get("parallel")), preparation_seconds: Number(form.get("wait")), timeout_seconds: Math.round(Number(form.get("duration")) * 60),
    };
    inFlight.current = true; setBusy(true); setError(null);
    try { onSaved(await api<CIRoute>(binding ? `github/routes/${binding.id}` : "github/routes", json(binding ? "PATCH" : "POST", binding ? { revision: binding.revision, configuration } : configuration)), focusTarget); }
    catch (failure) { setError(failure); }
    finally { inFlight.current = false; setBusy(false); }
  }
  return <form onSubmit={submit} onInvalidCapture={event => {
    const firstInvalid = event.currentTarget.querySelector<HTMLInputElement>("input:invalid, select:invalid");
    if (!firstInvalid || event.target !== firstInvalid) return;
    const details = firstInvalid.closest("details");
    if (details) details.open = true;
    requestAnimationFrame(() => {
      firstInvalid.focus({ preventScroll: true });
      firstInvalid.scrollIntoView({ block: "center" });
    });
  }} onChange={event => { const form = new FormData(event.currentTarget); setDefaults(previous => ({ ...previous, cpu_millis: Math.round(Number(form.get("cpu")) * 1000), memory_bytes: Math.round(Number(form.get("memory")) * GiB), disk_bytes: Math.round(Number(form.get("disk")) * GiB), preparation_seconds: Number(form.get("wait")), timeout_seconds: Math.round(Number(form.get("duration")) * 60) })); }} aria-busy={busy || inventory.loading || checkingPermissions} className="repository-binding-form">
    <fieldset disabled={busy || readOnly}>
      <fieldset className="binding-workflow-selection"><legend>{t("bindingWorkflows")}</legend><label className="binding-check"><input type="checkbox" checked={allWorkflows} onChange={event => setAllWorkflows(event.target.checked)} />{t("bindingAllWorkflows")}</label><p className="field-help">{t("bindingWorkflowsHelp")}</p>
        {!allWorkflows && <div className="binding-workflow-options">{Array.from(new Set([...metadata.workflows.map(row => row.path), ...paths])).map(path => <label className="binding-check" key={path}><input type="checkbox" checked={paths.includes(path)} onChange={event => setPaths(previous => event.target.checked ? [...previous, path] : previous.filter(value => value !== path))} />{path}</label>)}</div>}
      </fieldset>
      <div className="binding-form-grid">
        <label className="field">{t("bindingBranches")}<Select aria-label={t("bindingBranches")} value={branch} onChange={event => onBranch(event.target.value)}>{Array.from(new Set([branch, ...metadata.branches])).map(name => <option key={name}>{name}</option>)}</Select></label>
        <label className="field">{t("ciPool")}<Select aria-label={t("ciPool")} value={company} onChange={event => { setCompany(event.target.value); setComputers([]); setProfiles(previous => Object.fromEntries(Object.entries(previous).map(([path, profile]) => [path, profile.computer_ids === undefined ? profile : { ...profile, computer_ids: [] }]))); }}><option value="">{t("personalType")}</option>{Array.from(new Set([...pools.map(row => row.id), ...(company ? [company] : [])])).map(id => <option key={id} value={id} disabled={!pools.some(row => row.id === id)}>{companies.find(row => row.id === id)?.name ?? id}</option>)}</Select></label>
      </div><p className="field-help">{t("bindingPoolHelp")}</p>
      <label className="field">{t("bindingParallel")}<input name="parallel" type="number" min="1" max="100" defaultValue={binding?.max_parallel ?? 1} required /></label><p className="field-help">{t("bindingParallelHelp")}</p>
      <h3>{t("bindingDefaultProfile")}</h3><p className="field-help">{t("bindingDefaultProfileHelp")}</p><div className="binding-form-grid binding-resource-grid">
        <label className="field">CPU<input name="cpu" type="number" min="0.001" max="1000" step="0.001" defaultValue={(binding?.cpu_millis ?? 2000) / 1000} required /></label>
        <label className="field">RAM · GiB<input name="memory" type="number" min="0.015625" max="1048576" step="any" defaultValue={(binding?.memory_bytes ?? 4 * GiB) / GiB} required /></label>
        <label className="field">{t("ciDisk")} · GiB<input name="disk" type="number" min="1" max="1024" step="any" defaultValue={(binding?.disk_bytes ?? 10 * GiB) / GiB} required /></label>
      </div>
      <ErrorBox error={inventory.error} retry={inventory.reload} />
      {!readOnly && !canUsePool && <p role="status" className="field-help">{t("bindingPoolReadOnly")}</p>}
      {invalidSelection && <p role="status" className="field-help">{t("bindingComputersChanged")}</p>}
      <details className="binding-advanced"><summary>{t("bindingAdvanced")}</summary>
        <ComputerSelection {...selection} selected={computers} onChange={setComputers} />
        {canReadComputers && verified && !options.length && <p className="field-help">{t("ciNoComputers")}</p>}
        <div className="binding-form-grid"><label className="field">{t("bindingPreparation")}<input aria-label={t("bindingPreparation")} name="wait" type="number" min="10" max="300" defaultValue={binding?.preparation_seconds ?? 300} required /><small>{t("bindingPreparationHelp")}</small></label><label className="field">{t("bindingDuration")}<input name="duration" type="number" min="1" max="360" step="any" defaultValue={(binding?.timeout_seconds ?? 3600) / 60} required /></label></div>
      </details><p className="field-help">{t("ciCapacityPolicy")}</p>
      <WorkflowProfiles {...selection} profiles={profiles} onChange={setProfiles} defaults={{ ...defaults, computer_ids: computers }} workflows={metadata.workflows.filter(row => allWorkflows || paths.includes(row.path))} inventoryReadable={canReadComputers} />
      <ErrorBox error={error} conflict="bindingConflict" />
      <button className="button primary" aria-disabled={!canSave} formNoValidate={!canSave}>{t(busy ? "waiting" : binding ? "bindingSave" : "repositoryConnect")}</button>
    </fieldset>
  </form>;
}

function selectedComputers(defaults: string[], profiles: Record<string, Partial<CIProfile>>) {
  return defaults.concat(Object.values(profiles).flatMap(profile => profile.computer_ids ?? []));
}

function WorkflowSetup({ binding, workflows, focusFrom }: { binding: CIRoute; workflows: RepositoryConfiguration["workflows"]; focusFrom?: Element | null }) {
  const { t } = useI18n();
  const allowed = workflows.filter(row => binding.workflow_paths == null ? row.path === binding.workflow_path : !binding.workflow_paths.length || binding.workflow_paths.includes(row.path));
  const [chosenPath, setPath] = useState(allowed[0]?.path ?? "");
  const workflow = allowed.find(row => row.path === chosenPath) ?? allowed[0];
  const [chosenJob, setJob] = useState(workflow?.jobs.includes(binding.job_key) ? binding.job_key : workflow?.jobs[0] ?? "");
  const job = workflow?.jobs.includes(chosenJob) ? chosenJob : workflow?.jobs[0] ?? "";
  const profile = { ...binding, ...binding.workflow_profiles?.[workflow?.path ?? ""] };
  const text = useRef<HTMLTextAreaElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { if (focusFrom !== undefined && (document.activeElement === focusFrom || document.activeElement === document.body)) { heading.current?.focus({ preventScroll: true }); heading.current?.scrollIntoView({ block: "start" }); } }, [focusFrom]);
  const [copyState, setCopy] = useState<{ key: string; state: "bindingCopied" | "bindingCopyFallback" } | null>(null);
  const snippetKey = `${binding.id}/${binding.revision}/${workflow?.path}/${job}`;
  const currentSnippet = useRef(snippetKey);
  currentSnippet.current = snippetKey;
  const snippet = useData(signal => workflow && job ? api<{ yaml: string }>(`github/routes/${binding.id}/workflow?${new URLSearchParams({ workflow_path: workflow.path, job_key: job })}`, { signal }) : Promise.resolve(null), snippetKey);
  return <section className="panel repository-yaml"><h2 id="workflow-setup" ref={heading} tabIndex={-1}>{t("bindingSetup")}</h2><p className="muted">{t("bindingSetupHelp")}</p>
    <ol className="actions-ci-steps muted"><li>{t("ciWorkflowHelp")}</li><li>{t("ciWorkflowTarget")}</li><li>{t("ciWorkflowApply")}</li></ol>
    <details><summary>{t("bindingAdvanced")}</summary><p className="field-help">{t("ciWorkflowCaveats")}</p></details>
    {!workflow ? <p role="status">{t("bindingNoWorkflows")}</p> : <>
      <div className="binding-form-grid"><label className="field">{t("bindingWorkflow")}<Select aria-label={t("bindingWorkflow")} value={workflow.path} onChange={event => { setPath(event.target.value); setJob(""); setCopy(null); }}>{allowed.map(row => <option key={row.path} value={row.path}>{row.name} · {row.path}</option>)}</Select></label><label className="field">{t("bindingJob")}<Select aria-label={t("bindingJob")} value={job} disabled={!job} onChange={event => { setJob(event.target.value); setCopy(null); }}>{workflow.jobs.map(name => <option key={name}>{name}</option>)}</Select></label></div>
      {!job ? <p role="status">{t("bindingWorkflowNoJobs")}</p> : <>
      <p className="field-help">{t("bindingJobHelp")}</p><p className="field-help">{t("bindingProfileApplied")}: {binding.workflow_profiles?.[workflow.path] ? workflow.path : t("bindingDefaultProfile")} · {profile.cpu_millis / 1000} CPU · {profile.memory_bytes / GiB} GiB RAM · {profile.disk_bytes / GiB} GiB</p><ErrorBox error={snippet.error} retry={snippet.reload} />
      {snippet.loading ? <Loading /> : snippet.data && <><label className="field">Workflow YAML<textarea aria-label="Workflow YAML" ref={text} readOnly rows={14} value={snippet.data.yaml} spellCheck={false} /></label><button className="button secondary" onClick={async () => {
        const target = text.current;
        try {
          await navigator.clipboard.writeText(snippet.data!.yaml);
          if (currentSnippet.current === snippetKey && text.current === target) setCopy({ key: snippetKey, state: "bindingCopied" });
        } catch {
          if (currentSnippet.current === snippetKey && text.current === target) { target?.select(); setCopy({ key: snippetKey, state: "bindingCopyFallback" }); }
        }
      }}>{t("bindingCopyYaml")}</button><p role="status">{copyState?.key === snippetKey ? t(copyState.state) : ""}</p></>}
      </>}
    </>}
  </section>;
}

function RunHistory({ binding, refreshCount }: { binding: CIRoute; refreshCount: number }) {
  const { t } = useI18n();
  const runs = useData(async signal => {
    const rows = await allPages<CIRun>(`github/routes/${binding.id}/runs?order=received_at`, signal, { pageSize: 100 });
    if (rows.every(row => row.sort_key !== undefined)) {
      return rows.sort((a, b) => b.sort_key!.localeCompare(a.sort_key!));
    }
    return rows.sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at) || b.run_id - a.run_id || b.run_attempt - a.run_attempt || b.id.localeCompare(a.id));
  }, `${binding.id}/${binding.revision}/${refreshCount}`, true);
  return <section className="panel repository-runs"><h2>{t("ciRunHistory")}</h2><ErrorBox error={runs.error} retry={runs.reload} />{runs.loading && !runs.data ? <Loading /> : runs.data && <>{!runs.data.length && <p className="field-help">{t("ciNoRuns")}</p>}<div className="actions-ci-runs">{runs.data.map(run => <p key={run.id}><a href={run.job_url ?? run.url} target="_blank" rel="noreferrer">#{run.run_id} / {run.run_attempt}{run.github_job_id && ` · ${t("ciJob")} #${run.github_job_id}`}</a><span className="actions-ci-status" data-status={run.status} data-result={run.reason ?? run.status}>{t(runLabel(run))}</span>{runReason(run.reason) && <span className="muted">{t(runReason(run.reason)!)}</span>}</p>)}</div></> }</section>;
}
