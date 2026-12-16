import { resetDemoData } from "@/lib/db";
import { guard, logActivity, ok } from "@/lib/api";

export async function POST() {
  const auth = await guard("settings");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  resetDemoData(tid, { username: auth.user.username, displayName: auth.user.displayName });
  logActivity({ tenantId: tid, operation: "Reset demo data", resourceName: "Azure Simulator", principal: auth.user.email, level: "Warning" });

  return ok({ ok: true });
}
