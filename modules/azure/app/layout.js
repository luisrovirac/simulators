import "./globals.css";
import { cookies } from "next/headers";
import { Providers } from "./providers";
import { DEFAULT_LOCALE, LOCALES } from "@/lib/i18n";

export const metadata = {
  title: "Microsoft Azure · Simulador",
  description: "Simulador del portal de Azure para formación: CRUD completo con SQLite, en español e inglés.",
};

export default async function RootLayout({ children }) {
  const store = await cookies();
  const cookieLocale = store.get("locale")?.value;
  const cookieTheme = store.get("theme")?.value;
  const locale = LOCALES.includes(cookieLocale) ? cookieLocale : DEFAULT_LOCALE;
  const theme = cookieTheme === "light" ? "light" : "dark"; // oscuro por defecto

  return (
    <html lang={locale} data-theme={theme}>
      <body>
        <Providers initialLocale={locale} initialTheme={theme}>
          {children}
        </Providers>
      </body>
    </html>
  );
}
