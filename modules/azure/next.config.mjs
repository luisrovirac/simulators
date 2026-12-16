import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));

/** @type {import('next').NextConfig} */
const nextConfig = {
  // Servido por el servidor de la plataforma (server.mjs) bajo /azure.
  basePath: "/azure",
  // Raíz de la plataforma (evita que Next infiera otra raíz por lockfiles sueltos).
  outputFileTracingRoot: path.resolve(here, "..", ".."),
  serverExternalPackages: ["better-sqlite3"],
  reactStrictMode: true,
  devIndicators: false,
};

export default nextConfig;
