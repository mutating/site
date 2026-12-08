import type { ReactNode, Ref } from "react";
import { Link, type To } from "react-router-dom";
import { computerHostLabel, type ConnectedPoolOrigin } from "../lib/compute";
import { useI18n } from "../lib/i18n";
import type { Computer, ComputerHost } from "../lib/types";
import { Icon } from "./UI";

export function ComputerInventoryRow({ computer, host, to, state, pool, piEquivalent, status, online, action, hidden, rowRef }: {
  computer: Pick<Computer, "id" | "name">;
  host: ComputerHost | undefined;
  to: To;
  state?: { connectedPoolOrigin: ConnectedPoolOrigin };
  pool: ReactNode;
  piEquivalent: number | null | undefined;
  status: string;
  online: boolean;
  action?: ReactNode;
  hidden?: boolean;
  rowRef?: Ref<HTMLLIElement>;
}) {
  const { t, locale } = useI18n();
  const name = computer.name || computer.id.slice(0, 8);
  const hostLabel = host ? computerHostLabel(host) : "";
  const pi = piEquivalent == null ? null : new Intl.NumberFormat(locale, {
    maximumSignificantDigits: 3,
    notation: piEquivalent > 0 && (piEquivalent < 0.01 || piEquivalent >= 10_000) ? "scientific" : "standard",
  }).format(piEquivalent);
  return (
    <li ref={rowRef} className="connected-computer-row" data-computer-id={computer.id} tabIndex={-1}
      aria-hidden={hidden || undefined} style={hidden ? { visibility: "hidden" } : undefined}>
      <div className="connected-computer-name">
        <Icon name="computer" size={17} />
        <div>
          <strong><Link className="connected-computer-link" data-computer-control="details" to={to} state={state}>
            {name}
          </Link></strong>
          {hostLabel && <small>{hostLabel}</small>}
        </div>
      </div>
      <div className="connected-computer-pool" role="group" aria-label={t("currentPool")}>{pool}</div>
      <div className="connected-computer-pi" role="group" aria-label={t("piEquivalent")} title={t("piEquivalent")}>
        {pi === null ? "—" : <>{pi} × Pi</>}
      </div>
      <span className="status-badge">
        <span className={online ? "signal-dot" : "signal-dot inactive"} /> {status}
      </span>
      {action}
    </li>
  );
}
