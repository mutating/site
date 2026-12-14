import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, ApiError, request, withDeadline } from "../lib/api";
import { computerHostLabels, forgetComputer, useReloadOnComputerPoolChange } from "../lib/compute";
import { computerAvailability } from "../lib/computerAvailability";
import { useData, useRefreshWhileVisible } from "../lib/useData";
import { useReloadOnOrganizationChange } from "../lib/useOrganizationDirectory";
import { useSession } from "../lib/session";
import { useI18n } from "../lib/i18n";
import { GiB, number } from "../lib/chart";
import type { Computer as ComputerData, ConnectedComputer, ConnectedComputerPage } from "../lib/types";
import { Benchmarks } from "../components/Benchmarks";
import { ConfirmDialog, Heading, Icon, Loading, RetryErrorBox } from "../components/UI";

export function Computer({ interrupted }: { interrupted: RefObject<boolean> }) {
  const computerId = useParams().computerId!.toLowerCase();
  return <ComputerView key={computerId} computerId={computerId} interrupted={interrupted} />;
}

function ComputerView({ computerId, interrupted }: {
  computerId: string;
  interrupted: RefObject<boolean>;
}) {
  const { t, locale } = useI18n();
  const viewer = useSession().user!.id;
  const connectedPoolOrigin = useLocation().state?.connectedPoolOrigin;
  const [params] = useSearchParams();
  const companyId = params.get("company_id")?.toLowerCase() ?? null;
  const back = new URLSearchParams(params);
  const fromConnected = back.get("from") === "connected";
  back.delete("benchmark");
  if (fromConnected) back.delete("from");
  else if (!back.has("company_id") && !back.has("user_id")) back.set("user_id", viewer);
  const backLink = useRef<HTMLAnchorElement>(null);
  const details = useRef<HTMLDivElement>(null);
  const restoreRetryFocus = useCallback(() => {
    if (document.activeElement === document.body) backLink.current?.focus();
  }, []);
  const forgetButton = useRef<HTMLButtonElement | null>(null);
  const returnToButton = useRef(false);
  // The action can disappear temporarily during a check, or permanently
  // after another session forgets this device.
  const restoreForgetFocus = useCallback(() => {
    returnToButton.current = !forgetButton.current;
    (forgetButton.current ?? backLink.current)?.focus({ preventScroll: true });
  }, []);
  const attachForgetButton = useCallback((button: HTMLButtonElement | null) => {
    const wasFocused = document.activeElement === forgetButton.current;
    forgetButton.current = button;
    if (!button && wasFocused) restoreForgetFocus();
    else if (button && returnToButton.current) {
      returnToButton.current = false;
      if (document.activeElement === backLink.current) restoreForgetFocus();
    }
  }, [restoreForgetFocus]);
  const navigate = useNavigate();
  const [confirmation, setConfirmation] = useState<{ device: ConnectedComputer; key: string; submitted?: boolean } | null>(null);
  const connection = useData(
    signal => withDeadline(signal, ownerSignal =>
      api<ConnectedComputerPage>(`connected-computers?computer_id=${encodeURIComponent(computerId)}`, { signal: ownerSignal })),
    `${viewer}/${computerId}`,
    true,
    { retainError: true },
  );
  // Only a pending or ambiguous request needs its key after the row disappears.
  useEffect(() => {
    if (connection.data?.items.length === 0 && !confirmation?.submitted) setConfirmation(null);
  }, [connection.data, confirmation?.submitted]);
  // Let the API validate the link. Its replies and tab events always use
  // canonical UUIDs, even for compact, braced or URN links.
  const compactId = computerId.replace(/^urn:uuid:|[-{}]/g, "");
  const matchesId = (id: string) => id.replaceAll("-", "") === compactId;
  const device = connection.error ? undefined : connection.data?.items.find(item => matchesId(item.id));
  const verifiedOwner = useRef<{ companyId: string | null; membershipId?: string; revision?: number } | null>(null);
  const clearDetails = () => {
    const focused = document.activeElement;
    if (focused !== forgetButton.current && details.current?.contains(focused)) backLink.current?.focus();
    state.update(null);
  };
  type ComputerSnapshot = ComputerData & { connection_revision?: number };
  const state = useData<ComputerSnapshot>(
    async (signal) => {
      try {
        const result = await withDeadline(signal, detailSignal =>
          request<ComputerSnapshot>(`computers/${encodeURIComponent(computerId)}`, { signal: detailSignal }));
        if (!signal.aborted) {
          verifiedOwner.current = {
            companyId: result.organizationId ?? (result.organizationMembershipId ? companyId : null),
            membershipId: result.organizationMembershipId,
            revision: result.poolCheckRevision ?? verifiedOwner.current?.revision,
          };
        }
        return result.data;
      } catch (error) {
        if (!signal.aborted && error instanceof ApiError && [401, 403, 404].includes(error.status)) {
          verifiedOwner.current = error.organizationMembershipId
            ? { companyId: error.organizationId ?? companyId, membershipId: error.organizationMembershipId,
                revision: error.poolCheckRevision ?? verifiedOwner.current?.revision }
            : null;
          clearDetails();
          // Ownership may have been read before the device disappeared.
          // Only show the restricted view after a fresh owner lookup.
          if (error.status !== 401) {
            connection.update(null);
            connection.reload();
          }
        }
        throw error;
      }
    },
    computerId,
    true,
    { retainError: true },
  );
  useReloadOnOrganizationChange(viewer, "all", (change) => {
    if (change.type === "created" || change.type === "renamed") return;
    const owner = verifiedOwner.current;
    const currentCompany = change.companyId === (owner ? owner.companyId : companyId);
    const applies = change.type === "removed" && change.membershipId
      ? change.membershipId === owner?.membershipId : currentCompany;
    if (!applies && !currentCompany) return;
    if (applies) clearDetails();
    // Leaving an active pool can also change the connection revision.
    connection.update(null);
    connection.reload();
    state.reload();
  });
  useReloadOnComputerPoolChange(viewer, (change) => {
    if (!matchesId(change.computerId)) return;
    if (change.forgotten) {
      clearDetails();
      connection.update(null);
      setConfirmation(null);
    }
    const revision = verifiedOwner.current?.revision;
    if (change.assignment && (revision === undefined || change.assignment.revision > revision)) {
      verifiedOwner.current = change.assignment;
      if (!change.assignment.canRead) clearDetails();
    }
    state.reload();
    connection.reload();
  });
  useRefreshWhileVisible(state.reload);
  useRefreshWhileVisible(connection.reload);
  const reload = () => {
    interrupted.current = false;
    state.update(null);
    connection.update(null);
    state.reload();
    connection.reload();
  };
  const computer = state.data;
  const availability = computer && computerAvailability(computer);
  const host = computerHostLabels(computer ?? {});
  const error = connection.error ?? state.error;
  const detailsUnavailable = !computer && !!state.error && !(state.error instanceof ApiError && state.error.status === 401);
  const accessMessage = !connection.error && connection.loading ? "loading" : device ? "computerPoolRestricted" : undefined;
  const displayedRevision = computer ? computer.connection_revision : device?.connection_revision;
  const action = device && displayedRevision !== undefined && (
    <button ref={attachForgetButton} className="button secondary compact danger-text" onClick={(event) => {
      event.currentTarget.focus();
      // The detail and ownership reads can straddle a reconnect. Pin the
      // earlier revision so that either stale snapshot triggers a conflict.
      const revision = Math.min(displayedRevision, device.connection_revision);
      setConfirmation({ device: { ...device, connection_revision: revision }, key: crypto.getRandomValues(new Uint32Array(4)).join("-") });
    }}>
      {t("forgetComputer")}
    </button>
  );
  return (
    <>
      <Link
        ref={backLink}
        className="back-link"
        to={{ pathname: "/compute/computers", search: back.toString() }}
        state={connectedPoolOrigin ? { connectedPoolOrigin } : undefined}
      >
        ← {t("backComputers")}
      </Link>
      {!!error && <RetryErrorBox error={error} retry={state.error ? reload : connection.reload}
        restoreFocus={restoreRetryFocus} notFound={accessMessage} forbidden={accessMessage} />}
      {detailsUnavailable && !connection.loading && device ? (
        <section className="panel computer-identity">
          <h2>{t("computer")}</h2>
          {device.name && <p>{device.name}</p>}
          <p className="muted">{device.id}</p>
          {action}
        </section>
      ) : null}
      {state.loading && !computer && !state.error ? (
        <Loading />
      ) : (
        computer && availability && (
          <div ref={details} style={{ display: "contents" }}>
            <Heading
              index={`02 / MUTATING COMPUTE / ${t("computer")}`}
              title={computer.name || computer.id.slice(0, 8)}
              action={
                <button
                  className="button secondary compact"
                  aria-label={t("refresh")}
                  onClick={reload}
                >
                  <Icon name="refresh" size={16} />
                  {t("refresh")}
                </button>
              }
            />
            <section
              className="panel computer-details"
              aria-labelledby="computer-details-title"
              aria-busy={state.loading}
            >
              <h2 id="computer-details-title">{t("computerDetails")}</h2>
              <dl>
                <div>
                  <dt>{t("computerId")}</dt>
                  <dd>{computer.id}</dd>
                </div>
                <div>
                  <dt>{t("operatingSystem")}</dt>
                  <dd>{host.os || "—"}</dd>
                </div>
                <div>
                  <dt>{t("architecture")}</dt>
                  <dd>{host.architecture || "—"}</dd>
                </div>
                <div>
                  <dt>{t("status")}</dt>
                  <dd>{t(availability.status)}</dd>
                </div>
                <div>
                  <dt>
                    CPU · {t("free")} / {t("total")}
                  </dt>
                  <dd>
                    {availability.available ? number(computer.free_cpu / 1000, locale) : "—"}{" "}
                    / {number(computer.cpu_millis / 1000, locale)}
                  </dd>
                </div>
                <div>
                  <dt>
                    {t("memory")} · {t("free")} / {t("total")}
                  </dt>
                  <dd>
                    {availability.available ? number(computer.free_memory / GiB, locale) : "—"}{" "}
                    / {number(computer.memory_bytes / GiB, locale)} GiB
                  </dd>
                </div>
              </dl>
              {action}
            </section>
            <Benchmarks key={computerId} computerId={computerId} interrupted={interrupted} />
          </div>
        )
      )}
      {confirmation && (
        <ConfirmDialog
          title={t("forgetComputer")}
          restoreFocus={restoreForgetFocus}
          warning={t("forgetComputerWarning")}
          value={confirmation.device.name?.trim() || confirmation.device.id.slice(0, 8)}
          conflict="forgetComputerConflict"
          onClose={() => setConfirmation(null)}
          onConfirm={async () => {
            setConfirmation({ ...confirmation, submitted: true });
            try {
              await forgetComputer(viewer, confirmation.device, confirmation.key);
            } catch (error) {
              if (error instanceof ApiError && error.status === 409)
                setConfirmation(current => current?.key === confirmation.key ? { ...current, submitted: false } : current);
              if (!(error instanceof ApiError) || error.status !== 404) throw error;
              reload();
              return;
            }
            if (backLink.current?.isConnected) {
              navigate({ pathname: "/compute/computers", search: fromConnected ? back.toString() : "" }, { replace: true });
            }
          }}
        />
      )}
    </>
  );
}
