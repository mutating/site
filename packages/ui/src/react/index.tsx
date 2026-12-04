import {
  createContext, useContext, useEffect, useId, useImperativeHandle, useRef, useState, useSyncExternalStore,
  type ComponentPropsWithRef, type ComponentPropsWithoutRef, type CSSProperties, type DOMAttributes, type ReactNode, type Ref,
} from "react";
import { mountBrand, type BrandOptions } from "../brand";
import { mountDropdown } from "../dropdown";
import type { HeaderConfig, HeaderItem, HeaderMenuItem, HeaderLanguage, HeaderLink } from "../header-config";
import { GITHUB_PATH } from "../icons";
export type { HeaderConfig, HeaderItem, HeaderMenuItem, HeaderBrand, HeaderLanguage, HeaderLink, LanguageOption } from "../header-config";
import { mountHeaderLayout, mountLanguageSwitcher, mountMobileMenu } from "../header";
import { createThemeController, mountThemeToggle, type Theme, type ThemeController, type ThemeOptions } from "../theme";
export { WidgetLayout, type WidgetLayoutProps } from "./widget-layout";
export { Pagination, type PaginationLabels, type PaginationProps } from "./pagination";

const classes = (...values: (string | undefined)[]) => values.filter(Boolean).join(" ");

export interface ButtonProps extends ComponentPropsWithoutRef<"button"> {
  variant?: "primary" | "secondary" | "dark";
  size?: "default" | "compact";
}
export function Button({ variant = "primary", size = "default", className, type = "button", ...props }: ButtonProps) {
  return <button {...props} type={type} className={classes("tmc-button", `tmc-button--${variant}`, size === "compact" ? "tmc-button--compact" : undefined, className)} />;
}

export type SquareButtonProps = { children: ReactNode; "aria-label": string } & (
  | (ComponentPropsWithRef<"a"> & { href: string })
  | (ComponentPropsWithRef<"button"> & { href?: never })
);

/** An independent control; the consumer supplies its entire content. */
export function SquareButton({ className, children, ...props }: SquareButtonProps) {
  const classNames = classes("tmc-square-button", className);
  return props.href !== undefined
    ? <a {...props} rel={props.rel ?? (props.target === "_blank" ? "noopener noreferrer" : undefined)} className={classNames}>{children}</a>
    : <button {...props} type={props.type ?? "button"} className={classNames}>{children}</button>;
}

export type DropdownTriggerProps = ComponentPropsWithoutRef<"button"> & {
  "aria-label": string;
  "data-tmc-dropdown-trigger": "";
};
export interface DropdownProps {
  label: string;
  trigger: (attributes: DropdownTriggerProps) => ReactNode;
  /** Optional free-form content above the items. The library leaves its layout and styles to the consumer. */
  header?: ReactNode;
  children: ReactNode;
  className?: string;
}

/** The mobile menu's disclosure controller and panel, available at every width. */
export function Dropdown({ label, trigger, header, children, className }: DropdownProps) {
  const ref = useRef<HTMLDivElement>(null);
  const id = useId();
  const [open, setOpen] = useState(false);
  useEffect(() => mountDropdown(ref.current!, {
    delegateLinks: true, closeOnFocusLeave: true, keyboardNavigation: true, onOpenChange: setOpen,
  }), []);
  return <div ref={ref} className={classes("tmc-dropdown", className)}>
    {trigger({ "aria-label": label, "aria-expanded": open, "aria-controls": id, "aria-haspopup": "menu", "data-tmc-dropdown-trigger": "" })}
    <div id={id} role="menu" aria-label={label} className="tmc-dropdown-panel" data-tmc-dropdown-panel="" hidden={!open}>
      {header ? <div className="tmc-dropdown-header" data-tmc-dropdown-header="">{header}</div> : null}
      {children}
    </div>
  </div>;
}

export interface BrandProps extends Omit<ComponentPropsWithoutRef<"a">, keyof DOMAttributes<HTMLAnchorElement>>, DOMAttributes<HTMLElement> {
  href: string;
  animation?: BrandOptions;
}
export function Brand({ href, animation, className, "aria-label": label = "The Mutating Company", ...props }: BrandProps) {
  const ref = useRef<HTMLElement>(null);
  const { expandWordmark, expandOnFocus, fitWordmarkToHeader, reactiveGaze, scrollTone, blinkIntervalMs, activation } = animation ?? {};
  useEffect(() => mountBrand(ref.current!, { expandWordmark, expandOnFocus, fitWordmarkToHeader, reactiveGaze, scrollTone, blinkIntervalMs, activation }), [expandWordmark, expandOnFocus, fitWordmarkToHeader, reactiveGaze, scrollTone, blinkIntervalMs, activation]);
  const content = <>
      <span className="tmc-brand__mark tmc-brand__mark--eye" aria-hidden="true">
        <span className="tmc-eye"><span className="tmc-eye__clip">
          <span className="tmc-eye__outline" /><span className="tmc-eye__surface" /><span className="tmc-eye__pupil" />
        </span></span>
      </span>
      <span className="tmc-brand__wordmark-stage" data-can-expand={fitWordmarkToHeader ? "false" : "true"} data-fit-to-header={fitWordmarkToHeader ? "true" : undefined} aria-hidden="true">
        <span className="tmc-brand__wordmark">
          <span className="tmc-brand__word-part tmc-brand__word-part--t"><span className="tmc-brand__word-anchor">T</span><span className="tmc-brand__word-reveal" data-text="he">he</span></span>
          <span className="tmc-brand__word-part tmc-brand__word-part--m"><span className="tmc-brand__word-anchor">M</span><span className="tmc-brand__word-reveal" data-text="utating">utating</span></span>
          <span className="tmc-brand__word-part"><span className="tmc-brand__word-anchor">C</span><span className="tmc-brand__word-reveal" data-text="ompany">ompany</span></span>
        </span>
      </span>
  </>;
  return activation === "reload-home"
    ? <div {...props} ref={ref as Ref<HTMLDivElement>} role="link" tabIndex={0} data-home-url={href} aria-label={label} className={classes("tmc-brand", className)}>{content}</div>
    : <a {...props} ref={ref as Ref<HTMLAnchorElement>} href={href} tabIndex={props.tabIndex ?? (expandOnFocus ? 0 : undefined)} aria-label={label} className={classes("tmc-brand", className)}>{content}</a>;
}

const ThemeContext = createContext<{ controller: ThemeController | null; initialTheme: Theme } | undefined>(undefined);
export interface ThemeProviderProps extends ThemeOptions { children: ReactNode }
export function ThemeProvider({ children, root, storageKey, cookieDomain, initialTheme, syncAcrossTabs, preferenceSource }: ThemeProviderProps) {
  const [controller, setController] = useState<ThemeController | null>(null);
  useEffect(() => {
    const next = createThemeController({ root, storageKey, cookieDomain, initialTheme, syncAcrossTabs, preferenceSource });
    setController(next);
    return next.destroy;
  }, [root, storageKey, cookieDomain, initialTheme, syncAcrossTabs, preferenceSource]);
  return <ThemeContext.Provider value={{ controller, initialTheme: initialTheme ?? "dark" }}>{children}</ThemeContext.Provider>;
}
const noopSubscribe = () => () => {};
export function useTheme() {
  const context = useContext(ThemeContext);
  if (context === undefined) throw new Error("useTheme and ThemeToggle require a ThemeProvider.");
  const { controller, initialTheme } = context;
  const serverTheme = () => initialTheme;
  const theme = useSyncExternalStore(
    controller?.subscribe ?? noopSubscribe,
    controller?.getTheme ?? serverTheme,
    serverTheme,
  );
  return { theme, controller };
}

/** aria-label should describe the fixed action, e.g. “Toggle color theme”. */
export function ThemeToggle({ className, type = "button", ...props }: ComponentPropsWithoutRef<"button">) {
  const ref = useRef<HTMLButtonElement>(null);
  const { theme, controller } = useTheme();
  useEffect(() => {
    if (controller) return mountThemeToggle(ref.current!, controller);
  }, [controller]);
  return (
    <button {...props} ref={ref} type={type} aria-label={props["aria-label"] ?? "Toggle color theme"} aria-pressed={theme === "dark"} className={classes("tmc-theme-toggle", className)}>
      <span className="tmc-theme-toggle__track" aria-hidden="true">
        <span className="tmc-theme-toggle__sun"><span className="tmc-theme-toggle__sun-core" /><span className="tmc-theme-toggle__sun-rays" /><span className="tmc-theme-toggle__sun-rays tmc-theme-toggle__sun-rays--diagonal" /></span>
        <span className="tmc-theme-toggle__moon" /><span className="tmc-theme-toggle__thumb" />
      </span>
    </button>
  );
}

export interface LanguageSwitcherProps extends HeaderLanguage {
  variant?: "standalone" | "desktop" | "mobile";
  /** Handle ordinary selections in place; modified clicks retain native link behavior. */
  onSelect?: (code: string) => void;
}
export function LanguageSwitcher({ current, options, label, groupLabel, variant = "standalone", storageKey, supportedCodes = [], onSelect }: LanguageSwitcherProps) {
  const ref = useRef<HTMLDetailsElement>(null);
  // Option changes can replace DOM nodes, so remount their listeners too.
  const signature = JSON.stringify(options.map(option => option.code));
  useEffect(() => mountLanguageSwitcher(ref.current!, storageKey), [storageKey, variant, signature, current]);
  const width = Math.max(48, 24 + Math.max(current.length, ...options.map((option) => option.code.length), ...supportedCodes.map(code => code.length)) * 7);
  return (
    <details ref={ref} className={`tmc-language-switcher tmc-language-switcher--${variant}`} style={{ "--tmc-language-switcher-desktop-width": `${width}px` } as CSSProperties}>
      <summary aria-label={label}><span>{current.toUpperCase()}</span></summary>
      <div className="tmc-language-switcher__list" role="group" aria-label={groupLabel}>
        {options.filter((option) => option.code !== current).map((option) => (
          <a key={option.code} className="tmc-language-switcher__option" href={option.href} lang={option.code} hrefLang={option.code} data-language-option={option.code} onClick={onSelect ? (event) => {
            if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            // The selected link disappears on render. Return focus to a visible control.
            const menu = ref.current!.closest<HTMLDetailsElement>(".tmc-mobile-menu");
            (menu ?? ref.current)!.querySelector<HTMLElement>(":scope > summary")?.focus();
            onSelect(option.code);
          } : undefined}>{option.label ?? option.code.toUpperCase()}</a>
        ))}
      </div>
    </details>
  );
}

export interface LanguageToggleProps extends ComponentPropsWithoutRef<"button"> {
  current: string;
}
/** A direct language action for applications that change language without navigating. */
export function LanguageToggle({ current, className, type = "button", ...props }: LanguageToggleProps) {
  return <button {...props} type={type} className={classes("tmc-language-toggle", className)}>{current.toUpperCase()}</button>;
}

export interface HeaderProps extends HeaderConfig {
  /** A trailing control, separate on desktop and part of the mobile header surface. */
  adjacent?: ReactNode;
  /** Omit children to keep the platform icon; any explicit ReactNode replaces it. */
  adjacentLink?: HeaderLink & { children?: ReactNode };
  className?: string;
  ref?: Ref<HTMLElement>;
  /** Additional controls before language and theme; visible at every viewport width. */
  actions?: ReactNode;
  onLanguageChange?: (code: string) => void;
  /** Supply a router Link while keeping the library's link content and attributes. */
  renderLink?: (item: HeaderItem, attributes: ComponentPropsWithoutRef<"a">, children: ReactNode) => ReactNode;
}

function NavMenuItems({ item, renderLink }: { item: HeaderItem; renderLink?: HeaderProps["renderLink"] }) {
  return <>{(item.children ?? []).map((child) => {
    const childItem: HeaderItem = { ...child, id: child.id ?? child.href };
    const attributes: ComponentPropsWithoutRef<"a"> = {
      href: child.href,
      className: "tmc-nav-menu__item",
      "aria-current": child.active ? "page" : undefined,
      target: child.target,
      rel: child.rel ?? (child.target === "_blank" ? "noopener noreferrer" : undefined),
    };
    const content = (
      <>
        <span className="tmc-nav-menu__copy">
          <strong>
            {child.label}
            {child.badge && <>{' '}<span className="tmc-nav-menu__badge">{child.badge}</span></>}
          </strong>
          {child.description && <small>{child.description}</small>}
        </span>
        <svg className="tmc-nav-menu__arrow" viewBox="0 0 16 16" aria-hidden="true">
          <path d="M3 8h10M9 4l4 4-4 4" />
        </svg>
      </>
    );
    return renderLink
      ? <span key={childItem.id} className="tmc-nav-menu__entry">{renderLink(childItem, attributes, content)}</span>
      : <a key={childItem.id} {...attributes}>{content}</a>;
  })}</>;
}

function NavMenu({ item, renderLink, mobile = false }: { item: HeaderItem; renderLink?: HeaderProps["renderLink"]; mobile?: boolean }) {
  const ref = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    if (mobile || !ref.current) return;
    return mountDropdown(ref.current, {
      closeOnSelection: true,
      closeOnFocusLeave: true,
      stopEscapePropagation: true,
    });
  }, [mobile]);
  if (mobile) {
    return (
      <div className="tmc-nav-menu tmc-nav-menu--expanded" role="group" aria-label={item.label}>
        <div className="tmc-nav-menu__label">{item.label}</div>
        <div className="tmc-nav-menu__panel"><NavMenuItems item={item} renderLink={renderLink} /></div>
      </div>
    );
  }
  return (
    <details ref={ref} className="tmc-nav-menu">
      <summary className="tmc-nav-menu__trigger" aria-haspopup="true">
        {item.label}
        <svg className="tmc-nav-menu__chevron" viewBox="0 0 10 6" aria-hidden="true"><path d="M1 1l4 4 4-4" /></svg>
      </summary>
      <div className="tmc-nav-menu__panel" data-tmc-dropdown-panel="">
        <NavMenuItems item={item} renderLink={renderLink} />
      </div>
    </details>
  );
}

function MenuLink({ item, renderLink, mobile = false }: { item: HeaderItem; renderLink?: HeaderProps["renderLink"]; mobile?: boolean }) {
  if (item.children?.length) return <NavMenu item={item} renderLink={renderLink} mobile={mobile} />;
  const attributes: ComponentPropsWithoutRef<"a"> = {
    href: item.href,
    className: item.icon ? "tmc-source-link" : undefined,
    "aria-current": item.active ? "page" : undefined,
    target: item.target,
    rel: item.rel ?? (item.target === "_blank" ? "noopener noreferrer" : undefined),
  };
  const children = item.icon === "github" ? <><span>{item.label}</span><svg className="tmc-source-link__icon" viewBox="0 0 16 16" aria-hidden="true"><path d={GITHUB_PATH} /></svg></> : item.label;
  return renderLink ? renderLink(item, attributes, children) : <a {...attributes}>{children}</a>;
}

export function Header({
  items = [], brand = { href: "/" }, language, themeLabel = "Toggle color theme", showThemeToggle = true,
  navigationLabel = "Navigation", mobileNavigationLabel = navigationLabel,
  menuLabel = "Open navigation menu", menuText = "Menu", adjacentLink, adjacent, className, renderLink, actions, ref, onLanguageChange,
  inheritTypography = false,
}: HeaderProps) {
  const headerRef = useRef<HTMLElement>(null);
  useImperativeHandle(ref, () => headerRef.current!, []);
  useEffect(() => mountHeaderLayout(headerRef.current!), []);
  const menuRef = useRef<HTMLDetailsElement>(null);
  const hasMenu = items.length > 0;
  const itemsSignature = JSON.stringify(items);
  useEffect(() => {
    if (menuRef.current) return mountMobileMenu(menuRef.current, { delegateLinks: true });
  }, [hasMenu, itemsSignature, language?.current]);
  const links = items.map((item) => <MenuLink key={item.id} item={item} renderLink={renderLink} />);
  const mobileLinks = items.map((item) => <MenuLink key={item.id} item={item} renderLink={renderLink} mobile />);
  return (
    <header ref={headerRef} className={classes("tmc-header-shell", className)} data-tmc-inherit-typography={inheritTypography ? "" : undefined}>
      <div className="tmc-header">
        <Brand href={brand.href} aria-label={brand.label} animation={brand.animation} />
        {items.length > 0 && <nav className="tmc-nav" aria-label={navigationLabel}>{links}</nav>}
        <div className="tmc-header-actions">
          {actions}
          {language && <LanguageSwitcher {...language} variant={hasMenu ? "desktop" : "standalone"} onSelect={onLanguageChange} />}
          {showThemeToggle && <ThemeToggle aria-label={themeLabel} />}
          {hasMenu && <details ref={menuRef} className="tmc-mobile-menu">
            <summary aria-label={menuLabel}>
              <span className="tmc-mobile-menu__label">{menuText}</span>
              <svg className="tmc-mobile-menu__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16" /></svg>
            </summary>
            <nav aria-label={mobileNavigationLabel}>
              {language && <div className="tmc-mobile-menu__language"><LanguageSwitcher {...language} variant="mobile" onSelect={onLanguageChange} /></div>}
              {items.length > 0 && <div className="tmc-mobile-menu__links">{mobileLinks}</div>}
            </nav>
          </details>}
        </div>
      </div>
      {adjacent}
      {adjacentLink && <SquareButton className="tmc-platform-link" href={adjacentLink.href} aria-label={adjacentLink.label}>
        {adjacentLink.children === undefined ? <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M16 4.5h1.5a2.5 2.5 0 0 1 2.5 2.5v10a2.5 2.5 0 0 1-2.5 2.5H16" /><path d="M4 12h12M11.5 7.5 16 12l-4.5 4.5" />
        </svg> : adjacentLink.children}
      </SquareButton>}
    </header>
  );
}
