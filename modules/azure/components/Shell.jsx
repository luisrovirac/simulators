"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { AzureLogo, Icon, ServiceIcon } from "./Icon";
import { useI18n, useTheme } from "@/app/providers";
import { useSession } from "./Session";
import { apiFetch } from "@/lib/client";
import { initials, timeAgo } from "@/lib/format";
import { ROLE_KEYS } from "@/lib/roles";
import CloudShell from "./CloudShell";
import CopilotDrawer from "./CopilotDrawer";
import HelpSheetModal from "./HelpSheetModal";

const FAVORITES = [
  { href: "/", icon: "home", key: "nav.home", exact: true },
  { href: "/interview", icon: "sparkle", key: "nav.interview" },
  { href: "/all-services", icon: "grid", key: "nav.allServices" },
  { href: "/subscriptions", icon: "layers", key: "nav.subscriptions" },
  { href: "/resource-groups", icon: "layers3", key: "nav.resourceGroups" },
  { href: "/resources", icon: "box", key: "nav.allResources" },
  { href: "/monitor/alerts", icon: "alertBell", key: "nav.monitor" },
  { href: "/cost/budgets", icon: "money", key: "nav.cost" },
  { href: "/activity-log", icon: "list", key: "nav.activityLog" },
];

const SECONDARY = [
  { href: "/all-services", icon: "grid", key: "nav.allServices" },
  { href: "/users", icon: "users", key: "nav.identity" },
  { href: "/settings", icon: "settings", key: "nav.settings" },
];

const GOVERNANCE = [
  { href: "/policy", icon: "policy", key: "nav.policy" },
  { href: "/advisor", icon: "advisor", key: "nav.advisor" },
  { href: "/defender", icon: "shield", key: "nav.defender" },
  { href: "/cost/analysis", icon: "chart", key: "nav.costAnalysis" },
  { href: "/deployments", icon: "rocket", key: "nav.deployments" },
  { href: "/resource-graph", icon: "graph", key: "nav.resourceGraph" },
];

export default function Shell({ children }) {
  const pathname = usePathname();
  const router = useRouter();
  const { t, locale, setLocale } = useI18n();
  const { theme, setTheme } = useTheme();
  const { user, tenantName } = useSession();

  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [openMenu, setOpenMenu] = useState(null);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState(null);
  const [searchOpen, setSearchOpen] = useState(false);
  const [notifications, setNotifications] = useState([]);
  const [shellOpen, setShellOpen] = useState(false);
  const [copilotOpen, setCopilotOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);

  const searchRef = useRef(null);
  const searchInputRef = useRef(null);
  const headerActionsRef = useRef(null);

  useEffect(() => {
    try {
      setCollapsed(localStorage.getItem("azure-sim-nav-collapsed") === "1");
    } catch {}
  }, []);

  useEffect(() => {
    setMobileOpen(false);
    setOpenMenu(null);
    setSearchOpen(false);
  }, [pathname]);

  useEffect(() => {
    const onOutside = (event) => {
      if (headerActionsRef.current && !headerActionsRef.current.contains(event.target)) setOpenMenu(null);
      if (searchRef.current && !searchRef.current.contains(event.target)) setSearchOpen(false);
    };
    document.addEventListener("mousedown", onOutside);
    return () => document.removeEventListener("mousedown", onOutside);
  }, []);

  useEffect(() => {
    const onKey = (event) => {
      const tag = event.target?.tagName?.toLowerCase();
      const typing = tag === "input" || tag === "textarea" || tag === "select" || event.target?.isContentEditable;
      if (event.key === "/" && !typing) {
        event.preventDefault();
        searchInputRef.current?.focus();
        setSearchOpen(true);
      }
      if (event.key === "Escape") {
        setSearchOpen(false);
        setOpenMenu(null);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  const loadNotifications = useCallback(async () => {
    try {
      const data = await apiFetch("/api/activity?hours=24&limit=8");
      setNotifications(data.items || []);
    } catch {}
  }, []);

  useEffect(() => {
    loadNotifications();
  }, [loadNotifications]);

  useEffect(() => {
    if (query.trim().length < 2) {
      setResults(null);
      return undefined;
    }
    const timer = setTimeout(async () => {
      try {
        const data = await apiFetch(`/api/search?q=${encodeURIComponent(query.trim())}`);
        setResults(data);
      } catch {
        setResults(null);
      }
    }, 220);
    return () => clearTimeout(timer);
  }, [query]);

  const toggleNav = () => {
    if (typeof window !== "undefined" && window.innerWidth <= 900) {
      setMobileOpen((value) => !value);
    } else {
      setCollapsed((value) => {
        const next = !value;
        try {
          localStorage.setItem("azure-sim-nav-collapsed", next ? "1" : "0");
        } catch {}
        return next;
      });
    }
  };

  const isActive = (item) => {
    if (item.exact) return pathname === item.href;
    return pathname === item.href || pathname.startsWith(`${item.href}/`);
  };

  const go = (href) => {
    setSearchOpen(false);
    setQuery("");
    router.push(href);
  };

  // La sesión es de la plataforma (no de esta app): se cierra en la raíz y se
  // navega la ventana superior, porque el simulador vive dentro de un iframe.
  const signOut = async () => {
    try {
      await fetch("/api/auth/logout", { method: "POST", credentials: "same-origin" });
    } catch {}
    try {
      window.top.location.href = "/login";
    } catch {
      window.location.href = "/login";
    }
  };

  const sections = [
    { key: "resources", label: t("search.resources"), items: results?.resources || [] },
    { key: "groups", label: t("search.groups"), items: results?.groups || [] },
    { key: "subscriptions", label: t("search.subscriptions"), items: results?.subscriptions || [] },
    { key: "services", label: t("search.services"), items: results?.services || [] },
    { key: "users", label: t("search.users"), items: results?.users || [] },
  ].filter((section) => section.items.length);

  const roleLabel = ROLE_KEYS[user?.role] ? t(ROLE_KEYS[user.role]) : user?.role;

  return (
    <div className="portal-shell">
      <header className="az-header">
        <div className="header-left">
          <button type="button" className="header-hamburger" onClick={toggleNav} title={collapsed ? t("nav.expand") : t("nav.collapse")}>
            <Icon name="menu" size={19} />
          </button>
          <Link href="/" className="azure-logo" aria-label="Microsoft Azure">
            <AzureLogo />
          </Link>

          <div className="global-search" ref={searchRef}>
            <div className="search-field">
              <Icon name="search" size={14} />
              <input
                ref={searchInputRef}
                value={query}
                onChange={(event) => {
                  setQuery(event.target.value);
                  setSearchOpen(true);
                }}
                onFocus={() => setSearchOpen(true)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    go(`/all-services?q=${encodeURIComponent(query.trim())}`);
                  }
                }}
                placeholder={t("nav.searchPlaceholder")}
                aria-label={t("nav.searchPlaceholder")}
              />
              <kbd>/</kbd>
            </div>

            {searchOpen && query.trim().length >= 2 ? (
              <div className="search-dropdown">
                {sections.length ? (
                  <>
                    {sections.map((section) => (
                      <div key={section.key}>
                        <div className="search-section">{section.label}</div>
                        {section.items.slice(0, 4).map((item) => (
                          <button key={`${section.key}-${item.id}`} type="button" className="search-result" onClick={() => go(item.href)}>
                            {item.icon ? <ServiceIcon name={item.icon} color={item.color} size={26} /> : <Icon name="box" size={16} />}
                            <span className="sr-main">
                              <span className="sr-name">{item.label}</span>
                              {item.sub ? <span className="sr-sub">{item.sub}</span> : null}
                            </span>
                            <Icon name="chevronRight" size={13} />
                          </button>
                        ))}
                      </div>
                    ))}
                    <div className="dropdown-footer">
                      <button type="button" className="link-btn" onClick={() => go(`/all-services?q=${encodeURIComponent(query.trim())}`)}>
                        {t("search.viewAll")}
                      </button>
                    </div>
                  </>
                ) : (
                  <div className="search-empty">{t("search.noResults", { q: query.trim() })}</div>
                )}
              </div>
            ) : null}
          </div>
        </div>

        <div className="header-actions" ref={headerActionsRef}>
          <button type="button" className="copilot-chip" onClick={() => setCopilotOpen(true)}>
            <Icon name="sparkle" size={14} />
            <span>{t("nav.copilot")}</span>
          </button>

          <button type="button" className="header-action" title={t("nav.cloudShell")} onClick={() => setShellOpen(true)}>
            <Icon name="terminal" size={18} />
          </button>

          <div className="menu-anchor">
            <button
              type="button"
              className="header-action"
              title={t("nav.notifications")}
              aria-expanded={openMenu === "notifications"}
              onClick={() => {
                const next = openMenu === "notifications" ? null : "notifications";
                setOpenMenu(next);
                if (next) loadNotifications();
              }}
            >
              <Icon name="bell" size={18} />
              {notifications.length ? <span className="badge-dot">{notifications.length > 9 ? "9+" : notifications.length}</span> : null}
            </button>
            {openMenu === "notifications" ? (
              <div className="dropdown dropdown-wide">
                <div className="dropdown-header">
                  <span>{t("nav.notifications")}</span>
                  <button type="button" className="link-btn" onClick={() => go("/activity-log")}>
                    {t("nav.viewActivityLog")}
                  </button>
                </div>
                <div className="dropdown-scroll">
                  {notifications.length ? (
                    notifications.map((item) => (
                      <button key={item.id} type="button" className="dropdown-item" onClick={() => go("/activity-log")}>
                        <ServiceIcon
                          name={item.status === "Failed" ? "warning" : item.level === "Warning" ? "warning" : "checkCircle"}
                          color={item.status === "Failed" ? "#d13438" : item.level === "Warning" ? "#8a5300" : "#107c10"}
                          size={26}
                        />
                        <span className="di-main">
                          <span className="di-title">{item.operation}</span>
                          <span className="di-sub">
                            {item.resourceName || item.principal || "Azure"} · {timeAgo(item.ts, locale)}
                          </span>
                        </span>
                      </button>
                    ))
                  ) : (
                    <div className="search-empty">{t("nav.noNotifications")}</div>
                  )}
                </div>
                <div className="dropdown-footer">
                  <button type="button" className="link-btn" onClick={() => go("/activity-log")}>
                    {t("act.title")} →
                  </button>
                </div>
              </div>
            ) : null}
          </div>

          <button type="button" className="header-action hide-sm" title={t("nav.help")} onClick={() => setHelpOpen(true)}>
            <Icon name="help" size={18} />
          </button>

          <button type="button" className="header-action hide-sm" title={t("common.settings")} onClick={() => go("/settings")}>
            <Icon name="settings" size={18} />
          </button>

          <button type="button" className="header-action hide-sm" title={t("nav.interview")} onClick={() => go("/interview")}>
            <Icon name="sparkle" size={18} />
          </button>

          <div className="menu-anchor">
            <button
              type="button"
              className="avatar-button"
              title={user?.displayName || t("nav.account")}
              aria-expanded={openMenu === "account"}
              onClick={() => setOpenMenu(openMenu === "account" ? null : "account")}
            >
              {initials(user?.displayName)}
            </button>
            {openMenu === "account" ? (
              <div className="dropdown">
                <div className="account-name">
                  <span className="account-avatar">{initials(user?.displayName)}</span>
                  <span style={{ minWidth: 0 }}>
                    <div className="an-name">{user?.displayName}</div>
                    <div className="an-mail">{user?.email}</div>
                  </span>
                </div>
                <div className="account-role">
                  {tenantName} · {roleLabel}
                </div>
                <div className="menu-row">
                  <span>{t("common.language")}</span>
                  <span className="segmented">
                    <button type="button" className={locale === "es" ? "active" : ""} onClick={() => setLocale("es")}>
                      ES
                    </button>
                    <button type="button" className={locale === "en" ? "active" : ""} onClick={() => setLocale("en")}>
                      EN
                    </button>
                  </span>
                </div>
                <div className="menu-row">
                  <span>{t("common.theme")}</span>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
                  >
                    <Icon name={theme === "dark" ? "sun" : "moon"} size={13} />
                    {theme === "dark" ? t("common.light") : t("common.dark")}
                  </button>
                </div>
                <div className="dropdown-separator" />
                <button type="button" className="dropdown-item" onClick={() => go("/interview")}>
                  <Icon name="sparkle" size={16} />
                  {t("nav.interview")}
                </button>
                <button type="button" className="dropdown-item" onClick={() => go("/settings")}>
                  <Icon name="settings" size={16} />
                  {t("common.settings")}
                </button>
                <button type="button" className="dropdown-item" onClick={() => go("/users")}>
                  <Icon name="users" size={16} />
                  {t("nav.identity")}
                </button>
                <div className="dropdown-separator" />
                <button type="button" className="dropdown-item" onClick={signOut}>
                  <Icon name="logout" size={16} />
                  {t("common.signOut")}
                </button>
              </div>
            ) : null}
          </div>
        </div>
      </header>

      {mobileOpen ? <div className="mobile-overlay" onClick={() => setMobileOpen(false)} /> : null}

      <div className="portal-body">
        <aside className={`sidebar ${collapsed ? "collapsed" : ""} ${mobileOpen ? "mobile-open" : ""}`}>
          <Link href="/create" className="sidebar-create" title={t("nav.createResource")}>
            <Icon name="plusCircle" size={17} />
            <span className="nav-label">{t("nav.createResource")}</span>
          </Link>

          <div className="sidebar-section-title">
            <span>{t("nav.favorites")}</span>
            <Icon name="star" size={12} />
          </div>
          {FAVORITES.map((item) => (
            <Link key={item.key} href={item.href} className={`nav-item ${isActive(item) ? "active" : ""}`} title={t(item.key)}>
              <span className="nav-icon">
                <Icon name={item.icon} size={16} />
              </span>
              <span className="nav-label">{t(item.key)}</span>
            </Link>
          ))}

          <div className="sidebar-divider" />

          <div className="sidebar-section-title">
            <span>{t("nav.governance")}</span>
          </div>
          {GOVERNANCE.map((item) => (
            <Link key={item.key} href={item.href} className={`nav-item ${isActive(item) ? "active" : ""}`} title={t(item.key)}>
              <span className="nav-icon">
                <Icon name={item.icon} size={16} />
              </span>
              <span className="nav-label">{t(item.key)}</span>
            </Link>
          ))}

          <div className="sidebar-divider" />

          <div className="sidebar-section-title">
            <span>{t("nav.allServices")}</span>
          </div>
          {SECONDARY.map((item) => (
            <Link key={item.key} href={item.href} className={`nav-item ${isActive(item) ? "active" : ""}`} title={t(item.key)}>
              <span className="nav-icon">
                <Icon name={item.icon} size={16} />
              </span>
              <span className="nav-label">{t(item.key)}</span>
            </Link>
          ))}

          <div className="sidebar-foot">
            <div style={{ marginBottom: 6 }}>
              <span className="badge badge-info" style={{ fontSize: 10 }}>
                {t("set.demoBadge")}
              </span>
            </div>
            {t("set.localOnly")}
          </div>
        </aside>

        <div className={`main-area ${collapsed ? "collapsed" : ""}`}>{children}</div>
      </div>

      <CloudShell open={shellOpen} onClose={() => setShellOpen(false)} />
      <CopilotDrawer
        open={copilotOpen}
        onClose={() => setCopilotOpen(false)}
        onOpenCloudShell={() => setShellOpen(true)}
      />
      <HelpSheetModal open={helpOpen} onClose={() => setHelpOpen(false)} />
    </div>
  );
}
