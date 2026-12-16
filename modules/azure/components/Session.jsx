"use client";

import { createContext, useContext } from "react";

const SessionContext = createContext(null);

export function SessionProvider({ user, tenantName, children }) {
  return <SessionContext.Provider value={{ user, tenantName }}>{children}</SessionContext.Provider>;
}

export function useSession() {
  return useContext(SessionContext) || { user: null, tenantName: "Contoso" };
}

const WRITE_AREAS = {
  "Global Administrator": ["subscription", "resource", "monitor", "cost", "identity", "settings", "governance"],
  Owner: ["subscription", "resource", "monitor", "cost", "identity", "settings", "governance"],
  Contributor: ["resource", "monitor", "cost"],
  "User Access Administrator": ["identity", "governance"],
  Reader: [],
};

export function canWriteArea(user, area) {
  if (!user) return false;
  return (WRITE_AREAS[user.role] || []).includes(area);
}
