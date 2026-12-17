#!/usr/bin/env bash
# Genera netlify/dist: los archivos estáticos de la plataforma con las mismas rutas que sirve server.mjs,
# más un _redirects que reenvía (proxy) a BACKEND_URL todo lo que necesita el servidor:
# /api/*, /azure/* (Next.js) y /gcpd/* (app.js reescrito al vuelo por el servidor).
# BACKEND_URL se define en Netlify: Site configuration → Environment variables (p. ej. https://simuladores-api.tudominio.com).
set -euo pipefail

: "${BACKEND_URL:?Falta la variable BACKEND_URL (p. ej. https://simuladores-api.tudominio.com)}"
BACKEND_URL="${BACKEND_URL%/}"

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
OUT="$HERE/dist"

rm -rf "$OUT"
mkdir -p "$OUT/gcp" "$OUT/aws" "$OUT/tests"

cp -r "$ROOT/public/." "$OUT/"                     # /, /login, /terminal, /assets/*
cp "$ROOT/public/app.html" "$OUT/index.html"       # "/" = menú de la plataforma
cp -r "$ROOT/modules/gcp/public/." "$OUT/gcp/"     # /gcp/*
cp -r "$ROOT/modules/aws/public/." "$OUT/aws/"     # /aws/*
cp "$ROOT/modules/tests/index.html" "$OUT/tests/"  # /tests/*
cp -r "$ROOT/modules/tests/assets" "$OUT/tests/"

# Orden importante: gana la primera regla que coincide. "200!" = proxy forzado (aunque exista un archivo).
cat > "$OUT/_redirects" <<EOF
/api/*     ${BACKEND_URL}/api/:splat     200!
/azure     ${BACKEND_URL}/azure          200!
/azure/*   ${BACKEND_URL}/azure/:splat   200!
/gcpd      ${BACKEND_URL}/gcpd/          200!
/gcpd/*    ${BACKEND_URL}/gcpd/:splat    200!
/login     /login.html                   200
/terminal  /terminal.html                200
/gcp       /gcp/                         301
/aws       /aws/                         301
/tests     /tests/                       301
EOF

echo "dist generado en $OUT (backend: $BACKEND_URL)"
