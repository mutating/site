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
  onPageChange: (page: number) => void;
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
  return <nav ref={navRef} className={className} aria-label={labels.navigation}>
    {range !== undefined && <span aria-live="polite">{range}</span>}
    <div>
      <button type="button" className={buttonClassName} aria-label={labels.previous}
        disabled={current <= 1} onClick={() => onPageChange(current - 1)}>‹</button>
      {numbers.map((value) => (
        <button
          key={value}
          type="button"
          className={buttonClassName}
          aria-label={`${labels.page} ${formatNumber(value)}`}
          aria-current={current === value ? "page" : undefined}
          ref={current === value ? currentRef : undefined}
          onClick={() => onPageChange(value)}
        >
          {formatNumber(value)}
        </button>
      ))}
      <button type="button" className={buttonClassName} aria-label={labels.next}
        disabled={current >= total} onClick={() => onPageChange(current + 1)}>›</button>
    </div>
  </nav>;
}
