import { useCallback, useEffect, useLayoutEffect, useRef, useState, type MouseEvent, type PointerEvent as ReactPointerEvent, type RefObject } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { api, ApiError, request, withDeadline } from "../lib/api";
import { GiB, number } from "../lib/chart";
import { computerAvailability } from "../lib/computerAvailability";
import { computerHostLabel, usePoolRead, useReloadOnComputerPoolChange, type ConnectedPoolOrigin } from "../lib/compute";
import { coreGenitiveUnit, useI18n } from "../lib/i18n";
import { useSession } from "../lib/session";
import type { CapacityHistory, Computer, ComputerSort, ConnectedComputer, OrganizationMembershipCheck, Pool, Summary } from "../lib/types";
import { useData, useRefreshWhileVisible } from "../lib/useData";
import { siteURL } from "../lib/site";
import { CapacityChart } from "./CapacityChart";
import { Icon, Loading, RetryErrorBox, useRestoreFocusOnRemoval } from "./UI";

export type OrganizationResourceAccess = "available" | "checking" | "denied" | "unverified";
type ResourcePool = Pick<Pool, "kind" | "id">;
type PoolSnapshot = { inventory: Summary; available: Summary; computers: Computer[]; check_revision?: number; totalsStale?: boolean };
type WidgetRead<T> = Pick<ReturnType<typeof useData<T>>, "data" | "error" | "loading" | "reload">;
type ResourceAccessCheck = (error: ApiError) => boolean;

export function usePoolPointerLayout(holdContent?: (control: HTMLElement) => (() => void) | undefined) {
  const gesture = useRef<AbortController | null>(null);
  useEffect(() => () => gesture.current?.abort(), []);

  return (event: ReactPointerEvent<HTMLElement>) => {
    if (!event.isTrusted || !event.isPrimary || event.button !== 0 || !(event.target instanceof Element)) return;
    const control = event.target.closest<HTMLElement>('a[href], button, input, select, textarea, summary, [role="slider"], .tmc-select');
    if (!control) return;
    const openSelect = event.target.closest(".tmc-select__panel");
    gesture.current?.abort();
    const detail = event.currentTarget.closest(".organization-detail");
    const releaseContent = holdContent?.(control);
    if (!detail && !releaseContent) return;
    const sections = detail
      ? detail.querySelectorAll<HTMLElement>(".organization-hero, .organization-overview, .organization-computers, .organization-people, .organization-member-results, .organization-pool-chart")
      : event.currentTarget.querySelectorAll<HTMLElement>(".connected-computer-row");
    const layout = Array.from(sections, (section) => ({
      section,
      size: section.getBoundingClientRect().height,
      blockSize: section.style.blockSize,
      overflow: section.style.overflow,
    }));
    const pointerId = event.pointerId;
    const controller = new AbortController();
    gesture.current = controller;
    const options = { capture: true, signal: controller.signal };
    const pressedHref = control.getAttribute("href");
    let released = false;
    let expiry: number | undefined;
    const abort = () => controller.abort();

    // A response can move the control before the browser dispatches its click.
    for (const { section, size } of layout) {
      section.style.blockSize = `${size}px`;
      if (!openSelect || !section.contains(openSelect)) section.style.overflow = "clip";
    }
    window.addEventListener("pointerup", (up) => {
      if (up.pointerId !== pointerId) return;
      released = true;
      // Touch browsers dispatch click after pointerup. A canceled gesture may send no click.
      expiry = window.setTimeout(abort, up.pointerType === "touch" ? 400 : 100);
    }, options);
    window.addEventListener("click", (click) => {
      if (!released || click.detail === 0) return;
      if (click.target instanceof Node && (!control.contains(click.target) || control.getAttribute("href") !== pressedHref)) {
        click.preventDefault();
        click.stopPropagation();
      }
      window.clearTimeout(expiry);
      expiry = window.setTimeout(abort);
    }, options);
    window.addEventListener("pointercancel", (cancel) => {
      if (cancel.pointerId === pointerId) abort();
    }, options);
    window.addEventListener("pointerdown", abort, options);
    window.addEventListener("blur", abort, { signal: controller.signal });
    controller.signal.addEventListener("abort", () => {
      window.clearTimeout(expiry);
      for (const { section, blockSize, overflow } of layout) {
        section.style.blockSize = blockSize;
        section.style.overflow = overflow;
      }
      releaseContent?.();
    }, { once: true });
  };
}

// Keep the pressed link under the pointer while a different row disappears.
// Callers hide removed rows immediately and use the held order until release.
export function useComputerRowGesture<T>(key: string, snapshot: T | null, error: unknown, rememberFocus: () => void,
  pressedLink: React.RefObject<HTMLElement | null>) {
  const [press, setPress] = useState<{ key: string; snapshot: T; error: unknown } | null>(null);
  const holdRowLink = usePoolPointerLayout(control => {
    if (!snapshot || !["pool", "details"].includes(control.dataset.computerControl ?? "")) return;
    rememberFocus();
    pressedLink.current = control;
    setPress({ key, snapshot, error });
    return () => {
      pressedLink.current = null;
      setPress(null);
    };
  });
  const denied = error instanceof ApiError && error.status >= 400 && error.status < 500;
  const active = snapshot && press?.key === key && !denied ? press : null;
  return { held: active?.snapshot, visibleError: active ? active.error : error, holdRowLink };
}

// A deletion on an earlier page can move the pressed row out of this slice.
// Verify it in the same inventory without adding it to the new page.
export async function displacedComputer<T extends Computer | ConnectedComputer>(
  link: HTMLElement | null, signal: AbortSignal, rows: T[], total: number | null, lookup: (id: string) => Promise<T[]>,
) {
  const id = link?.closest<HTMLElement>("[data-computer-id]")?.dataset.computerId;
  if (!link || !id || total === rows.length || rows.some(row => row.id === id)) return;
  // A release during the lookup must not navigate to a forgotten computer.
  // Keep the original link (including its router state) for a confirmed row.
  const poolId = link.dataset.poolId;
  let click: globalThis.MouseEvent | undefined;
  const defer = (event: globalThis.MouseEvent) => { event.preventDefault(); click = event; };
  const cancel = () => { click = undefined; };
  link.addEventListener("click", defer, { signal });
  window.addEventListener("pointerdown", cancel);
  window.addEventListener("keydown", cancel);
  let row: T | undefined;
  try {
    row = (await lookup(id)).find(row => row.id === id);
  } catch (error) {
    // A revoked pool takes precedence. A failed row check alone cannot
    // invalidate a successful page read or confirm the old link.
    if (error instanceof ApiError && [401, 403, 404].includes(error.status)) throw error;
  } finally {
    link.removeEventListener("click", defer);
    window.removeEventListener("pointerdown", cancel);
    window.removeEventListener("keydown", cancel);
  }
  if (row && click && !signal.aborted && link.isConnected && link.dataset.poolId === poolId) {
    if (poolId === undefined || ("pool" in row && row.pool && (row.pool.company_id ?? "personal") === poolId)) {
      link.dispatchEvent(new window.MouseEvent("click", click));
    }
  }
  return row;
}

function useResourceData<T>(
  pool: ResourcePool,
  read: (signal: AbortSignal) => Promise<T>,
  key: string,
  { enabled = true, refreshMs = 60_000, revision, retainError = pool.kind === "users", onAccessError }: {
    enabled?: boolean; refreshMs?: number; revision?: number; retainError?: boolean; onAccessError?: ResourceAccessCheck;
  } = {},
) {
  const userId = useSession().user!.id;
  const state = usePoolRead(read, key, true, { revision, retainError, onAccessError });
  const { reload } = state;
  useReloadOnComputerPoolChange(userId, () => { if (enabled) reload(); }, pool.kind === "companies" ? pool.id : null);
  useRefreshWhileVisible(reload, enabled, refreshMs);
  return state;
}

export function usePoolOverview(pool: ResourcePool, { enabled = true, revision, onAccessError, onRead, sort = "id" }: {
  enabled?: boolean;
  revision?: number;
  onAccessError?: ResourceAccessCheck;
  onRead?: (membership: OrganizationMembershipCheck) => void;
  sort?: ComputerSort;
} = {}) {
  const query = sort === "id" ? "" : `?sort=${sort}`;
  const path = `${pool.kind}/${pool.id}/resources/pool-overview${query}`;
  const recordSnapshot = (snapshot: PoolSnapshot, membershipId?: string) => {
    const revision = snapshot.check_revision;
    if (membershipId && revision !== undefined) onRead?.({ id: membershipId, revision });
  };
  const state = useResourceData(pool, async (signal) => {
    if (!enabled) return null;
    const read = (readSignal: AbortSignal) => request<PoolSnapshot>(path, { signal: readSignal });
    const snapshot = await (pool.kind === "users" ? read(signal) : withDeadline(signal, read));
    if (!signal.aborted) recordSnapshot(snapshot.data, snapshot.organizationMembershipId);
    return snapshot.data;
  }, `${path}/${enabled}`, { enabled, revision, retainError: true, onAccessError });
  const viewer = useSession().user!.id;
  const companyId = pool.kind === "companies" ? pool.id : null;
  const [departures, setDepartures] = useState<ReadonlyMap<string, number>>(() => new Map());
  const [arrivalRevision, setArrivalRevision] = useState(-1);
  useReloadOnComputerPoolChange(viewer, ({ computerId, assignment, forgotten }) => {
    if (forgotten) {
      // A forgotten ID cannot rejoin this pool at any later revision.
      setDepartures(previous => new Map(previous).set(computerId, Infinity));
      // A preview contains at most three computers, so it cannot tell us
      // how much capacity to subtract. Keep the other cards while refreshing.
      state.update(current => current && { ...current, totalsStale: true });
      return;
    }
    if (!enabled || !assignment) return;
    const snapshotRevision = state.data?.check_revision ?? -1;
    const inPool = assignment.companyId === companyId && assignment.canRead && assignment.assigned !== false;
    if (inPool && assignment.assigned && assignment.revision > snapshotRevision) {
      setArrivalRevision((previous) => Math.max(previous, assignment.revision));
    }
    setDepartures((previous) => {
      if (Math.max(snapshotRevision, previous.get(computerId) ?? -1) >= assignment.revision || inPool && !previous.has(computerId) ||
          !inPool && !!companyId && assignment.companyId === companyId) return previous;
      const next = new Map(previous);
      if (inPool) next.delete(computerId);
      else next.set(computerId, assignment.revision);
      return next;
    });
  }, companyId);
  return { ...state, departures, arrivalRevision, recordSnapshot, sort };
}

export function PoolOverview({ state, computerCount, memberCount, personal = false, access = "available" }: {
  state: WidgetRead<PoolSnapshot>;
  computerCount?: number;
  memberCount?: number;
  personal?: boolean;
  access?: OrganizationResourceAccess;
}) {
  const { t, locale } = useI18n();
  const resourcesVisible = access === "available";
  const data = resourcesVisible && !state.error && !state.data?.totalsStale ? state.data : null;
  const cpu = data?.inventory.resources.find((resource) => resource.code === "cpu");
  const memory = data?.inventory.resources.find((resource) => resource.code === "memory");
  const freeCpu = data?.available.resources.find((resource) => resource.code === "cpu")?.free ?? 0;
  const freeMemory = data?.available.resources.find((resource) => resource.code === "memory")?.free ?? 0;
  const dash = "—";
  const formatCount = (count?: number) => count === undefined ? dash : number(count, locale);
  const metrics: { icon: string; label: string; value: string; detail?: string; testId?: string }[] = [
    { icon: "computer", label: t("computers"), value: formatCount(data?.inventory.computer_count ?? computerCount), detail: data && !personal ? `${number(data.available.computer_count, locale)} ${t("organizationAvailableCount")}` : undefined },
    { icon: "cpu", label: t("organizationCpuFree"), value: data ? number(freeCpu / 1000, locale) : dash, detail: data ? `${t("of")} ${number((cpu?.total ?? 0) / 1000, locale)} ${t(coreGenitiveUnit((cpu?.total ?? 0) / 1000, locale))}` : undefined },
    { icon: "memory", label: t("organizationMemoryFree"), value: data ? number(freeMemory / GiB, locale) : dash, detail: data ? `${t("of")} ${number((memory?.total ?? 0) / GiB, locale)} GiB` : undefined },
    personal
      ? { icon: "compute", label: t("availableComputers"), value: formatCount(data?.available.computer_count), testId: "computer-count" }
      : { icon: "users", label: t("members"), value: formatCount(memberCount) },
  ];
  return <section className="organization-widget organization-overview" aria-label={t(personal ? "personalPoolOverview" : "organizationOverview")}
    aria-busy={access === "checking" || resourcesVisible && state.loading}>
    <dl className="organization-overview-metrics">
      {metrics.map(({ icon, label, value, detail, testId }) => <div key={icon}>
        <dt><Icon name={icon} size={17} />{label}</dt>
        <dd data-testid={testId}>{value}</dd>
        {detail && <dd className="organization-metric-detail">{detail}</dd>}
      </div>)}
    </dl>
  </section>;
}

export function PoolComputers({ state, computerCount, query, personal = false, access = "available", onAccessError }: {
  state: WidgetRead<PoolSnapshot> & { departures: ReadonlyMap<string, number>; arrivalRevision: number };
  computerCount?: number;
  query: string;
  personal?: boolean;
  access?: OrganizationResourceAccess;
  onAccessError?: (error: ApiError) => void;
}) {
  const { t, locale, language } = useI18n();
  const resourcesVisible = access === "available";
  const navigate = useNavigate();
  const connectedPoolOrigin: ConnectedPoolOrigin | undefined = useLocation().state?.connectedPoolOrigin;
  const navigationState = connectedPoolOrigin ? { connectedPoolOrigin } : undefined;
  const lookup = useRef<{ controller: AbortController; computerId: string } | null>(null);
  const [lookupFailure, setLookupFailure] = useState<{ computerId: string; target: string; error: unknown } | null>(null);
  const [held, setHeld] = useState<{ computers?: Computer[]; error: unknown; loading: boolean; revision?: number } | null>(null);
  const denied = state.error instanceof ApiError && state.error.status >= 400 && state.error.status < 500;
  const visible = resourcesVisible && !denied ? held : null;
  const visibleError = visible ? visible.error : state.error;
  const count = resourcesVisible && !visibleError && state.data && !state.data.totalsStale
    ? state.data.inventory.computer_count : computerCount;
  const revision = state.data?.check_revision;
  const departed = useCallback((computerId: string, snapshotRevision?: number) =>
    (state.departures.get(computerId) ?? -1) > (snapshotRevision ?? -1), [state.departures]);
  const currentComputers = state.data?.computers.filter((computer) => !departed(computer.id, revision));
  const computers = visible ? visible.computers : currentComputers;
  const awaitingArrival = state.arrivalRevision > (revision ?? -1);
  const loading = state.loading && (!state.data || currentComputers?.length === 0 &&
    (state.data.computers.length > 0 || awaitingArrival));
  const holdLayout = usePoolPointerLayout(() => {
    setHeld({ computers: currentComputers, error: state.error, loading, revision });
    return () => setHeld(null);
  });
  useLayoutEffect(() => {
    if (!resourcesVisible || denied) setHeld(null);
  }, [resourcesVisible, denied]);
  useLayoutEffect(() => {
    setLookupFailure(null);
    return () => lookup.current?.controller.abort();
  }, [query, resourcesVisible]);
  useLayoutEffect(() => {
    const pending = lookup.current;
    if (pending && departed(pending.computerId, revision)) pending.controller.abort();
    if (lookupFailure && departed(lookupFailure.computerId, revision)) setLookupFailure(null);
  }, [departed, revision, lookupFailure]);
  const openUnlisted = (computerId: string, target: string) => {
    lookup.current?.controller.abort();
    const controller = new AbortController();
    lookup.current = { controller, computerId };
    const cancel = () => controller.abort();
    for (const type of ["pointerdown", "keydown"]) {
      window.addEventListener(type, cancel, { capture: true, signal: controller.signal });
    }
    const scoped = new URLSearchParams(query);
    scoped.set("computer_id", computerId);
    scoped.set("limit", "1");
    void withDeadline(controller.signal, (signal) => api<Computer[]>(`computers?${scoped}`, { signal }))
      .then((matched) => {
        if (controller.signal.aborted) return;
        setLookupFailure(null);
        if (matched.some((computer) => computer.id === computerId)) navigate(target, { state: navigationState });
      })
      .catch((error) => {
        if (controller.signal.aborted) return;
        if (error instanceof ApiError && (error.status === 403 || error.status === 404)) {
          setLookupFailure(null);
          onAccessError?.(error);
        } else {
          setLookupFailure({ computerId, target, error });
        }
      })
      .finally(cancel);
  };
  const inventoryLink = useRef<HTMLAnchorElement>(null);
  const restoreFocus = useCallback(() => {
    if (document.activeElement === document.body) inventoryLink.current?.focus();
  }, []);
  const fewCount = computers?.length ?? 0;
  const few = !personal && computers !== undefined && fewCount < 3;
  const fewSize = fewCount === 0 ? "is-zero" : fewCount === 1 ? "is-one" : "is-two";
  const cards = <ul className={`organization-computer-cards${few ? ` is-few ${fewSize}` : ""}`}>
    {computers?.map((computer) => {
      const missing = visible !== null && !currentComputers?.some((current) => current.id === computer.id);
      const completeInventory = count !== undefined && count <= (currentComputers?.length ?? 0);
      const withdrawn = !!visible && departed(computer.id, visible.revision);
      return <PoolComputerCard key={`${computer.id}/${withdrawn}`} computer={computer} query={query} navigationState={navigationState}
        withdrawn={withdrawn}
        unavailable={missing && completeInventory} verify={missing && !completeInventory ? openUnlisted : undefined}
        restoreFocus={restoreFocus} />;
    })}
    {few && <li className={`organization-computer-placeholder span-${3 - fewCount}`}>
      <a className="organization-computer-connect" href={siteURL(language, "/products/compute/#download")}
        target="_blank" rel="noreferrer">
        <span className="organization-computer-connect-icon"><Icon name="plus" size={17} /></span>
        <strong>{t("connectComputer")}</strong>
        <small>{t("connectComputerHint")}</small>
      </a>
    </li>}
  </ul>;
  return <section className="organization-widget organization-computers" data-empty={count === 0 || undefined}
    aria-label={t("computers")} aria-busy={access === "checking" || resourcesVisible && state.loading}
    onPointerDownCapture={holdLayout}>
    <header className="organization-widget-header">
      <h2>{t("computers")} {count !== undefined && <span className="organization-widget-count" aria-hidden="true">{number(count, locale)}</span>}</h2>
      {resourcesVisible && <Link ref={inventoryLink} className="text-link" to={`/compute/computers?${query}`}
        state={navigationState}>{t("viewComputers")}</Link>}
    </header>
    {access === "checking" && <Loading />}
    {access === "denied" && <p className="muted">{t("resourcesReadDenied")}</p>}
    {resourcesVisible && (visibleError ? <RetryErrorBox error={visibleError} retry={state.reload} restoreFocus={restoreFocus} /> :
      (visible ? visible.loading : loading) ? <Loading /> : <>
        {!computers?.length && <p className="muted">{t(personal ? "noPersonalComputers" : "noOrganizationComputers")}</p>}
        {(computers?.length || few) && cards}
      </>)}
    {resourcesVisible && lookupFailure && <RetryErrorBox error={lookupFailure.error} restoreFocus={restoreFocus} retryLabel="retryOpenComputer"
      retry={() => openUnlisted(lookupFailure.computerId, lookupFailure.target)} />}
  </section>;
}

function PoolComputerCard({ computer, query, navigationState, unavailable, withdrawn, verify, restoreFocus }: {
  computer: Computer;
  query: string;
  navigationState?: { connectedPoolOrigin: ConnectedPoolOrigin };
  unavailable: boolean;
  withdrawn: boolean;
  verify?: (id: string, target: string) => void;
  restoreFocus: () => void;
}) {
  const { t, locale } = useI18n();
  const { status, available } = computerAvailability(computer);
  const hostLabel = computerHostLabel(computer);
  const link = useRef<HTMLAnchorElement>(null);
  useRestoreFocusOnRemoval(link, restoreFocus);
  const target = `/compute/computers/${computer.id}?${query}`;
  const check = (event: MouseEvent<HTMLAnchorElement>) => {
    if (unavailable) {
      event.preventDefault();
    } else if (verify && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
      event.preventDefault();
      verify(computer.id, target);
    }
  };
  const contents = <>
      <div className="organization-computer-top">
        <span className="organization-computer-icon"><Icon name="computer" size={20} /></span>
        <span className={`organization-computer-status ${status}`}><i aria-hidden="true" />{t(status)}</span>
      </div>
      <div className="organization-computer-identity">
        <strong>{computer.name || computer.id.slice(0, 8)}</strong>
        {hostLabel && <small>{hostLabel}</small>}
      </div>
      <div className="organization-computer-capacity">
        <span>CPU · {t("free")}</span>
        <strong>{available ? number(computer.free_cpu / 1000, locale) : "—"} / {number(computer.cpu_millis / 1000, locale)}</strong>
      </div>
  </>;
  return <li aria-hidden={withdrawn || undefined}>
    {withdrawn ? <div className="organization-computer-card" style={{ visibility: "hidden" }}>{contents}</div> :
      <Link ref={link} className="organization-computer-card" to={target} state={navigationState}
        aria-disabled={unavailable || undefined} tabIndex={unavailable ? -1 : undefined} onClick={check}>{contents}</Link>}
  </li>;
}

export function PersonalPoolResources({ userId, query, revision }: { userId: string; query: string; revision: number }) {
  const pool = { kind: "users", id: userId } as const;
  const overview = usePoolOverview(pool, { revision });
  return <>
    <PoolOverview state={overview} personal />
    <PoolComputers state={overview} query={query} personal />
    <PersonalPoolCapacityChart pool={pool} revision={revision} overview={overview} />
  </>;
}

function capacityDiffers(snapshot: PoolSnapshot, history: CapacityHistory) {
  const latest = history.points.at(-1);
  const cpu = snapshot.available.resources.find((resource) => resource.code === "cpu");
  const memory = snapshot.available.resources.find((resource) => resource.code === "memory");
  return (cpu?.total ?? 0) !== (latest?.cpu_millis ?? 0) ||
    (cpu?.occupied ?? 0) !== (latest?.cpu_occupied_millis ?? 0) ||
    (memory?.total ?? 0) !== (latest?.memory_bytes ?? 0) ||
    (memory?.occupied ?? 0) !== (latest?.memory_occupied_bytes ?? 0);
}

function usePoolSnapshotCorrection(
  pool: ResourcePool,
  overview: ReturnType<typeof usePoolOverview>,
  state: ReturnType<typeof useData<CapacityHistory>>,
  onAccessError?: ResourceAccessCheck,
) {
  const { data: history, error, loading, update: updateHistory } = state;
  const { data: snapshot, error: overviewError, loading: overviewLoading, update: updateOverview } = overview;
  const mismatch = snapshot && history && !loading && !error && !overviewLoading && !overviewError &&
    history.to_time === history.as_of && history.points.length > 0 && capacityDiffers(snapshot, history);
  const query = overview.sort === "id" ? "" : `?sort=${overview.sort}`;
  const path = `${pool.kind}/${pool.id}/resources/pool-snapshot${query}`;
  const correctionKey = mismatch ? `${path}/${snapshot.inventory.as_of}/${history.to_time}` : path;
  const correction = usePoolRead(async (signal) => {
    if (!mismatch) return;
    const current = await withDeadline(signal, (readSignal) => request<{ overview: PoolSnapshot; history: CapacityHistory }>(
      path, { signal: readSignal },
    ));
    if (!signal.aborted) {
      overview.recordSnapshot(current.data.overview, current.organizationMembershipId);
      updateOverview(current.data.overview);
      updateHistory(current.data.history);
    }
  }, correctionKey, false, { retainError: true, onAccessError });
  useRefreshWhileVisible(correction.reload, !!mismatch && !correction.loading, 5_000);
  if (!mismatch) return state;
  return {
    ...state,
    loading: correction.loading,
    ...(correction.error ? { error: correction.error, reload: correction.reload } : {}),
  };
}

function chartAccessDenied(error: unknown) {
  return error instanceof ApiError && [401, 403, 404].includes(error.status);
}

function useHoldChartError(error: unknown) {
  const [held, setHeld] = useState<{ error: unknown } | null>(null);
  const holdLayout = usePoolPointerLayout(() => {
    setHeld({ error });
    return () => setHeld(null);
  });
  return { error: chartAccessDenied(error) || held === null ? error : held.error, holdLayout };
}

function CapacityChartWidget({ state, widget, restoreFocus }: {
  state: WidgetRead<CapacityHistory>;
  widget: RefObject<HTMLDivElement | null>;
  restoreFocus: () => void;
}) {
  const { t } = useI18n();
  const { error, holdLayout } = useHoldChartError(state.error);
  const history = chartAccessDenied(state.error) ? null : state.data;
  const errorBox = !!error && <RetryErrorBox error={error} retry={state.reload} restoreFocus={restoreFocus} />;
  const refreshing = state.loading && !!history;
  return <div ref={widget} className="organization-pool-chart" role="group" aria-label={t("history")}
    aria-busy={state.loading} data-stale={!!error && !!history ? "true" : undefined}
    tabIndex={-1} onPointerDownCapture={holdLayout}>
    {history ? <>
      {errorBox}
      {refreshing && <div className="chart-refresh-overlay"><Loading /></div>}
      <CapacityChart history={history} />
    </> : (
      <section className="chart-panel chart-panel--state" aria-label={t("history")}>
        <header className="chart-header"><h3>{t("history")}</h3></header>
        <div className="chart-state">
          {errorBox}
          {state.loading && !error && <Loading />}
        </div>
      </section>
    )}
  </div>;
}

export function OrganizationPoolCapacityChart({ companyId, overview, onRead, onAccessError }: {
  companyId: string;
  overview: ReturnType<typeof usePoolOverview>;
  onRead: (membership: OrganizationMembershipCheck) => void;
  onAccessError: ResourceAccessCheck;
}) {
  const pool = { kind: "companies", id: companyId } as const;
  const widget = useRef<HTMLDivElement>(null);
  const restoreFocus = useCallback(() => {
    if (document.activeElement === document.body) widget.current?.focus();
  }, []);
  const historyState = useResourceData(pool, async (signal) => {
    const { data, organizationMembershipId, poolCheckRevision } = await withDeadline(signal, (querySignal) =>
      request<CapacityHistory>(`companies/${companyId}/resources/availability-history`, { signal: querySignal }),
    );
    if (!signal.aborted && organizationMembershipId && poolCheckRevision !== undefined) {
      onRead({ id: organizationMembershipId, revision: poolCheckRevision });
    }
    return data;
  }, companyId, { refreshMs: 300_000, retainError: true, onAccessError });
  const state = usePoolSnapshotCorrection(pool, overview, historyState, onAccessError);
  return <CapacityChartWidget state={state} widget={widget} restoreFocus={restoreFocus} />;
}

function PersonalPoolCapacityChart({ pool, revision, overview }: {
  pool: ResourcePool;
  revision: number;
  overview: ReturnType<typeof usePoolOverview>;
}) {
  const widget = useRef<HTMLDivElement>(null);
  const restoreFocus = useCallback(() => {
    if (document.activeElement === document.body) widget.current?.focus();
  }, []);
  const historyState = useResourceData(pool, (signal) =>
    api<CapacityHistory>(`users/${pool.id}/resources/availability-history`, { signal }), pool.id, { revision });
  const state = usePoolSnapshotCorrection(pool, overview, historyState);
  return <CapacityChartWidget state={state} widget={widget} restoreFocus={restoreFocus} />;
}
