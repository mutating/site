import { useLayoutEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { OrganizationRowContent } from "../components/OrganizationRowContent";
import { ErrorBox, Heading, Loading } from "../components/UI";
import { request } from "../lib/api";
import { organizationPoolLabels, poolPath, revealFocusedComputeControl, useComputeCompanies, useReloadOnComputerPoolChange } from "../lib/compute";
import { useI18n } from "../lib/i18n";
import { organizationImagePath } from "../lib/organizationImages";
import { organizationEntries } from "../lib/organizations";
import { useSession } from "../lib/session";
import type { Computer } from "../lib/types";
import { useData, useRefreshWhileVisible } from "../lib/useData";

export function ComputePools() {
  const userId = useSession().user!.id;
  const { t } = useI18n();
  const catalog = useRef<HTMLElement>(null);
  const personalLink = useRef<HTMLAnchorElement>(null);
  const previouslyFocused = useRef<HTMLElement | null>(null);
  const companies = useComputeCompanies(userId, () => {
    const focused = document.activeElement;
    previouslyFocused.current = focused instanceof HTMLElement && catalog.current?.contains(focused) ? focused : null;
  });
  useLayoutEffect(() => {
    const previous = previouslyFocused.current;
    previouslyFocused.current = null;
    if (previous && !previous.isConnected && document.activeElement === document.body) {
      personalLink.current?.focus();
    }
  }, [companies.data]);
  const personal = useData(async (signal) => {
    const result = await request<Computer[]>(`computers?user_id=${encodeURIComponent(userId)}&limit=1`, { signal });
    return result.total ?? result.data.length;
  }, userId, true, { retainError: true });
  useRefreshWhileVisible(personal.reload);
  useReloadOnComputerPoolChange(userId, ({ forgotten }) => {
    if (forgotten) personal.update(null);
    personal.reload();
  }, null);
  useReloadOnComputerPoolChange(userId, companies.reload);
  const availableCompanies = companies.data ?? [];
  const personalName = t("personalPool");
  const names = organizationPoolLabels(availableCompanies, personalName, t("organizationType"));
  const entries = organizationEntries(availableCompanies, [], userId);
  return (
    <>
      <Link className="back-link compute-back-link" to="/compute" onFocus={revealFocusedComputeControl}>← {t("backCompute")}</Link>
      <Heading title={t("computePools")}>{t("computePoolsLead")}</Heading>
      <ErrorBox error={personal.error} retry={personal.reload} />
      <ErrorBox error={companies.error} retry={companies.reload} />
      <section ref={catalog} className="organization-list compute-pool-list" aria-label={t("computePools")} aria-busy={companies.loading || personal.loading} onFocus={revealFocusedComputeControl}>
        <article className="organization-row" aria-label={personalName}>
          <Link ref={personalLink} className="organization-row-link" to={poolPath(null)} aria-label={`${t("openPool")} ${personalName}`}>
            <OrganizationRowContent
              name={personalName}
              subtitle={t("personalWorkspace")}
              role={t("personalPoolRole")}
              computerCount={personal.error ? null : personal.data}
            />
          </Link>
        </article>
        {entries.map((entry) => entry.kind === "company" && (
          <article className="organization-row" key={entry.id} aria-label={names.get(entry.id)}>
            <Link className="organization-row-link" to={poolPath(entry.id)} aria-label={`${t("openPool")} ${names.get(entry.id)}`}>
              <OrganizationRowContent
                name={entry.name}
                subtitle={t("sharedWorkspace")}
                role={t(entry.company.my_role)}
                avatarPath={organizationImagePath(entry.company, "avatar")}
                memberCount={entry.company.member_count}
                computerCount={companies.loading || companies.error ? null : entry.computerCount}
              />
            </Link>
          </article>
        ))}
      </section>
      {companies.loading && !companies.data && <Loading />}
    </>
  );
}
