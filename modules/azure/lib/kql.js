// Subconjunto de KQL (Kusto) para el explorador de Azure Resource Graph simulado.
// Tablas: Resources, ResourceContainers. Operadores: where, project, project-away, extend,
// summarize (count/sum/avg/min/max/dcount ... by), order/sort by, take/limit, top, count, distinct.

function splitPipes(query) {
  const parts = [];
  let current = "";
  let quote = null;
  for (const ch of query) {
    if (quote) {
      current += ch;
      if (ch === quote) quote = null;
    } else if (ch === "'" || ch === '"') {
      quote = ch;
      current += ch;
    } else if (ch === "|") {
      parts.push(current.trim());
      current = "";
    } else current += ch;
  }
  if (current.trim()) parts.push(current.trim());
  return parts;
}

function tokenize(src) {
  const tokens = [];
  let i = 0;
  while (i < src.length) {
    const ch = src[i];
    if (/\s/.test(ch)) {
      i += 1;
      continue;
    }
    if (ch === "'" || ch === '"') {
      let j = i + 1;
      let value = "";
      while (j < src.length && src[j] !== ch) value += src[j++];
      tokens.push({ t: "str", v: value });
      i = j + 1;
      continue;
    }
    if (/[0-9]/.test(ch)) {
      let num = "";
      while (i < src.length && /[0-9.]/.test(src[i])) num += src[i++];
      tokens.push({ t: "num", v: Number(num) });
      continue;
    }
    if (src.slice(i, i + 3).toLowerCase() === "in~") {
      tokens.push({ t: "op", v: "in~" });
      i += 3;
      continue;
    }
    if (/[A-Za-z_]/.test(ch)) {
      let id = "";
      while (i < src.length && /[A-Za-z0-9_\-]/.test(src[i])) {
        if (src[i] === "-" && !/[a-z]/i.test(src[i + 1] || "")) break;
        id += src[i++];
      }
      tokens.push({ t: "id", v: id });
      continue;
    }
    if (["!~", "=~", "==", "!=", ">=", "<="].includes(src.slice(i, i + 2))) {
      tokens.push({ t: "op", v: src.slice(i, i + 2) });
      i += 2;
      continue;
    }
    if ("<>=(),.[]*!+-/".includes(ch)) {
      tokens.push({ t: ch === "<" || ch === ">" || ch === "=" ? "op" : ch, v: ch });
      i += 1;
      continue;
    }
    throw new Error(`Unexpected character '${ch}'`);
  }
  return tokens;
}

function getPath(row, path) {
  let value = row;
  for (const key of path) {
    if (value == null) return undefined;
    if (typeof value === "object") {
      const match = Object.keys(value).find((k) => k.toLowerCase() === String(key).toLowerCase());
      value = match !== undefined ? value[match] : undefined;
    } else return undefined;
  }
  return value;
}

const SCALAR_FNS = {
  tostring: (v) => (v == null ? "" : typeof v === "object" ? JSON.stringify(v) : String(v)),
  tolower: (v) => String(v ?? "").toLowerCase(),
  toupper: (v) => String(v ?? "").toUpperCase(),
  toint: (v) => parseInt(v, 10),
  tolong: (v) => parseInt(v, 10),
  todouble: (v) => Number(v),
  toreal: (v) => Number(v),
  tobool: (v) => v === true || String(v).toLowerCase() === "true",
  isempty: (v) => v == null || v === "",
  isnotempty: (v) => !(v == null || v === ""),
  isnull: (v) => v == null,
  isnotnull: (v) => v != null,
  strlen: (v) => String(v ?? "").length,
  array_length: (v) => (Array.isArray(v) ? v.length : null),
  iff: (c, a, b) => (c ? a : b),
  iif: (c, a, b) => (c ? a : b),
  strcat: (...a) => a.map((x) => (x == null ? "" : String(x))).join(""),
  split: (v, d) => String(v ?? "").split(d),
  round: (v, d = 0) => Math.round(Number(v) * 10 ** d) / 10 ** d,
};

const AGG_FNS = ["count", "sum", "avg", "min", "max", "dcount", "make_set", "countif"];

function parseExpr(tokens) {
  let pos = 0;
  const peek = () => tokens[pos];
  const next = () => tokens[pos++];
  const isWord = (w) => peek()?.t === "id" && peek().v.toLowerCase() === w;

  function primary() {
    const tok = next();
    if (!tok) throw new Error("Unexpected end of expression");
    if (tok.t === "(") {
      const e = orExpr();
      if (next()?.t !== ")") throw new Error("Expected ')'");
      return e;
    }
    if (tok.t === "!") return { k: "not", e: primary() };
    if (tok.t === "str") return { k: "lit", v: tok.v };
    if (tok.t === "num") return { k: "lit", v: tok.v };
    if (tok.t === "id") {
      const lower = tok.v.toLowerCase();
      if (lower === "true" || lower === "false") return { k: "lit", v: lower === "true" };
      if (peek()?.t === "(") {
        next();
        const args = [];
        if (peek()?.t !== ")") {
          if (peek()?.t === "*") {
            next();
          } else {
            args.push(orExpr());
            while (peek()?.t === ",") {
              next();
              args.push(orExpr());
            }
          }
        }
        if (next()?.t !== ")") throw new Error("Expected ')'");
        return { k: "call", fn: lower, args };
      }
      const path = [tok.v];
      while (peek() && (peek().t === "." || peek().t === "[")) {
        if (next().t === ".") path.push(next().v);
        else {
          path.push(next().v);
          if (next()?.t !== "]") throw new Error("Expected ']'");
        }
      }
      return { k: "col", path };
    }
    throw new Error(`Unexpected token '${tok.v ?? tok.t}'`);
  }

  function comparison() {
    const left = primary();
    const tok = peek();
    if (!tok) return left;
    const word = tok.t === "id" ? tok.v.toLowerCase() : null;
    const ops = ["contains", "!contains", "startswith", "endswith", "has", "!has", "in", "!in", "contains_cs", "matches"];
    if (tok.t === "op" || (word && ops.includes(word)) || (tok.t === "!" && tokens[pos + 1]?.t === "id")) {
      let op;
      if (tok.t === "!") {
        next();
        op = `!${next().v.toLowerCase()}`;
      } else {
        next();
        op = tok.t === "op" ? tok.v : word;
      }
      if (op === "in" || op === "in~" || op === "!in") {
        if (next()?.t !== "(") throw new Error("Expected '(' after in");
        const list = [];
        while (peek() && peek().t !== ")") {
          list.push(primary());
          if (peek()?.t === ",") next();
        }
        next();
        return { k: "in", e: left, list, ci: op === "in~", neg: op === "!in" };
      }
      return { k: "cmp", op, l: left, r: primary() };
    }
    return left;
  }

  function andExpr() {
    let left = comparison();
    while (isWord("and")) {
      next();
      left = { k: "and", l: left, r: comparison() };
    }
    return left;
  }
  function orExpr() {
    let left = andExpr();
    while (isWord("or")) {
      next();
      left = { k: "or", l: left, r: andExpr() };
    }
    return left;
  }

  const expr = orExpr();
  return { expr, rest: tokens.slice(pos) };
}

function evalExpr(node, row) {
  switch (node.k) {
    case "lit":
      return node.v;
    case "col":
      return getPath(row, node.path);
    case "not":
      return !evalExpr(node.e, row);
    case "and":
      return evalExpr(node.l, row) && evalExpr(node.r, row);
    case "or":
      return evalExpr(node.l, row) || evalExpr(node.r, row);
    case "call": {
      const fn = SCALAR_FNS[node.fn];
      if (!fn) throw new Error(`Unknown function '${node.fn}'`);
      return fn(...node.args.map((a) => evalExpr(a, row)));
    }
    case "in": {
      const v = evalExpr(node.e, row);
      const values = node.list.map((x) => evalExpr(x, row));
      const hit = node.ci ? values.some((x) => String(x).toLowerCase() === String(v).toLowerCase()) : values.includes(v);
      return node.neg ? !hit : hit;
    }
    case "cmp": {
      const a = evalExpr(node.l, row);
      const b = evalExpr(node.r, row);
      const sa = String(a ?? "");
      const sb = String(b ?? "");
      switch (node.op) {
        case "==":
          return a == b; // eslint-disable-line eqeqeq
        case "!=":
          return a != b; // eslint-disable-line eqeqeq
        case "=~":
          return sa.toLowerCase() === sb.toLowerCase();
        case "!~":
          return sa.toLowerCase() !== sb.toLowerCase();
        case ">":
          return Number(a) > Number(b);
        case "<":
          return Number(a) < Number(b);
        case ">=":
          return Number(a) >= Number(b);
        case "<=":
          return Number(a) <= Number(b);
        case "contains":
        case "has":
          return sa.toLowerCase().includes(sb.toLowerCase());
        case "!contains":
        case "!has":
          return !sa.toLowerCase().includes(sb.toLowerCase());
        case "contains_cs":
          return sa.includes(sb);
        case "startswith":
          return sa.toLowerCase().startsWith(sb.toLowerCase());
        case "endswith":
          return sa.toLowerCase().endsWith(sb.toLowerCase());
        case "matches":
          return new RegExp(sb).test(sa);
        default:
          throw new Error(`Unknown operator '${node.op}'`);
      }
    }
    default:
      throw new Error("Invalid expression");
  }
}

function colName(node) {
  if (node.k === "col") return node.path[node.path.length - 1];
  if (node.k === "call") return `${node.fn}_${node.args.map(colName).join("_")}`.replace(/_$/, "");
  return "Column1";
}

// Lista separada por comas de "alias = expr" o "expr".
function parseAssignments(src) {
  const tokens = tokenize(src);
  const items = [];
  let pos = 0;
  while (pos < tokens.length) {
    let alias = null;
    if (tokens[pos]?.t === "id" && tokens[pos + 1]?.t === "op" && tokens[pos + 1].v === "=") {
      alias = tokens[pos].v;
      pos += 2;
    }
    let depth = 0;
    const start = pos;
    while (pos < tokens.length && !(depth === 0 && tokens[pos].t === ",")) {
      if (tokens[pos].t === "(") depth += 1;
      if (tokens[pos].t === ")") depth -= 1;
      pos += 1;
    }
    const { expr } = parseExpr(tokens.slice(start, pos));
    items.push({ alias: alias || colName(expr), expr });
    pos += 1;
  }
  return items;
}

function aggregate(fn, args, rows) {
  const values = args.length ? rows.map((r) => evalExpr(args[0], r)) : [];
  switch (fn) {
    case "count":
      return rows.length;
    case "countif":
      return values.filter(Boolean).length;
    case "sum":
      return values.reduce((s, v) => s + (Number(v) || 0), 0);
    case "avg":
      return values.length ? values.reduce((s, v) => s + (Number(v) || 0), 0) / values.length : 0;
    case "min":
      return values.reduce((m, v) => (m == null || v < m ? v : m), null);
    case "max":
      return values.reduce((m, v) => (m == null || v > m ? v : m), null);
    case "dcount":
      return new Set(values.map((v) => JSON.stringify(v))).size;
    case "make_set":
      return [...new Set(values)];
    default:
      throw new Error(`Unknown aggregation '${fn}'`);
  }
}

export function runKql(query, tables) {
  const stages = splitPipes(query.replace(/\/\/.*$/gm, ""));
  if (!stages.length) throw new Error("Empty query");
  const source = stages[0].trim().toLowerCase();
  const tableKey = Object.keys(tables).find((k) => k.toLowerCase() === source);
  if (!tableKey) throw new Error(`Table '${stages[0]}' not found. Use Resources or ResourceContainers.`);
  let rows = tables[tableKey].map((r) => ({ ...r }));
  let columns = null;

  for (const stage of stages.slice(1)) {
    const match = stage.match(/^([a-zA-Z-]+)\s*(.*)$/s);
    if (!match) throw new Error(`Invalid operator '${stage}'`);
    const op = match[1].toLowerCase();
    let rest = match[2].trim();

    if (op === "where") {
      const { expr } = parseExpr(tokenize(rest));
      rows = rows.filter((row) => evalExpr(expr, row));
    } else if (op === "project") {
      const items = parseAssignments(rest);
      rows = rows.map((row) => Object.fromEntries(items.map((it) => [it.alias, evalExpr(it.expr, row)])));
      columns = items.map((it) => it.alias);
    } else if (op === "project-away") {
      const drop = rest.split(",").map((s) => s.trim().toLowerCase());
      rows = rows.map((row) => Object.fromEntries(Object.entries(row).filter(([k]) => !drop.includes(k.toLowerCase()))));
      if (columns) columns = columns.filter((c) => !drop.includes(c.toLowerCase()));
    } else if (op === "extend") {
      const items = parseAssignments(rest);
      rows = rows.map((row) => {
        const out = { ...row };
        for (const it of items) out[it.alias] = evalExpr(it.expr, out);
        return out;
      });
      if (columns) columns = [...columns, ...items.map((it) => it.alias)];
    } else if (op === "summarize") {
      const [aggPart, byPart] = rest.split(/\s+by\s+/i);
      const aggs = parseAssignments(aggPart).map((a) => {
        if (a.expr.k !== "call" || !AGG_FNS.includes(a.expr.fn)) throw new Error("summarize requires an aggregation such as count() or sum(x)");
        return { alias: a.alias === "count_" || a.alias === "count" ? "count_" : a.alias, fn: a.expr.fn, args: a.expr.args };
      });
      const keys = byPart ? parseAssignments(byPart) : [];
      const groups = new Map();
      for (const row of rows) {
        const keyValues = keys.map((k) => evalExpr(k.expr, row));
        const id = JSON.stringify(keyValues);
        if (!groups.has(id)) groups.set(id, { keyValues, rows: [] });
        groups.get(id).rows.push(row);
      }
      if (!keys.length && !groups.size) groups.set("[]", { keyValues: [], rows: [] });
      rows = [...groups.values()].map((g) => {
        const out = {};
        keys.forEach((k, i) => (out[k.alias] = g.keyValues[i]));
        for (const a of aggs) out[a.alias] = aggregate(a.fn, a.args, g.rows);
        return out;
      });
      columns = [...keys.map((k) => k.alias), ...aggs.map((a) => a.alias)];
    } else if (op === "order" || op === "sort") {
      rest = rest.replace(/^by\s+/i, "");
      const specs = rest.split(",").map((s) => {
        const [field, dir] = s.trim().split(/\s+/);
        return { path: field.split("."), desc: (dir || "desc").toLowerCase() !== "asc" };
      });
      rows = rows.slice().sort((a, b) => {
        for (const spec of specs) {
          const av = getPath(a, spec.path);
          const bv = getPath(b, spec.path);
          if (av === bv) continue;
          const cmp = typeof av === "number" && typeof bv === "number" ? av - bv : String(av ?? "").localeCompare(String(bv ?? ""), undefined, { numeric: true });
          return spec.desc ? -cmp : cmp;
        }
        return 0;
      });
    } else if (op === "take" || op === "limit") {
      rows = rows.slice(0, Number(rest) || 0);
    } else if (op === "top") {
      const m = rest.match(/^(\d+)\s+by\s+([\w.]+)\s*(asc|desc)?/i);
      if (!m) throw new Error("Usage: top N by column [asc|desc]");
      const desc = (m[3] || "desc").toLowerCase() !== "asc";
      rows = rows
        .slice()
        .sort((a, b) => {
          const av = getPath(a, m[2].split("."));
          const bv = getPath(b, m[2].split("."));
          const cmp = typeof av === "number" && typeof bv === "number" ? av - bv : String(av ?? "").localeCompare(String(bv ?? ""));
          return desc ? -cmp : cmp;
        })
        .slice(0, Number(m[1]));
    } else if (op === "count") {
      rows = [{ Count: rows.length }];
      columns = ["Count"];
    } else if (op === "distinct") {
      const items = parseAssignments(rest);
      const seen = new Map();
      for (const row of rows) {
        const out = Object.fromEntries(items.map((it) => [it.alias, evalExpr(it.expr, row)]));
        seen.set(JSON.stringify(out), out);
      }
      rows = [...seen.values()];
      columns = items.map((it) => it.alias);
    } else {
      throw new Error(`Operator '${op}' is not supported by the simulator`);
    }
  }

  if (!columns) {
    const defaults = ["name", "type", "location", "resourceGroup", "subscriptionId", "sku", "status"];
    columns = rows.length ? defaults.filter((c) => c in rows[0]) : defaults;
    if (rows.length && !columns.length) columns = Object.keys(rows[0]);
  }
  return { columns, rows };
}
