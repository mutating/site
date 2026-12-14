import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { Pagination } from "@mutating/ui/react";
import { ComputerInventoryRow } from "../components/ComputerInventoryRow";
import { displacedComputer, useComputerRowGesture } from "../components/OrganizationResources";
import { request, allPages, ApiError, withDeadline } from "../lib/api";
import { computerAvailability } from "../lib/computerAvailability";
import { poolLabel, poolPath, revealFocusedComputeControl, useReloadOnComputerPoolChange } from "../lib/compute";
import { useData, useRefreshWhileVisible } from "../lib/useData";
import { useReloadOnOrganizationChange } from "../lib/useOrganizationDirectory";
import { useSession } from "../lib/session";
import { useI18n } from "../lib/i18n";
import type { Computer, Company } from "../lib/types";
import { Empty, ErrorBox, Heading, Loading } from "../components/UI";
export function PoolComputers() {
  const viewer = useSession().user!.id;
  const { t, locale } = useI18n();
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const connectedPoolOrigin = location.state?.connectedPoolOrigin;
  const navigationState = connectedPoolOrigin ? { connectedPoolOrigin } : undefined;
  const navigate = useNavigate();
  const companyId = params.get("company_id")?.toLowerCase() ?? null;
  const [lostCompanyId, setLostCompanyId] = useState<string | null>(null);
  const verifiedMembership = useRef<{ companyId: string; membershipId: string; revision?: number } | null>(null);
  const showAll = params.get("only_available") === "false";
  const sort = params.get("sort") === "online" ? "online" : null;
  const directoryParam = params.get("directory_search");
  const directorySearch = directoryParam?.startsWith("?") ? directoryParam : "";
  const organizationPage = params.get("organization_page");
  const memberQuery = params.get("organization_q");
  const organizationQuery = new URLSearchParams(organizationPage ? { page: organizationPage } : {});
  if (memberQuery) organizationQuery.set("q", memberQuery);
  const organizationPath = `/organizations/${encodeURIComponent(companyId ?? "")}${organizationQuery.size ? `?${organizationQuery}` : ""}`;
  const userId = params.get("user_id")?.toLowerCase() || viewer;
  const page = Math.max(
    1,
    Math.min(1_000_000, Number.parseInt(params.get("page") || "1", 10) || 1),
  );
  const company = useData(
    (signal) => allPages<Company>("companies", signal),
    viewer,
  );
  const query = new URLSearchParams({
    ...(companyId ? { company_id: companyId } : { user_id: userId }),
    only_available: String(!showAll),
    limit: "10",
    offset: String((page - 1) * 10),
    ...(sort ? { sort } : {}),
  });
  const queryKey = query.toString();
  const title = useRef<HTMLHeadingElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const pressedLink = useRef<HTMLElement | null>(null);
  const pagination = useRef<HTMLElement>(null);
  const currentPageButton = useRef<HTMLButtonElement>(null);
  const retry = useRef<HTMLButtonElement>(null);
  const savedFocus = useRef<{ key: string; element: Element } | null>(null);
  const rememberFocus = () => {
    const element = document.activeElement;
    if (element && (list.current?.contains(element) || retry.current === element)) {
      savedFocus.current = { key: queryKey, element };
    }
  };
  const state = useData<{ data: Computer[]; total: number | null; queryKey: string; poolCheckRevision?: number; pageStale?: boolean; displaced?: Computer }>(
    async (signal) => {
      const read = (listSignal: AbortSignal) => request<Computer[]>(
        `computers?${queryKey}`, { signal: listSignal, retries: recheckingPage ? 0 : undefined },
      );
      try {
        const result = companyId ? await withDeadline(signal, read) : await read(signal);
        const displaced = await displacedComputer(pressedLink.current, signal, result.data, result.total, async id => {
          const scope = new URLSearchParams(queryKey);
          scope.delete("offset");
          scope.set("computer_id", id);
          return (await request<Computer[]>(`computers?${scope}`, { signal, retries: 0 })).data;
        });
        if (!signal.aborted) {
          rememberFocus();
          if (companyId) {
            const membershipId = result.organizationMembershipId;
            verifiedMembership.current = membershipId
              ? { companyId, membershipId, revision: result.poolCheckRevision } : null;
          }
          setLostCompanyId((id) => id === companyId ? null : id);
        }
        return { ...result, queryKey, displaced };
      } catch (error) {
        if (!signal.aborted) {
          rememberFocus();
          if (error instanceof ApiError && [401, 403, 404].includes(error.status)) {
            if (companyId && (error.status === 403 || error.status === 404)) {
              const membershipId = error.status === 403 ? error.organizationMembershipId : undefined;
              verifiedMembership.current = membershipId
                ? { companyId, membershipId, revision: error.poolCheckRevision ?? verifiedMembership.current?.revision } : null;
              setLostCompanyId((id) => error.status === 404 ? companyId : id === companyId ? null : id);
            }
            state.update(null);
          }
        }
        throw error;
      }
    },
    queryKey,
    true,
    { retainError: true },
  );
  useReloadOnOrganizationChange(viewer, companyId, (change) => {
    if (change.type === "renamed") company.reload();
    else {
      const membership = verifiedMembership.current;
      if (change.type === "removed" && (!change.membershipId ||
          membership?.companyId === companyId && membership?.membershipId === change.membershipId)) {
        rememberFocus();
        verifiedMembership.current = null;
        setLostCompanyId(companyId);
        state.update(null);
      }
      state.reload();
    }
  });
  useReloadOnComputerPoolChange(viewer, ({ computerId, assignment, forgotten }) => {
    const member = verifiedMembership.current;
    const checksOrganization = assignment && !!companyId && companyId === assignment.companyId && !!assignment.membershipId;
    const newerAccess = checksOrganization && (member?.companyId !== companyId || member.revision === undefined ||
      member.revision < assignment.revision);
    if (newerAccess) {
      verifiedMembership.current = { companyId, membershipId: assignment.membershipId!, revision: assignment.revision };
    }
    const hidesOrganization = newerAccess && !assignment.canRead;
    const leavesScope = forgotten || assignment && (companyId || userId === viewer) &&
      (assignment.companyId !== companyId || !companyId && (!assignment.canRead || assignment.assigned === false));
    if (hidesOrganization || leavesScope) {
      rememberFocus();
      state.update((current) => {
        if (!current || current.queryKey !== queryKey ||
            assignment && current.poolCheckRevision !== undefined && current.poolCheckRevision >= assignment.revision) return current;
        if (hidesOrganization) return null;
        const remaining = current.data.filter((computer) => computer.id !== computerId);
        const removed = current.data.length - remaining.length;
        const displaced = current.displaced?.id === computerId ? undefined : current.displaced;
        if (!removed && !forgotten && displaced === current.displaced) return current;
        return {
          ...current,
          displaced,
          data: remaining,
          pageStale: current.pageStale || forgotten,
          total: current.total === null ? null : Math.max(0, current.total - removed),
        };
      });
    }
    state.reload();
  }, companyId);
  useRefreshWhileVisible(state.reload);
  // A response from the preceding page must not correct a newer URL.
  const current = state.data?.queryKey === queryKey ? state.data : null;
  const { held, visibleError, holdRowLink } = useComputerRowGesture(queryKey, current, state.error, rememberFocus, pressedLink);
  const data = held ?? current;
  useLayoutEffect(() => {
    const previous = savedFocus.current;
    savedFocus.current = null;
    if (previous?.key !== queryKey) return;
    const { element } = previous;
    if (element.isConnected && !element.matches(":disabled")) return;
    const focused = document.activeElement;
    if (focused !== document.body && focused !== element) return;
    const fallback = pagination.current?.contains(element) ? currentPageButton.current : title.current;
    fallback?.focus();
  }, [data, visibleError, queryKey]);
  const updatePage = (value: number) => {
    const next = new URLSearchParams(params);
    next.set("page", String(value));
    setParams(next, { state: location.state });
  };
  const totalPages = Math.max(1, Math.ceil((data?.total || 0) / 10));
  const outsidePages = !!data && page > totalPages;
  const recheckingPage: boolean = !!current?.pageStale;
  const verifyEmptyPage = page > 1 && recheckingPage && !current?.data.length;
  const previousPage = useRef(page);
  const firstRow = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (outsidePages && !state.loading && (verifyEmptyPage || !state.error)) {
      const next = new URLSearchParams(params);
      next.set("page", String(totalPages));
      navigate({ search: next.toString(), hash: location.hash }, {
        replace: true,
        state: location.hash === "#main" ? { ...location.state, keepScroll: true } : location.state,
      });
    }
  }, [outsidePages, verifyEmptyPage, state.loading, state.error, totalPages, params, navigate, location.hash, location.state]);
  useEffect(() => {
    if (!data || outsidePages || previousPage.current === page) return;
    previousPage.current = page;
    if (location.hash === "#main" && document.activeElement === document.getElementById("main")) return;
    const frame = requestAnimationFrame(() => {
      firstRow.current?.scrollIntoView({ block: "start" });
    });
    return () => cancelAnimationFrame(frame);
  }, [page, data, outsidePages, location.hash]);
  const lostCompany = companyId !== null && lostCompanyId === companyId;
  const organization = companyId && !lostCompany ? company.data?.find((c) => c.id === companyId) : null;
  const personal = t("personalPool");
  const label = companyId
    ? organization ? poolLabel(organization.name, personal, t("organizationType"), t("noPool")) : t("organizationType")
    : personal;
  const backPath = companyId ? (lostCompany ? `/organizations${directorySearch}` : organizationPath) : poolPath(null);
  const backLabel = companyId ? (lostCompany ? "backOrganizations" : "backOrganization") : "backPersonalPool";
  return (
    <>
      <Link
        className="back-link compute-back-link"
        to={showAll ? backPath : "/compute"}
        onFocus={revealFocusedComputeControl}
        state={showAll ? {
          directorySearch: companyId && !lostCompany ? directorySearch : undefined,
          connectedPoolOrigin,
        } : undefined}
      >
        ← {t(showAll ? backLabel : "backCompute")}
      </Link>
      <Heading title={t("computers")} titleRef={title}>
        {t(showAll ? (companyId ? "allOrganizationComputers" : "allPersonalComputers") : "onlineOnly")}
      </Heading>
      <ErrorBox error={visibleError} retry={state.reload} retryRef={retry} />
      {(!state.error && (outsidePages || !data)) ? (
        <Loading />
      ) : (
        data && !outsidePages && (
          <>
            <div ref={list} className="connected-computers" aria-busy={state.loading} onFocus={revealFocusedComputeControl}
              onPointerDownCapture={holdRowLink}>
              {data.data.length > 0 ? (
                <section className="connected-computer-group" aria-label={t("computers")}>
                  <ul>
                    {data.data.map((computer, index) => {
                      const hidden = held && current?.displaced?.id !== computer.id && !current?.data.some(row => row.id === computer.id);
                      const { status } = computerAvailability(computer);
                      return <ComputerInventoryRow key={computer.id} computer={computer} host={computer} hidden={hidden}
                        rowRef={index === 0 ? firstRow : undefined} online={status === "online"}
                        status={t(status === "offline" ? "connectionOffline" : status)}
                        piEquivalent={computer.pi_equivalent}
                        to={{ pathname: `/compute/computers/${encodeURIComponent(computer.id)}`, search: params.toString() }}
                        state={navigationState}
                        pool={<Link className="connected-pool-link" data-computer-control="pool" to={backPath} state={navigationState}>{label}</Link>}
                      />;
                    })}
                  </ul>
                </section>
              ) : (
                <Empty
                  icon="computer"
                  title={t(showAll ? (companyId ? "noOrganizationComputers" : "noPersonalComputers") : "noComputers")}
                >
                  {!showAll && t("noComputersLead")}
                </Empty>
              )}
              {(!data.pageStale || !state.error) && <Pagination page={page} pages={totalPages}
                onPageChange={data.pageStale ? null : updatePage}
                range={data.pageStale ? t("loading") : <>{t("page")} {page.toLocaleString(locale)} {t("of")} {totalPages.toLocaleString(locale)}</>}
                labels={{ navigation: t("page"), previous: t("previous"), next: t("next"), page: t("page") }}
                formatNumber={(value) => value.toLocaleString(locale)}
                className="pagination connected-pagination" buttonClassName="button secondary compact"
                navRef={pagination} currentRef={currentPageButton}
              />}
            </div>
          </>
        )
      )}
    </>
  );
}
