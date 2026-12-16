import { getCurrentUser } from "@/lib/auth";
import { getSetting } from "@/lib/db";
import { SessionProvider } from "@/components/Session";
import Shell from "@/components/Shell";

export const dynamic = "force-dynamic";

export default async function PortalLayout({ children }) {
  const user = await getCurrentUser();
  // Sin cabeceras de la plataforma no hay sesión: la autenticación la hace server.mjs.
  if (!user) {
    return <p style={{ padding: 24, fontFamily: "sans-serif" }}>401 – Unauthorized</p>;
  }
  const tenantName = getSetting(user.tenantId, "tenant_name", "Contoso");

  return (
    <SessionProvider user={user} tenantName={tenantName}>
      <Shell>{children}</Shell>
    </SessionProvider>
  );
}
