"use client";

import { useCallback, useEffect, useRef, useState } from "react";

// basePath del módulo dentro de la plataforma (next.config.mjs). next/link y
// router.push lo añaden solos; fetch() no, así que se antepone aquí.
export const BASE_PATH = "/azure";

export function withBasePath(path) {
  if (typeof path === "string" && path.startsWith("/api/")) return `${BASE_PATH}${path}`;
  return path;
}

export async function apiFetch(path, options = {}) {
  const res = await fetch(withBasePath(path), {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  let data = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }
  if (!res.ok) {
    const err = new Error(data?.error || "generic");
    err.status = res.status;
    err.code = data?.error || "generic";
    err.details = data?.details || null;
    throw err;
  }
  return data;
}

export function useApi(url, { enabled = true } = {}) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [tick, setTick] = useState(0);
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  useEffect(() => {
    if (!enabled || !url) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    apiFetch(url)
      .then((result) => {
        if (!cancelled) {
          setData(result);
          setError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [url, enabled, tick]);

  const reload = useCallback(() => setTick((n) => n + 1), []);

  return { data, loading, error, reload, setData };
}

export function downloadFile(filename, content, mime = "text/plain;charset=utf-8") {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
}

export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

export function errorText(t, err, locale) {
  const detail = err?.details?.message;
  if (detail && typeof detail === "object") {
    const lang = locale || (typeof document !== "undefined" ? document.documentElement.lang : "es");
    return detail[lang === "en" ? "en" : "es"] || detail.es;
  }
  const map = {
    locked: "errors.locked",
    policy_denied: "errors.policyDenied",
    forbidden: "errors.forbidden",
    unauthorized: "errors.unauthorized",
    not_found: "errors.notFound",
    duplicate: "errors.duplicate",
    name_invalid: "res.invalidName",
    validation: "errors.validation",
    last_admin: "id.cannotDeleteAdmin",
    cannot_delete_self: "id.cannotDeleteSelf",
    invalid_credentials: "login.invalid",
  };
  return t(map[err?.code] || "errors.generic");
}
