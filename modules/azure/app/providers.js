"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { DEFAULT_LOCALE, translate } from "@/lib/i18n";

const I18nContext = createContext(null);
const ThemeContext = createContext(null);
const ToastContext = createContext(null);

export function useI18n() {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error("useI18n must be used inside Providers");
  return ctx;
}

export function useTheme() {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used inside Providers");
  return ctx;
}

export function useToast() {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("useToast must be used inside Providers");
  return ctx;
}

function setCookie(name, value) {
  document.cookie = `${name}=${encodeURIComponent(value)}; path=/; max-age=31536000; samesite=lax`;
}

function ToastIcon({ tone }) {
  const paths = {
    success: <path d="M4 8.5 6.5 11 12 5" />,
    error: <path d="M5 5l6 6m0-6-6 6" />,
    warning: <path d="M8 5v4m0 2.5v.5" />,
    info: <path d="M8 7v4m0-4.5V6" />,
  };
  return (
    <svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round">
      {paths[tone] || paths.info}
    </svg>
  );
}

export function Providers({ initialLocale = DEFAULT_LOCALE, initialTheme = "dark", children }) {
  const [locale, setLocaleState] = useState(initialLocale);
  const [theme, setThemeState] = useState(initialTheme);
  const [toasts, setToasts] = useState([]);
  const counter = useRef(0);

  useEffect(() => {
    document.documentElement.lang = locale;
  }, [locale]);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  // La plataforma envía { type: "sim-theme", theme } cuando el usuario cambia su tema con "aplicar en las áreas".
  useEffect(() => {
    const onMessage = (e) => {
      if (e.origin !== window.location.origin || e.data?.type !== "sim-theme") return;
      const next = e.data.theme === "light" ? "light" : "dark";
      setThemeState(next);
      setCookie("theme", next);
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, []);

  const setLocale = useCallback((next) => {
    setLocaleState(next);
    setCookie("locale", next);
    try {
      localStorage.setItem("azure-sim-locale", next);
    } catch {}
  }, []);

  const setTheme = useCallback((next) => {
    setThemeState(next);
    setCookie("theme", next);
    try {
      localStorage.setItem("azure-sim-theme", next);
    } catch {}
  }, []);

  const t = useCallback((key, vars) => translate(locale, key, vars), [locale]);

  const dismiss = useCallback((id) => {
    setToasts((list) => list.filter((toast) => toast.id !== id));
  }, []);

  const push = useCallback(
    (toast) => {
      counter.current += 1;
      const id = counter.current;
      const item = {
        id,
        title: toast?.title || "",
        message: toast?.message || "",
        tone: toast?.tone || "info",
      };
      setToasts((list) => [...list.slice(-3), item]);
      setTimeout(() => dismiss(id), toast?.duration || 4200);
      return id;
    },
    [dismiss]
  );

  const i18nValue = useMemo(() => ({ locale, setLocale, t }), [locale, setLocale, t]);
  const themeValue = useMemo(() => ({ theme, setTheme }), [theme, setTheme]);
  const toastValue = useMemo(() => ({ push, dismiss }), [push, dismiss]);

  return (
    <I18nContext.Provider value={i18nValue}>
      <ThemeContext.Provider value={themeValue}>
        <ToastContext.Provider value={toastValue}>
          {children}
          <div className="toast-viewport" aria-live="polite">
            {toasts.map((toast) => (
              <div key={toast.id} className={`toast toast-${toast.tone}`} role="status">
                <span className="toast-icon">
                  <ToastIcon tone={toast.tone} />
                </span>
                <div className="toast-body">
                  {toast.title ? <div className="toast-title">{toast.title}</div> : null}
                  {toast.message ? <div className="toast-message">{toast.message}</div> : null}
                </div>
                <button type="button" className="toast-close" onClick={() => dismiss(toast.id)} aria-label="Close">
                  <svg viewBox="0 0 12 12" width="12" height="12" stroke="currentColor" strokeWidth="1.4">
                    <path d="M2 2l8 8M10 2l-8 8" />
                  </svg>
                </button>
              </div>
            ))}
          </div>
        </ToastContext.Provider>
      </ThemeContext.Provider>
    </I18nContext.Provider>
  );
}
