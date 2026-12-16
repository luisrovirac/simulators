// Utilidades CIDR (IPv4) para validar subredes, peerings y reglas NSG.

export function ipToInt(ip) {
  const parts = String(ip || "").trim().split(".");
  if (parts.length !== 4) return null;
  let value = 0;
  for (const part of parts) {
    if (!/^\d{1,3}$/.test(part)) return null;
    const n = Number(part);
    if (n > 255) return null;
    value = value * 256 + n;
  }
  return value;
}

export function intToIp(value) {
  return [24, 16, 8, 0].map((shift) => Math.floor(value / 2 ** shift) % 256).join(".");
}

export function parseCidr(cidr) {
  const [ip, bitsRaw] = String(cidr || "").trim().split("/");
  const base = ipToInt(ip);
  const bits = Number(bitsRaw);
  if (base == null || !Number.isInteger(bits) || bits < 0 || bits > 32 || bitsRaw === undefined) return null;
  const size = 2 ** (32 - bits);
  const network = Math.floor(base / size) * size;
  return { network, bits, size, start: network, end: network + size - 1, aligned: network === base };
}

export function cidrContains(outer, inner) {
  const a = parseCidr(outer);
  const b = parseCidr(inner);
  if (!a || !b) return false;
  return b.start >= a.start && b.end <= a.end;
}

export function cidrOverlaps(x, y) {
  const a = parseCidr(x);
  const b = parseCidr(y);
  if (!a || !b) return false;
  return a.start <= b.end && b.start <= a.end;
}

// Azure reserva 5 IPs por subred: red, .1 (gateway), .2 y .3 (DNS) y broadcast.
export function usableAzureIps(cidr) {
  const parsed = parseCidr(cidr);
  if (!parsed) return 0;
  return Math.max(0, parsed.size - 5);
}

export function cidrRange(cidr) {
  const parsed = parseCidr(cidr);
  if (!parsed) return null;
  return {
    first: intToIp(parsed.start),
    last: intToIp(parsed.end),
    firstUsable: intToIp(parsed.start + 4),
    lastUsable: intToIp(parsed.end - 1),
  };
}

export function splitAddressSpaces(value) {
  return String(value || "")
    .split(/[,\s]+/)
    .map((entry) => entry.trim())
    .filter(Boolean);
}

export function portMatches(rulePort, port) {
  const value = String(rulePort ?? "").trim();
  if (value === "*" || value.toLowerCase() === "any") return true;
  return value.split(",").some((chunk) => {
    const piece = chunk.trim();
    if (piece.includes("-")) {
      const [from, to] = piece.split("-").map(Number);
      return port >= from && port <= to;
    }
    return Number(piece) === port;
  });
}

export function isInternetSource(source) {
  const value = String(source ?? "").trim().toLowerCase();
  return ["*", "any", "internet", "0.0.0.0/0"].includes(value);
}
