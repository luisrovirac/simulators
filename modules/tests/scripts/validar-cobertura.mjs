// Valida el banco de preguntas: IDs únicos, campos obligatorios, índices válidos, duplicados,
// cobertura de los 25 subtemas en cada test y calidad de las opciones (la correcta no debe ser
// sistemáticamente la más larga ni estar siempre en la misma posición).
// Uso: node scripts/validar-cobertura.mjs   (sale con código 1 si algo no cuadra)
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

const RAIZ = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const html = fs.readFileSync(path.join(RAIZ, 'index.html'), 'utf8');
const scripts = [...html.matchAll(/<script src="([^"]+)"><\/script>/g)].map(m => m[1]).filter(s => !s.endsWith('app.js'));

const ctx = { window: {} };
vm.createContext(ctx);
for (const s of scripts) vm.runInContext(fs.readFileSync(path.join(RAIZ, s), 'utf8'), ctx, { filename: s });

const { TEMARIO, TESTS } = ctx.window;
const subIds = new Set(TEMARIO.subtemas.map(s => s.id));
const errores = [];
const avisos = [];
const ids = new Set();
const err = m => errores.push(m);

for (const t of TESTS) {
  if (ids.has(t.id)) err(`ID de test repetido: ${t.id}`);
  ids.add(t.id);
  for (const k of ['id', 'tipo', 'titulo', 'subtitulo', 'descripcion', 'duracionMin', 'preguntas']) if (t[k] == null) err(`${t.id}: falta ${k}`);
  const cubiertos = new Set();
  let masLarga = 0, conOpciones = 0;
  const posiciones = {};

  for (const q of t.preguntas) {
    if (ids.has(q.id)) err(`ID de pregunta repetido: ${q.id}`);
    ids.add(q.id);
    if (!q.enunciado && t.tipo !== 'emparejamiento') err(`${q.id}: falta enunciado`);
    if (!q.explicacion) err(`${q.id}: falta explicacion`);
    if (!Array.isArray(q.subtemas) || !q.subtemas.length) err(`${q.id}: sin subtemas`);
    for (const s of q.subtemas || []) subIds.has(s) ? cubiertos.add(s) : err(`${q.id}: subtema desconocido ${s}`);

    if (t.tipo === 'opcion_multiple' || t.tipo === 'caso_practico') {
      if (t.tipo === 'caso_practico' && !q.contexto) err(`${q.id}: falta contexto`);
      if (!Array.isArray(q.opciones) || q.opciones.length < 3) { err(`${q.id}: opciones insuficientes`); continue; }
      if (!Number.isInteger(q.correcta) || q.correcta < 0 || q.correcta >= q.opciones.length) err(`${q.id}: índice correcta inválido`);
      if (new Set(q.opciones).size !== q.opciones.length) err(`${q.id}: opciones repetidas`);
      conOpciones++;
      posiciones[q.correcta] = (posiciones[q.correcta] || 0) + 1;
      const lc = q.opciones[q.correcta].length;
      if (q.opciones.every((o, i) => i === q.correcta || o.length < lc)) masLarga++;
    } else if (t.tipo === 'verdadero_falso') {
      if (typeof q.correcta !== 'boolean') err(`${q.id}: correcta debe ser true/false`);
    } else if (t.tipo === 'emparejamiento') {
      if (!Array.isArray(q.parejas) || q.parejas.length < 2) err(`${q.id}: parejas insuficientes`);
      const izq = q.parejas.map(p => p.izq), der = q.parejas.map(p => p.der);
      if (new Set(izq).size !== izq.length || new Set(der).size !== der.length) err(`${q.id}: parejas duplicadas`);
    } else if (t.tipo === 'respuesta_corta') {
      if (!q.modelo) err(`${q.id}: falta modelo`);
      if (!Array.isArray(q.claves) || !q.claves.length) err(`${q.id}: sin claves`);
    } else err(`${t.id}: tipo desconocido ${t.tipo}`);
  }

  const faltan = [...subIds].filter(s => !cubiertos.has(s));
  if (faltan.length) err(`${t.id}: no cubre ${faltan.join(', ')}`);
  let linea = `${t.id.padEnd(4)} ${t.tipo.padEnd(16)} ${String(t.preguntas.length).padStart(3)} preguntas · ${cubiertos.size}/${subIds.size} subtemas`;
  if (conOpciones) {
    linea += ` · correcta más larga: ${masLarga}/${conOpciones} · posiciones ${JSON.stringify(posiciones)}`;
    if (masLarga / conOpciones > 0.4) avisos.push(`${t.id}: la correcta es la opción más larga en ${masLarga} de ${conOpciones} preguntas`);
  }
  console.log(linea);
}

for (const a of avisos) console.log('AVISO ' + a);
if (errores.length) {
  for (const e of errores) console.error('ERROR ' + e);
  process.exit(1);
}
console.log(`OK: ${TESTS.length} tests, ${TESTS.reduce((a, t) => a + t.preguntas.length, 0)} preguntas.`);
