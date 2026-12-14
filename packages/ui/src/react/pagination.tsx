import type { ReactNode, Ref } from "react";

export interface PaginationLabels {
  navigation: string;
  previous: string;
  next: string;
  page: string;
}

export interface PaginationProps {
  page: number;
  pages: number;
  /** Pass null to pause navigation without losing focus while the page count is refreshed. */
  onPageChange: ((page: number) => void) | null;
  labels: PaginationLabels;
  /** Pre-formatted range, e.g. "1–10 of 12". Omit to hide the range. */
  range?: ReactNode;
  /** Maximum number of numbered buttons; the window follows the current page. */
  windowSize?: number;
  formatNumber?: (value: number) => string;
  className?: string;
  buttonClassName?: string;
  navRef?: Ref<HTMLElement>;
  currentRef?: Ref<HTMLButtonElement>;
}

const DEFAULT_CLASS = "tmc-pagination-bar";
const DEFAULT_BUTTON_CLASS = "tmc-button tmc-button--secondary tmc-button--compact";

/**
 * Numbered pagination bar with an optional range label.
 *
 * The markup is intentionally unstyled by default: consumers may pass their
 * own `className`/`buttonClassName` to reuse an application's existing skin.
 */
export function Pagination({
  page,
  pages,
  onPageChange,
  labels,
  range,
  windowSize = 5,
  formatNumber = String,
  className = DEFAULT_CLASS,
  buttonClassName = DEFAULT_BUTTON_CLASS,
  navRef,
  currentRef,
}: PaginationProps) {
  const total = Math.max(1, Math.trunc(pages));
  // Keep an out-of-range page unselected, matching the markup this adapter replaced.
  const current = Math.max(1, Math.trunc(page));
  const size = Math.max(1, Math.trunc(windowSize));
  const first = Math.min(Math.max(1, current - Math.floor(size / 2)), Math.max(1, total - size + 1));
  const numbers = Array.from({ length: Math.min(total, size) }, (_, index) => first + index);
  const buttonProps = (value: number) => ({
    type: "button" as const,
    className: buttonClassName,
    "aria-disabled": onPageChange ? undefined : true,
    onClick: () => onPageChange?.(value),
  });
  return <nav ref={navRef} className={className} aria-label={labels.navigation}>
    {range !== undefined && <span aria-live="polite">{range}</span>}
    <div>
      <button {...buttonProps(current - 1)} aria-label={labels.previous} disabled={current <= 1}>‹</button>
      {numbers.map((value) => (
        <button
          key={value}
          {...buttonProps(value)}
          aria-label={`${labels.page} ${formatNumber(value)}`}
          aria-current={current === value ? "page" : undefined}
          ref={current === value ? currentRef : undefined}
        >
          {formatNumber(value)}
        </button>
      ))}
      <button {...buttonProps(current + 1)} aria-label={labels.next} disabled={current >= total}>›</button>
    </div>
  </nav>;
}
