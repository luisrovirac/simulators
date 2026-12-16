/* =========================================================================
   Motor de la aplicación: navegación, sesiones, corrección y cobertura.
   Sin dependencias externas.
   ========================================================================= */
(function () {
  "use strict";

  var TEMARIO = window.TEMARIO;
  var TESTS = window.TESTS || [];
  var LS_KEY = "prepEntrevistaK8s.v1";

  var SUB = {};
  var BLOQUE = {};
  var Q = {};
  var TEST = {};

  TEMARIO.subtemas.forEach(function (s) { SUB[s.id] = s; });
  TEMARIO.bloques.forEach(function (b) { BLOQUE[b.id] = b; });
  TESTS.forEach(function (t) {
    TEST[t.id] = t;
    t.preguntas.forEach(function (q) {
      q.tipo = t.tipo;
      Q[q.id] = q;
    });
  });

  var TIPOS = {
    opcion_multiple: { nombre: "Opción múltiple", icono: "◉", clase: "tipo-om" },
    verdadero_falso: { nombre: "Verdadero / falso", icono: "⚖", clase: "tipo-vf" },
    emparejamiento: { nombre: "Emparejamiento", icono: "⇄", clase: "tipo-emp" },
    caso_practico: { nombre: "Casos prácticos", icono: "🧩", clase: "tipo-caso" },
    respuesta_corta: { nombre: "Respuesta corta", icono: "✎", clase: "tipo-resp" }
  };

  /* ------------------------------ utilidades ------------------------------ */
  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function fmt(s) {
    return esc(s)
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  }
  function norm(s) {
    return String(s == null ? "" : s)
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/[^\w\s+.-]/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }
  function pct(n) { return Math.round(n * 100); }
  function clamp(n, a, b) { return Math.max(a, Math.min(b, n)); }

  function tiempo(ms) {
    var s = Math.floor(ms / 1000);
    var m = Math.floor(s / 60);
    var h = Math.floor(m / 60);
    var out = h > 0
      ? h + ":" + String(m % 60).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0")
      : m + ":" + String(s % 60).padStart(2, "0");
    return out;
  }

  // Permutación aleatoria de 0..n-1 (el resultado se guarda en la sesión, así que no necesita semilla).
  function barajar(n) {
    var arr = [];
    for (var i = 0; i < n; i++) arr.push(i);
    for (var j = arr.length - 1; j > 0; j--) {
      var k = Math.floor(Math.random() * (j + 1));
      var tmp = arr[j]; arr[j] = arr[k]; arr[k] = tmp;
    }
    return arr;
  }

  // Orden de presentación de las opciones de una pregunta: la correcta va a la posición "destino"
  // y el resto se baraja. Así la respuesta correcta no cae siempre en el mismo sitio.
  function ordenConCorrectaEn(q, destino) {
    var resto = barajar(q.opciones.length).filter(function (i) { return i !== q.correcta; });
    resto.splice(destino, 0, q.correcta);
    return resto;
  }

  // Reparte las posiciones de la respuesta correcta de forma equilibrada entre A, B, C, D… y las baraja.
  function posicionesEquilibradas(preguntas) {
    var pos = [];
    preguntas.forEach(function (q, i) { pos.push(i % q.opciones.length); });
    var orden = barajar(pos.length);
    var out = orden.map(function (i) { return pos[i]; });
    // evita rachas de tres o más en la misma posición
    for (var i = 2; i < out.length; i++) {
      if (out[i] === out[i - 1] && out[i] === out[i - 2]) {
        for (var j = i + 1; j < out.length; j++) {
          if (out[j] !== out[i]) { var t = out[i]; out[i] = out[j]; out[j] = t; break; }
        }
      }
    }
    return out.map(function (p, i) { return Math.min(p, preguntas[i].opciones.length - 1); });
  }

  function tieneOpciones(q) { return q.tipo === "opcion_multiple" || q.tipo === "caso_practico"; }

  function toast(msg) {
    var el = $("#toast");
    if (!el) return;
    el.textContent = msg;
    el.classList.add("visible");
    clearTimeout(el._t);
    el._t = setTimeout(function () { el.classList.remove("visible"); }, 2600);
  }

  /* -------------------------------- storage ------------------------------- */
  var store = { sesiones: {}, historial: {}, ajustes: { instant: true, tema: "dark" } };

  // El progreso se guarda en la base de datos de la plataforma (por usuario) mediante /api/tests.
  // Si la app se abre sin servidor (file://), se usa localStorage como antes.
  var API = "/api/tests";
  var enServidor = location.protocol !== "file:";
  var tGuardar = null;

  function cargarLocal() {
    try {
      var raw = localStorage.getItem(LS_KEY);
      if (raw) {
        var d = JSON.parse(raw);
        store.sesiones = d.sesiones || {};
        store.historial = d.historial || {};
        store.ajustes = Object.assign(store.ajustes, d.ajustes || {});
      }
    } catch (e) { /* almacenamiento no disponible */ }
  }
  function cargar() {
    if (!enServidor) { cargarLocal(); return Promise.resolve(); }
    return fetch(API + "/state", { credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (d) {
        store.sesiones = d.sesiones || {};
        store.historial = d.historial || {};
        store.ajustes = Object.assign(store.ajustes, d.ajustes || {});
      })
      .catch(function () { enServidor = false; cargarLocal(); toast("Sin conexión con el servidor: progreso solo en este navegador."); });
  }
  function enviarEstado() {
    tGuardar = null;
    return fetch(API + "/state", {
      method: "PUT", credentials: "same-origin", keepalive: true,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sesiones: store.sesiones, ajustes: store.ajustes })
    }).catch(function () {});
  }
  function guardar() {
    if (!enServidor) {
      try { localStorage.setItem(LS_KEY, JSON.stringify(store)); } catch (e) {}
      return;
    }
    clearTimeout(tGuardar);
    tGuardar = setTimeout(enviarEstado, 400);
  }
  function registrarIntento(testId, h) {
    if (!enServidor) return;
    fetch(API + "/attempts", {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ testId: testId, pct: h.pct, puntos: h.puntos, max: h.max, tiempo: h.tiempo, subset: h.subset })
    }).catch(function () {});
  }
  window.addEventListener("pagehide", function () { if (tGuardar) enviarEstado(); });
  function olvidarTest(id) {
    Object.keys(store.sesiones).forEach(function (k) {
      if (k === id || k.indexOf(id + "-") === 0) delete store.sesiones[k];
    });
    guardar();
  }

  /* ---------------------------- estado de examen -------------------------- */
  var sesion = null;
  var reloj = null;
  var seleccionEmpareja = null; // { qid, term }

  function nuevaSesion(test, qids, clave, subset) {
    var s = {
      clave: clave,
      testId: test.id,
      qids: qids || test.preguntas.map(function (q) { return q.id; }),
      respuestas: {},
      indice: 0,
      inicio: Date.now(),
      elapsed: 0,
      finished: false,
      instant: !!store.ajustes.instant,
      subset: subset || "todas",
      ordenes: {}
    };
    test.preguntas.forEach(function (q) {
      if (q.tipo === "emparejamiento") s.ordenes[q.id] = barajar(q.parejas.length);
    });
    var conOpciones = s.qids.map(function (id) { return Q[id]; }).filter(tieneOpciones);
    var destinos = posicionesEquilibradas(conOpciones);
    conOpciones.forEach(function (q, i) { s.ordenes[q.id] = ordenConCorrectaEn(q, destinos[i]); });
    return s;
  }

  // Orden en que se muestran las opciones (índices originales). Las sesiones antiguas no lo tenían: se crea y se guarda.
  function ordenOpciones(q) {
    if (!sesion.ordenes) sesion.ordenes = {};
    var o = sesion.ordenes[q.id];
    if (!o || o.length !== q.opciones.length) {
      o = ordenConCorrectaEn(q, Math.floor(Math.random() * q.opciones.length));
      sesion.ordenes[q.id] = o;
      guardar();
    }
    return o;
  }

  function testActual() { return sesion ? TEST[sesion.testId] : null; }
  function preguntasSesion() {
    return sesion ? sesion.qids.map(function (id) { return Q[id]; }) : [];
  }
  function preguntaActual() { return Q[sesion.qids[sesion.indice]]; }

  /* ------------------------------ corrección ------------------------------ */
  function evaluarClaves(q, texto) {
    var t = norm(texto);
    var claves = (q.claves || []).map(function (c) {
      var alts = String(c).split("|").map(norm).filter(Boolean);
      var ok = !!(t && alts.some(function (a) { return t.indexOf(a) !== -1; }));
      return { texto: c, ok: ok };
    });
    var hechas = claves.filter(function (c) { return c.ok; }).length;
    return {
      claves: claves,
      hechas: hechas,
      total: claves.length,
      ratio: claves.length ? hechas / claves.length : 0
    };
  }

  function corregir(q, resp) {
    if (q.tipo === "emparejamiento") {
      var max = q.parejas.length;
      var mapa = (resp && resp.mapa) || {};
      var ok = 0;
      q.parejas.forEach(function (p, i) { if (mapa[i] === i) ok++; });
      return { puntos: ok, max: max, detalle: { mapa: mapa } };
    }
    if (q.tipo === "respuesta_corta") {
      var r = resp || { texto: "", override: null };
      var ev = evaluarClaves(q, r.texto);
      var puntos;
      if (r.override === "ok") puntos = 1;
      else if (r.override === "ko") puntos = 0;
      else puntos = ev.ratio;
      return { puntos: puntos, max: 1, detalle: ev };
    }
    var bien;
    if (q.tipo === "verdadero_falso") bien = resp === q.correcta ? 1 : 0;
    else bien = resp === q.correcta ? 1 : 0;
    return { puntos: bien, max: 1, detalle: { acierto: !!bien } };
  }

  function acumular(obj, key, p, m) {
    if (!obj[key]) obj[key] = { puntos: 0, max: 0 };
    obj[key].puntos += p;
    obj[key].max += m;
  }

  function calcularResultados(s) {
    var preguntas = s.qids.map(function (id) { return Q[id]; });
    var puntos = 0, max = 0;
    var porSub = {}, porBloque = {};
    var detalle = preguntas.map(function (q) {
      var r = s.respuestas[q.id];
      var c = corregir(q, r);
      puntos += c.puntos; max += c.max;
      q.subtemas.forEach(function (sid) { acumular(porSub, sid, c.puntos, c.max); });
      var bloques = {};
      q.subtemas.forEach(function (sid) { bloques[SUB[sid].bloque] = 1; });
      Object.keys(bloques).forEach(function (b) { acumular(porBloque, b, c.puntos, c.max); });
      return { q: q, resp: r, c: c };
    });
    return {
      puntos: puntos, max: max,
      pct: max ? (puntos / max) * 100 : 0,
      porSub: porSub, porBloque: porBloque, detalle: detalle,
      tiempo: s.elapsed
    };
  }

  function falladasDe(s) {
    var r = calcularResultados(s);
    return r.detalle
      .filter(function (d) { return d.c.puntos < d.c.max; })
      .map(function (d) { return d.q.id; });
  }

  function cobertura(test) {
    var mapa = {}, set = {};
    test.preguntas.forEach(function (q) {
      q.subtemas.forEach(function (sid) {
        mapa[sid] = (mapa[sid] || 0) + 1;
        set[sid] = 1;
      });
    });
    var n = Object.keys(set).length;
    return {
      porSub: mapa,
      cubiertos: n,
      total: TEMARIO.subtemas.length,
      pct: (n / TEMARIO.subtemas.length) * 100
    };
  }

  function mejorNota(testId) {
    var h = (store.historial[testId] || []).filter(function (x) { return x.subset !== "falladas"; });
    if (!h.length) h = store.historial[testId] || [];
    if (!h.length) return null;
    return h.reduce(function (a, b) { return b.pct > a.pct ? b : a; }, h[0]);
  }

  /* ------------------------------- navegación ----------------------------- */
  function ir(hash) { location.hash = hash; }

  function route() {
    clearInterval(reloj);
    if (sesion) guardar();
    sesion = null;
    seleccionEmpareja = null;

    var raw = location.hash.replace(/^#/, "") || "/inicio";
    var partes = raw.split("?");
    var path = partes[0];
    var params = new URLSearchParams(partes[1] || "");
    var seg = path.split("/").filter(Boolean);

    if (seg[0] === "test") { marcarNav("test"); abrirTest(seg[1], params); return; }    if (seg[0] === "resultados") { marcarNav("test"); vistaResultados(seg[1]); return; }
    if (seg[0] === "temario") { marcarNav("temario"); vistaTemario(); return; }
    if (seg[0] === "cobertura") { marcarNav("cobertura"); vistaCobertura(); return; }
    marcarNav("inicio");
    vistaInicio();
  }

  function marcarNav(seccion) {
    $$("[data-nav]").forEach(function (a) {
      a.classList.toggle("activo", a.getAttribute("data-nav") === seccion);
    });
  }

  /* --------------------------------- inicio ------------------------------- */
  function vistaInicio() {
    var totalPreguntas = TESTS.reduce(function (a, t) { return a + t.preguntas.length; }, 0);
    var totalSub = TEMARIO.subtemas.length;

    var html =
      '<section class="hero">' +
        '<div class="hero-txt">' +
          '<p class="eyebrow">Preparación de entrevista · Plataforma Kubernetes + CI/CD</p>' +
          '<h1>' + TESTS.length + ' tests. Todo el temario. <span>Un objetivo: llegar preparado.</span></h1>' +
          '<p class="lede">AKS/GKE, Kustomize, pipelines de PHP, Go y webapps, MySQL, MongoDB, Redis, RabbitMQ, observabilidad con Grafana y resolución de incidencias del clúster al código.</p>' +
          '<div class="hero-acciones">' +
            '<button class="btn btn-primario" data-action="iniciar" data-test="t1">Empezar por el Test 1</button>' +
            '<button class="btn btn-fantasma" data-action="temario">Ver el temario</button>' +
          '</div>' +
        '</div>' +
        '<div class="hero-datos">' +
          dato(totalPreguntas, "preguntas") +
          dato(TESTS.length, "tests · 5 formatos") +
          dato(totalSub, "subtemas") +
          dato("100 %", "cobertura por test") +
        '</div>' +
      '</section>' +

      '<section class="ajustes barra-ajustes">' +
        '<div class="ajuste">' +
          '<label class="switch">' +
            '<input type="checkbox" data-action="toggle-instant" ' + (store.ajustes.instant ? "checked" : "") + '>' +
            '<span class="slider"></span>' +
          '</label>' +
          '<div><strong>Corrección al instante</strong><small>Muestra el resultado y la explicación al responder. Desactívalo para simular el examen y corregir al final.</small></div>' +
        '</div>' +
        '<div class="ajuste-acciones">' +
          '<a class="btn btn-mini btn-fantasma" href="#/cobertura">Matriz de cobertura</a>' +
          '<button class="btn btn-mini btn-peligro" data-action="borrar-todo">Borrar progreso</button>' +
        '</div>' +
      '</section>' +

      '<section class="rejilla-tests">';

    TESTS.forEach(function (t, i) {
      var tipo = TIPOS[t.tipo];
      var cob = cobertura(t);
      var s = store.sesiones[t.id];
      var enCurso = s && !s.finished;
      var nota = mejorNota(t.id);
      var respondidas = enCurso ? Object.keys(s.respuestas).length : 0;
      var color = {
        opcion_multiple: "#38bdf8",
        verdadero_falso: "#a78bfa",
        emparejamiento: "#34d399",
        caso_practico: "#fbbf24",
        respuesta_corta: "#fb7185"
      }[t.tipo];
      var unidades = t.tipo === "emparejamiento"
        ? t.preguntas.reduce(function (a, q) { return a + q.parejas.length; }, 0) + " pares"
        : t.preguntas.length + " preguntas";

      // Si la tarjeta tiene una sola acción posible (Empezar / Repetir), toda la tarjeta la ejecuta.
      var unaAccion = !enCurso;
      var etiquetaAccion = nota ? "Repetir test" : "Empezar test";
      html +=
        '<article class="tarjeta-test' + (unaAccion ? ' tarjeta-clic' : '') + '" style="--c:' + color + '"' +
          (unaAccion
            ? ' data-action="iniciar" data-test="' + t.id + '" role="button" tabindex="0" aria-label="' + esc(etiquetaAccion + ": " + t.titulo) + '"'
            : '') + '>' +
          '<div class="tarjeta-cab">' +
            '<span class="tipo-badge ' + tipo.clase + '">' + tipo.icono + " " + tipo.nombre + '</span>' +
            '<span class="num-test">' + numTest(t) + '</span>' +
          '</div>' +
          '<h2>' + esc(t.titulo) + '</h2>' +
          '<p>' + esc(t.descripcion) + '</p>' +
          '<ul class="meta">' +
            '<li>' + unidades + '</li>' +
            '<li>~' + t.duracionMin + ' min</li>' +
            '<li class="ok">Cobertura ' + Math.round(cob.pct) + ' %</li>' +
          '</ul>' +
          (nota ? '<div class="mejor-nota">Mejor resultado: <strong>' + Math.round(nota.pct) + ' %</strong></div>' : "") +
          '<div class="tarjeta-acciones">' +
            (enCurso
              ? '<button class="btn btn-primario" data-action="iniciar" data-test="' + t.id + '">Continuar (' + respondidas + "/" + t.preguntas.length + ')</button>' +
                '<button class="btn btn-mini btn-fantasma" data-action="reiniciar" data-test="' + t.id + '">Reiniciar</button>'
              : '<button class="btn btn-primario" data-action="iniciar" data-test="' + t.id + '" tabindex="-1">' + etiquetaAccion + '</button>') +
          '</div>' +
        '</article>';
    });

    html += '</section>' +
      '<section class="nota-pie">' +
        '<h3>Cómo está diseñado</h3>' +
        '<div class="columnas">' +
          '<p><strong>Cobertura real, no promesas.</strong> Cada pregunta está etiquetada por subtema. La app calcula qué subtemas toca cada test y muestra la matriz: todos llegan al 100 %.</p>' +
          '<p><strong>Cinco formatos, tres versiones de cada uno.</strong> Reconocer, discriminar, relacionar, decidir en un escenario y explicar con tus palabras; cada formato tiene tres tests con preguntas distintas. Las opciones se barajan en cada intento.</p>' +
          '<p><strong>Progreso guardado.</strong> Cada respuesta se guarda en tu cuenta. Puedes cerrar y continuar, y repetir solo las preguntas falladas.</p>' +
        '</div>' +
      '</section>';

    $("#app").innerHTML = html;
  }

  // "t1" → "1A", "t1b" → "1B", "t4c" → "4C"
  function numTest(t) {
    var m = /^t(\d+)([a-z]?)$/.exec(t.id);
    return m ? m[1] + (m[2] || "a").toUpperCase() : t.id;
  }

  function dato(valor, etiqueta) {
    return '<div class="dato"><strong>' + valor + '</strong><span>' + etiqueta + '</span></div>';
  }

  /* ---------------------------------- test -------------------------------- */
  function abrirTest(testId, params) {
    var test = TEST[testId];
    if (!test) { ir("#/inicio"); return; }

    var soloFalladas = params.get("falladas") === "1";
    var clave = testId + (soloFalladas ? "-falladas" : "");
    var s = store.sesiones[clave];

    if (params.get("nuevo") === "1") { delete store.sesiones[clave]; s = null; }

    if (!s || s.finished) {
      var qids = null;
      if (soloFalladas) {
        var candidatas = [store.sesiones[testId], store.sesiones[testId + "-falladas"]]
          .filter(function (x) { return x && x.finished; });
        if (!candidatas.length) {
          toast("Primero completa el test para repetir solo las falladas.");
          ir("#/inicio");
          return;
        }
        candidatas.sort(function (a, b) { return (b.fin || 0) - (a.fin || 0); });
        qids = falladasDe(candidatas[0]);
        if (!qids.length) {
          toast("No hay preguntas falladas: ¡lo tienes todo!");
          ir("#/resultados/" + candidatas[0].clave);
          return;
        }
      }
      s = nuevaSesion(test, qids, clave, soloFalladas ? "falladas" : "todas");
      store.sesiones[clave] = s;
    }

    sesion = s;
    guardar();
    pintarTest();

    reloj = setInterval(function () {
      if (!sesion) return;
      sesion.elapsed += 1000;
      var el = $("#reloj");
      if (el) el.textContent = tiempo(sesion.elapsed);
    }, 1000);
  }

  function pintarTest() {
    var test = testActual();
    var preguntas = preguntasSesion();
    var q = preguntaActual();
    var total = preguntas.length;
    var respondidas = sesion.qids.filter(function (id) { return sesion.respuestas[id] != null; }).length;
    var pctAvance = total ? (respondidas / total) * 100 : 0;

    var html =
      '<section class="examen">' +
        '<div class="examen-barra">' +
          '<div class="examen-info">' +
            '<a href="#/inicio" class="volver" data-action="salir">← Salir</a>' +
            '<div>' +
              '<span class="tipo-badge ' + TIPOS[test.tipo].clase + '">' + TIPOS[test.tipo].icono + " " + TIPOS[test.tipo].nombre + '</span>' +
              '<h1>' + esc(test.titulo) + (sesion.subset === "falladas" ? ' <small class="chip chip-aviso">solo falladas</small>' : "") + '</h1>' +
            '</div>' +
          '</div>' +
          '<div class="examen-estado">' +
            '<div class="reloj" title="Tiempo transcurrido">⏱ <span id="reloj">' + tiempo(sesion.elapsed) + '</span></div>' +
            '<button class="btn btn-mini btn-fantasma" data-action="toggle-instant">' +
              (sesion.instant ? "Corrección: al instante" : "Corrección: al final") +
            '</button>' +
          '</div>' +
        '</div>' +

        '<div class="progreso-linea"><span style="width:' + pctAvance + '%"></span></div>' +
        '<div class="progreso-texto">' + respondidas + " de " + total + " respondidas · pregunta " + (sesion.indice + 1) + " de " + total + '</div>' +

        '<div class="examen-cuerpo">' +
          '<div class="pregunta-panel">' +
            '<div class="pregunta-cab">' +
              '<span class="pregunta-num">Pregunta ' + (sesion.indice + 1) + '</span>' +
              '<div class="pregunta-tags">' + q.subtemas.map(function (sid) {
                return '<span class="chip" title="' + esc(SUB[sid].nombre) + '">' + esc(SUB[sid].corto) + '</span>';
              }).join("") + '</div>' +
            '</div>' +
            cuerpoPregunta(q) +
            '<div class="pregunta-nav">' +
              '<button class="btn btn-fantasma" data-action="anterior" ' + (sesion.indice === 0 ? "disabled" : "") + '>← Anterior</button>' +
              '<div class="nav-der">' +
                (sesion.indice < total - 1
                  ? '<button class="btn btn-primario" data-action="siguiente">Siguiente →</button>'
                  : '<button class="btn btn-primario" data-action="finalizar">Finalizar test</button>') +
                (sesion.indice < total - 1
                  ? '<button class="btn btn-mini btn-fantasma" data-action="finalizar">Finalizar</button>'
                  : "") +
              '</div>' +
            '</div>' +
          '</div>' +
          '<aside class="paleta-panel">' +
            '<h3>Mapa del test</h3>' +
            '<div class="paleta">' + paletaHtml() + '</div>' +
            '<div class="leyenda">' +
              '<span><i class="punto punto-actual"></i> actual</span>' +
              '<span><i class="punto punto-hecha"></i> respondida</span>' +
              (sesion.instant ? '<span><i class="punto punto-ok"></i> correcta</span><span><i class="punto punto-ko"></i> fallada</span>' : "") +
            '</div>' +
            '<button class="btn btn-mini btn-fantasma ancho" data-action="finalizar">Corregir y ver resultados</button>' +
          '</aside>' +
        '</div>' +
      '</section>';

    $("#app").innerHTML = html;
  }

  function paletaHtml() {
    var html = "";
    sesion.qids.forEach(function (id, i) {
      var q = Q[id];
      var r = sesion.respuestas[id];
      var clase = "paleta-num";
      if (i === sesion.indice) clase += " actual";
      if (r != null) clase += " hecha";
      if (sesion.instant && r != null) {
        var c = corregir(q, r);
        var bloqueada = q.tipo === "emparejamiento" || q.tipo === "respuesta_corta"
          ? (r && r.corregida) : true;
        if (bloqueada) clase += c.puntos >= c.max ? " ok" : c.puntos > 0 ? " parcial" : " ko";
      }
      html += '<button class="' + clase + '" data-action="ir-pregunta" data-i="' + i + '">' + (i + 1) + '</button>';
    });
    return html;
  }

  function cuerpoPregunta(q) {
    var resp = sesion.respuestas[q.id];
    var bloqueada = estaBloqueada(q, resp);
    var html = "";

    if (q.tipo === "caso_practico") {
      html += '<div class="contexto"><span class="contexto-et">Escenario</span><p>' + fmt(q.contexto) + '</p></div>';
    }
    html += '<h2 class="enunciado">' + fmt(q.enunciado) + '</h2>';

    if (q.tipo === "opcion_multiple" || q.tipo === "caso_practico") {
      html += '<div class="opciones">';
      ordenOpciones(q).forEach(function (i, pos) {
        var op = q.opciones[i];
        var clase = "opcion";
        if (resp === i) clase += " elegida";
        if (bloqueada || (sesion.instant && resp != null)) {
          if (i === q.correcta) clase += " correcta";
          if (resp === i && i !== q.correcta) clase += " incorrecta";
        }
        html += '<button class="' + clase + '" data-action="opcion" data-i="' + i + '" ' +
          (bloqueada ? "disabled" : "") + '>' +
          '<span class="letra">' + String.fromCharCode(65 + pos) + '</span>' +
          '<span class="texto-op">' + fmt(op) + '</span></button>';
      });
      html += '</div>';
    } else if (q.tipo === "verdadero_falso") {
      var vals = [{ v: true, t: "Verdadero" }, { v: false, t: "Falso" }];
      html += '<div class="opciones vf">';
      vals.forEach(function (o) {
        var clase = "opcion";
        if (resp === o.v) clase += " elegida";
        if (bloqueada) {
          if (o.v === q.correcta) clase += " correcta";
          if (resp === o.v && o.v !== q.correcta) clase += " incorrecta";
        }
        html += '<button class="' + clase + '" data-action="vf" data-v="' + o.v + '" ' + (bloqueada ? "disabled" : "") + '>' +
          '<span class="letra">' + (o.v ? "V" : "F") + '</span><span class="texto-op">' + o.t + '</span></button>';
      });
      html += '</div>';
    } else if (q.tipo === "emparejamiento") {
      html += panelEmparejamiento(q, resp, bloqueada);
    } else if (q.tipo === "respuesta_corta") {
      html += panelRespuestaCorta(q, resp, bloqueada);
    }

    if (sesion.instant && resp != null && estaBloqueada(q, resp)) {
      html += panelFeedback(q, resp);
    }
    return html;
  }

  function estaBloqueada(q, resp) {
    if (!sesion.instant || resp == null) return false;
    if (q.tipo === "emparejamiento") return !!resp.corregida;
    if (q.tipo === "respuesta_corta") return !!resp.corregida;
    return true;
  }

  function panelEmparejamiento(q, resp, bloqueada) {
    var mapa = (resp && resp.mapa) || {};
    var orden = (sesion.ordenes && sesion.ordenes[q.id]) || q.parejas.map(function (_, i) { return i; });
    var asignada = {};
    Object.keys(mapa).forEach(function (t) { asignada[mapa[t]] = true; });

    var html = '<p class="instruccion">Toca un término y después su definición. Puedes reasignar o quitar una pareja.</p><div class="empareja">';

    html += '<div class="empareja-col"><h4>Términos</h4>';
    q.parejas.forEach(function (p, i) {
      var destino = mapa[i];
      var elegido = seleccionEmpareja && seleccionEmpareja.qid === q.id && seleccionEmpareja.term === i;
      var clase = "termino" + (elegido ? " seleccionado" : "") + (destino != null ? " asignado" : "");
      if (bloqueada) clase += destino === i ? " bien" : " mal";
      html += '<div class="' + clase + '" data-action="emp-term" data-i="' + i + '" role="button" tabindex="0">' +
        '<span class="termino-txt">' + esc(p.izq) + '</span>' +
        '<span class="termino-ctrl">' +
          (destino != null
            ? '<span class="letra-dest">' + String.fromCharCode(65 + orden.indexOf(destino)) + '</span>'
            : '<span class="sin-asignar">—</span>') +
          (!bloqueada && destino != null ? '<button class="mini-x" data-action="emp-quitar" data-i="' + i + '" title="Quitar">×</button>' : "") +
        '</span></div>';
    });
    html += '</div>';

    html += '<div class="empareja-col"><h4>Definiciones</h4>';
    orden.forEach(function (orig, pos) {
      var usada = asignada[orig];
      var clase = "definicion" + (usada ? " usada" : "");
      html += '<div class="' + clase + '" data-action="emp-def" data-orig="' + orig + '" role="button" tabindex="0">' +
        '<span class="letra-def">' + String.fromCharCode(65 + pos) + '</span>' +
        '<span class="def-txt">' + esc(q.parejas[orig].der) + '</span></div>';
    });
    html += '</div></div>';

    if (!bloqueada && sesion.instant) {
      html += '<div class="acciones-pregunta"><button class="btn btn-primario" data-action="comprobar-emp" ' +
        (Object.keys(mapa).length === q.parejas.length ? "" : "disabled") + '>Comprobar emparejamiento (' +
        Object.keys(mapa).length + "/" + q.parejas.length + ')</button></div>';
    } else if (!bloqueada) {
      html += '<p class="nota-mini">Se corregirá al finalizar el test. Puedes reasignar las parejas antes.</p>';
    }
    return html;
  }

  function panelRespuestaCorta(q, resp, bloqueada) {
    var r = resp || { texto: "", override: null };
    var html = '<p class="instruccion">Escribe tu respuesta como se la contarías al entrevistador. Se evalúa por ideas clave; después puedes ajustar la nota.</p>';
    html += '<textarea class="respuesta-area" data-q="' + q.id + '" rows="7" placeholder="Tu respuesta…" ' +
      (bloqueada ? "readonly" : "") + '>' + esc(r.texto) + '</textarea>';
    if (!bloqueada && sesion.instant) {
      html += '<div class="acciones-pregunta">' +
        '<button class="btn btn-primario" data-action="comprobar-resp" ' + (r.texto.trim() ? "" : "disabled") + '>Corregir respuesta</button>' +
        '<span class="nota-mini">' + (r.texto.trim() ? r.texto.trim().split(/\s+/).length + " palabras" : "Escribe al menos una idea") + '</span>' +
        '</div>';
    } else if (!bloqueada) {
      html += '<p class="nota-mini">Tu respuesta se guarda automáticamente y se corrige al finalizar el test.</p>';
    }
    return html;
  }

  function panelFeedback(q, resp) {
    var c = corregir(q, resp);
    var bien = c.puntos >= c.max;
    var html = '<div class="feedback ' + (bien ? "feedback-ok" : c.puntos > 0 ? "feedback-parcial" : "feedback-ko") + '">';
    html += '<div class="feedback-cab">' +
      '<strong>' + (bien ? "✓ Correcto" : c.puntos > 0 ? "◐ Parcialmente correcto" : "✕ Incorrecto") + '</strong>' +
      '<span>' + (c.max > 1 ? Math.round(c.puntos) + " / " + c.max + " pares" : Math.round(c.puntos * 100) / 100 + " / 1") + '</span>' +
      '</div>';

    if (q.tipo === "emparejamiento") {
      html += '<ul class="lista-pares">';
      q.parejas.forEach(function (p, i) {
        var ok = c.detalle.mapa[i] === i;
        html += '<li class="' + (ok ? "ok" : "ko") + '"><span>' + (ok ? "✓" : "✕") + '</span>' +
          '<div><strong>' + esc(p.izq) + '</strong> — ' + esc(p.der) + '</div></li>';
      });
      html += '</ul>';
    } else if (q.tipo === "respuesta_corta") {
      html += '<div class="claves">';
      c.detalle.claves.forEach(function (k) {
        html += '<span class="clave ' + (k.ok ? "clave-ok" : "clave-ko") + '">' + (k.ok ? "✓ " : "○ ") + esc(k.texto.replace(/\|/g, " / ")) + '</span>';
      });
      html += '</div>';
      html += '<div class="modelo"><span class="modelo-et">Respuesta modelo</span><p>' + fmt(q.modelo) + '</p></div>';
      html += '<div class="override">' +
        '<span>Autoevaluación:</span>' +
        '<button class="btn btn-mini ' + (resp.override === "ok" ? "btn-primario" : "btn-fantasma") + '" data-action="override" data-val="ok">La tenía</button>' +
        '<button class="btn btn-mini ' + (resp.override === "ko" ? "btn-peligro" : "btn-fantasma") + '" data-action="override" data-val="ko">No la tenía</button>' +
        '<button class="btn btn-mini btn-fantasma" data-action="override" data-val="auto">Automática</button>' +
        '</div>';
    } else if (!bien) {
      var correcta = q.tipo === "verdadero_falso" ? (q.correcta ? "Verdadero" : "Falso") : q.opciones[q.correcta];
      html += '<p>Respuesta correcta: <strong>' + fmt(correcta) + '</strong></p>';
    }

    html += '<p class="explicacion">' + fmt(q.explicacion) + '</p></div>';
    return html;
  }

  /* --------------------------- acciones del examen ------------------------ */
  function responder(valor) {
    var q = preguntaActual();
    if (!q || estaBloqueada(q, sesion.respuestas[q.id])) return;
    sesion.respuestas[q.id] = valor;
    guardar();
    pintarTest();
  }

  function accionExamen(action, el) {
    var q = preguntaActual();
    if (!q) return;

    if (action === "opcion") { responder(Number(el.getAttribute("data-i"))); return; }
    if (action === "vf") { responder(el.getAttribute("data-v") === "true"); return; }

    if (action === "emp-term") {
      if (estaBloqueada(q, sesion.respuestas[q.id])) return;
      var i = Number(el.getAttribute("data-i"));
      seleccionEmpareja = { qid: q.id, term: i };
      pintarTest();
      return;
    }
    if (action === "emp-def") {
      if (estaBloqueada(q, sesion.respuestas[q.id])) return;
      if (!seleccionEmpareja || seleccionEmpareja.qid !== q.id) { toast("Primero elige un término."); return; }
      var resp = sesion.respuestas[q.id] || { mapa: {} };
      if (!resp.mapa) resp.mapa = {};
      var orig = Number(el.getAttribute("data-orig"));
      Object.keys(resp.mapa).forEach(function (t) { if (resp.mapa[t] === orig) delete resp.mapa[t]; });
      resp.mapa[seleccionEmpareja.term] = orig;
      sesion.respuestas[q.id] = resp;
      seleccionEmpareja = null;
      guardar();
      pintarTest();
      return;
    }
    if (action === "emp-quitar") {
      var r2 = sesion.respuestas[q.id];
      if (!r2 || !r2.mapa) return;
      delete r2.mapa[el.getAttribute("data-i")];
      guardar(); pintarTest();
      return;
    }
    if (action === "comprobar-emp") {
      var r3 = sesion.respuestas[q.id];
      if (!r3) return;
      r3.corregida = true;
      guardar(); pintarTest();
      return;
    }
    if (action === "comprobar-resp") {
      var r4 = sesion.respuestas[q.id] || { texto: "", override: null };
      r4.corregida = true;
      sesion.respuestas[q.id] = r4;
      guardar(); pintarTest();
      return;
    }
    if (action === "override") {
      var r5 = sesion.respuestas[q.id];
      if (!r5) return;
      var val = el.getAttribute("data-val");
      r5.override = val === "auto" ? null : val;
      r5.corregida = true;
      guardar(); pintarTest();
      return;
    }
    if (action === "anterior") {
      if (sesion.indice > 0) { sesion.indice--; seleccionEmpareja = null; guardar(); pintarTest(); }
      return;
    }
    if (action === "siguiente") {
      if (sesion.indice < sesion.qids.length - 1) { sesion.indice++; seleccionEmpareja = null; guardar(); pintarTest(); }
      return;
    }
    if (action === "ir-pregunta") {
      sesion.indice = Number(el.getAttribute("data-i"));
      seleccionEmpareja = null;
      guardar(); pintarTest();
      return;
    }
    if (action === "finalizar") { finalizarTest(); return; }
    if (action === "toggle-instant") {
      sesion.instant = !sesion.instant;
      store.ajustes.instant = sesion.instant;
      guardar(); pintarTest();
      return;
    }
    if (action === "salir") {
      guardar();
      return;
    }
  }

  function finalizarTest() {
    var sinResponder = sesion.qids.filter(function (id) { return sesion.respuestas[id] == null; }).length;
    if (sinResponder > 0) {
      var ok = window.confirm("Quedan " + sinResponder + " preguntas sin responder. ¿Corregir igualmente?");
      if (!ok) return;
    }
    sesion.finished = true;
    sesion.fin = Date.now();
    var res = calcularResultados(sesion);
    store.historial[sesion.testId] = store.historial[sesion.testId] || [];
    var intento = {
      fecha: Date.now(), pct: res.pct, puntos: res.puntos, max: res.max,
      tiempo: sesion.elapsed, subset: sesion.subset
    };
    store.historial[sesion.testId].push(intento);
    registrarIntento(sesion.testId, intento);
    guardar();
    ir("#/resultados/" + sesion.clave);
  }

  /* ------------------------------- resultados ----------------------------- */
  function vistaResultados(clave) {
    var testId = String(clave || "").split("-")[0];
    var test = TEST[testId];
    if (!test) { ir("#/inicio"); return; }
    var s = store.sesiones[clave] || store.sesiones[testId];
    if (!s || !s.finished) { ir("#/inicio"); return; }
    var res = calcularResultados(s);
    var nota = res.pct;
    var nivel = nota >= 85 ? "Excelente" : nota >= 70 ? "Buen nivel" : nota >= 50 ? "A repasar" : "Necesita estudio";
    var claseNivel = nota >= 85 ? "ok" : nota >= 70 ? "bien" : nota >= 50 ? "medio" : "mal";

    var html =
      '<section class="resultado">' +
        '<div class="resultado-cab">' +
          '<div class="anillo ' + claseNivel + '" style="--p:' + nota.toFixed(1) + '">' +
            '<div class="anillo-int"><strong>' + Math.round(nota) + '%</strong><span>aciertos</span></div>' +
          '</div>' +
          '<div class="resultado-txt">' +
            '<p class="eyebrow">' + esc(test.subtitulo) + (s.subset === "falladas" ? " · solo falladas" : "") + '</p>' +
            '<h1>' + esc(nivel) + '</h1>' +
            '<p>' + esc(test.titulo) + '. Has obtenido <strong>' + res.puntos.toFixed(1) + " de " + res.max +
              '</strong> puntos en ' + tiempo(res.tiempo) + '.</p>' +
            '<div class="resultado-acciones">' +
              '<button class="btn btn-primario" data-action="iniciar" data-test="' + testId + '" data-nuevo="1">Repetir test completo</button>' +
              (falladasDe(s).length
                ? '<button class="btn btn-fantasma" data-action="falladas" data-test="' + testId + '">Repetir solo falladas (' + falladasDe(s).length + ')</button>'
                : '<span class="chip chip-ok">Sin falladas</span>') +
              '<a class="btn btn-fantasma" href="#/cobertura">Ver cobertura</a>' +
            '</div>' +
          '</div>' +
        '</div>' +

        '<div class="paneles-resultado">' +
          '<div class="panel-bloques">' +
            '<h2>Resultado por bloque</h2>';

    TEMARIO.bloques.forEach(function (b) {
      var d = res.porBloque[b.id];
      if (!d) return;
      var p = (d.puntos / d.max) * 100;
      html += '<div class="barra-bloque">' +
        '<div class="barra-cab"><span>' + b.icono + " " + esc(b.nombre) + '</span><strong>' + Math.round(p) + ' %</strong></div>' +
        '<div class="barra"><span style="width:' + p + '%;background:' + b.color + '"></span></div>' +
        '</div>';
    });

    html += '</div>';

    var debiles = Object.keys(res.porSub).filter(function (sid) {
      return (res.porSub[sid].puntos / res.porSub[sid].max) < 0.7;
    });

    html += '<div class="panel-debiles"><h2>Prioridades de repaso</h2>';
    if (!debiles.length) {
      html += '<p class="chip chip-ok">Todos los subtemas por encima del 70 %.</p>';
    } else {
      html += '<ul class="lista-debiles">';
      debiles.forEach(function (sid) {
        var d = res.porSub[sid];
        html += '<li><span>' + esc(SUB[sid].nombre) + '</span><strong>' +
          Math.round((d.puntos / d.max) * 100) + ' %</strong></li>';
      });
      html += '</ul>';
      html += '<a class="btn btn-mini btn-fantasma" href="#/temario">Repasar en el temario</a>';
    }
    html += '</div></div>';

    html += '<section class="revision"><h2>Revisión pregunta a pregunta</h2>';
    res.detalle.forEach(function (d, i) {
      var ok = d.c.puntos >= d.c.max;
      var parcial = !ok && d.c.puntos > 0;
      html += '<details class="rev-item ' + (ok ? "rev-ok" : parcial ? "rev-parcial" : "rev-ko") + '"' + (ok ? "" : " open") + '>' +
        '<summary>' +
          '<span class="rev-estado">' + (ok ? "✓" : parcial ? "◐" : "✕") + '</span>' +
          '<span class="rev-num">' + (i + 1) + '.</span>' +
          '<span class="rev-titulo">' + fmt(d.q.enunciado.length > 120 ? d.q.enunciado.slice(0, 118) + "…" : d.q.enunciado) + '</span>' +
        '</summary>' +
        '<div class="rev-cuerpo">' +
          '<div class="rev-subtemas">' + d.q.subtemas.map(function (sid) { return '<span class="chip">' + esc(SUB[sid].nombre) + '</span>'; }).join("") + '</div>' +
          '<div class="rev-respuesta">' + respuestaTexto(d.q, d.resp) + '</div>' +
          (ok ? "" : '<div class="rev-correcta">' + respuestaCorrecta(d.q) + '</div>') +
          '<p class="explicacion">' + fmt(d.q.explicacion) + '</p>' +
          (d.q.tipo === "respuesta_corta" ? '<div class="modelo"><span class="modelo-et">Respuesta modelo</span><p>' + fmt(d.q.modelo) + '</p></div>' : "") +
        '</div></details>';
    });
    html += '</section></section>';

    $("#app").innerHTML = html;
  }

  function respuestaTexto(q, resp) {
    if (resp == null) return '<span class="sin-respuesta">Sin responder</span>';
    if (q.tipo === "opcion_multiple" || q.tipo === "caso_practico") {
      return "<strong>Tu respuesta:</strong> " + fmt(q.opciones[resp]);
    }
    if (q.tipo === "verdadero_falso") {
      return "<strong>Tu respuesta:</strong> " + (resp ? "Verdadero" : "Falso");
    }
    if (q.tipo === "emparejamiento") {
      var mapa = resp.mapa || {};
      var out = '<ul class="pares-revision">';
      q.parejas.forEach(function (p, i) {
        var asignado = mapa[i];
        out += '<li class="' + (asignado === i ? "ok" : "ko") + '"><strong>' + esc(p.izq) + '</strong> → ' +
          (asignado != null ? esc(q.parejas[asignado].der) : "<em>sin asignar</em>") + '</li>';
      });
      return out + '</ul>';
    }
    if (q.tipo === "respuesta_corta") {
      var ev = evaluarClaves(q, resp.texto || "");
      return '<p class="texto-libre">' + (resp.texto ? esc(resp.texto) : "<em>Sin responder</em>") + '</p>' +
        '<div class="claves">' + ev.claves.map(function (k) {
          return '<span class="clave ' + (k.ok ? "clave-ok" : "clave-ko") + '">' + (k.ok ? "✓ " : "○ ") + esc(k.texto.replace(/\|/g, " / ")) + '</span>';
        }).join("") + '</div>';
    }
    return "";
  }

  function respuestaCorrecta(q) {
    if (q.tipo === "opcion_multiple" || q.tipo === "caso_practico") {
      return "<strong>Correcta:</strong> " + fmt(q.opciones[q.correcta]);
    }
    if (q.tipo === "verdadero_falso") {
      return "<strong>Correcta:</strong> " + (q.correcta ? "Verdadero" : "Falso");
    }
    return "";
  }

  /* --------------------------------- temario ------------------------------ */
  var filtroTemario = "";

  function vistaTemario() {
    var html =
      '<section class="temario">' +
        '<div class="seccion-cab">' +
          '<div>' +
            '<p class="eyebrow">Hoja de repaso</p>' +
            '<h1>Temario completo</h1>' +
            '<p>Los seis bloques de la oferta, con los conceptos, comandos y preguntas de entrevista que conviene tener preparados.</p>' +
          '</div>' +
          '<input type="search" class="buscador" id="buscador-temario" placeholder="Buscar concepto, comando o término…" value="' + esc(filtroTemario) + '">' +
        '</div>' +
        '<div class="indice">' + TEMARIO.bloques.map(function (b) {
          return '<button type="button" class="indice-item" data-action="ancla" data-target="bloque-' + b.id + '" style="--c:' + b.color + '">' + b.icono + " " + esc(b.nombre) + '</button>';
        }).join("") + '</div>' +
        '<div id="lista-apuntes">';

    TEMARIO.apuntes.forEach(function (a, idx) {
      var b = BLOQUE[a.bloque];
      html += '<article class="bloque-apunte" id="bloque-' + b.id + '" data-bloque="' + b.id + '" style="--c:' + b.color + '">' +
        '<header class="bloque-cab">' +
          '<span class="bloque-icono">' + b.icono + '</span>' +
          '<div><h2>' + esc(b.nombre) + '</h2><p>' + esc(b.resumen) + '</p></div>' +
          '<span class="bloque-num">0' + (idx + 1) + '</span>' +
        '</header>' +
        '<div class="bloque-grid">' +
          '<div class="apunte-puntos"><h3>Conceptos clave</h3><ul>' +
            a.puntos.map(function (p) { return '<li class="apunte-item">' + fmt(p) + '</li>'; }).join("") +
          '</ul></div>' +
          '<div class="apunte-lado">' +
            '<div class="apunte-caja"><h3>Comandos y consultas</h3>' +
              a.comandos.map(function (c) { return '<code class="cmd">' + esc(c) + '</code>'; }).join("") +
            '</div>' +
            '<div class="apunte-caja"><h3>Preguntas de entrevista</h3><ul class="preguntas">' +
              a.entrevista.map(function (p) { return '<li>' + esc(p) + '</li>'; }).join("") +
            '</ul></div>' +
          '</div>' +
        '</div>' +
      '</article>';
    });

    html += '</div></section>';
    $("#app").innerHTML = html;

    var buscador = $("#buscador-temario");
    if (buscador) {
      buscador.addEventListener("input", function () {
        filtroTemario = this.value;
        var t = norm(this.value);
        $$(".bloque-apunte").forEach(function (art) {
          var txt = norm(art.textContent);
          art.style.display = !t || txt.indexOf(t) !== -1 ? "" : "none";
        });
        $$(".apunte-item").forEach(function (li) {
          li.style.display = !t || norm(li.textContent).indexOf(t) !== -1 ? "" : "none";
        });
      });
    }
  }

  /* -------------------------------- cobertura ----------------------------- */
  function vistaCobertura() {
    var filas = {};
    TEMARIO.subtemas.forEach(function (s) { filas[s.id] = {}; });
    TESTS.forEach(function (t) {
      var c = cobertura(t);
      Object.keys(c.porSub).forEach(function (sid) { filas[sid][t.id] = c.porSub[sid]; });
    });

    var html =
      '<section class="cobertura">' +
        '<div class="seccion-cab"><div>' +
          '<p class="eyebrow">Trazabilidad del banco de preguntas</p>' +
          '<h1>Matriz de cobertura</h1>' +
          '<p>Cada pregunta está etiquetada con uno o varios subtemas. Esta tabla muestra cuántas preguntas dedica cada test a cada subtema: todos cubren el 100 % del temario.</p>' +
        '</div></div>' +
        '<div class="rejilla-cobertura">';

    TESTS.forEach(function (t) {
      var c = cobertura(t);
      html += '<div class="cob-card">' +
        '<span class="tipo-badge ' + TIPOS[t.tipo].clase + '">' + TIPOS[t.tipo].icono + " " + TIPOS[t.tipo].nombre + '</span>' +
        '<strong>' + esc(t.titulo) + '</strong>' +
        '<div class="cob-datos"><span>' + t.preguntas.length + ' preguntas</span><span>' + c.cubiertos + "/" + c.total + ' subtemas</span></div>' +
        '<div class="cob-pct ' + (c.pct === 100 ? "ok" : "") + '">' + Math.round(c.pct) + ' % cobertura</div>' +
        '</div>';
    });

    html += '</div><div class="tabla-wrap"><table class="tabla-cob"><thead><tr><th>Subtema</th>' +
      TESTS.map(function (t) { return '<th title="' + esc(t.titulo) + '">T' + numTest(t) + '</th>'; }).join("") +
      '</tr></thead><tbody>';

    TEMARIO.bloques.forEach(function (b) {
      html += '<tr class="fila-bloque"><td colspan="' + (TESTS.length + 1) + '">' + b.icono + " " + esc(b.nombre) + '</td></tr>';
      TEMARIO.subtemas.filter(function (s) { return s.bloque === b.id; }).forEach(function (s) {
        html += '<tr><td><span class="sub-nombre">' + esc(s.nombre) + '</span></td>' +
          TESTS.map(function (t) {
            var n = filas[s.id][t.id] || 0;
            return '<td class="' + (n ? "celda-ok" : "celda-vacia") + '">' + (n || "·") + '</td>';
          }).join("") + '</tr>';
      });
    });

    html += '</tbody></table></div>' +
      '<p class="nota-pie-tabla">La cobertura se calcula automáticamente a partir de las etiquetas de cada pregunta, no de una lista escrita a mano. Puedes verificarla con <code>node scripts/validar-cobertura.mjs</code>.</p>' +
      '</section>';

    $("#app").innerHTML = html;
  }

  /* ------------------------------- delegación ----------------------------- */
  document.addEventListener("click", function (e) {
    var el = e.target.closest("[data-action]");
    if (!el) return;
    var action = el.getAttribute("data-action");
    var testId = el.getAttribute("data-test");

    if (action === "temario") { ir("#/temario"); return; }
    if (action === "ancla") {
      var destino = document.getElementById(el.getAttribute("data-target"));
      if (destino) destino.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    if (action === "iniciar") {
      var qs = [];
      if (el.getAttribute("data-nuevo") === "1") qs.push("nuevo=1");
      ir("#/test/" + testId + (qs.length ? "?" + qs.join("&") : ""));
      return;
    }
    if (action === "reiniciar") {
      olvidarTest(testId);
      ir("#/test/" + testId + "?nuevo=1");
      return;
    }
    if (action === "falladas") { ir("#/test/" + testId + "?falladas=1"); return; }
    if (action === "borrar-todo") {
      if (window.confirm("¿Borrar todo tu progreso y el historial de intentos guardado en tu cuenta?")) {
        store = { sesiones: {}, historial: {}, ajustes: store.ajustes };
        if (enServidor) fetch(API + "/all", { method: "DELETE", credentials: "same-origin" }).catch(function () {});
        guardar();
        vistaInicio();
        toast("Progreso borrado.");
      }
      return;
    }
    if (action === "salir") { guardar(); return; }

    if (sesion) accionExamen(action, el);
  });

  document.addEventListener("input", function (e) {
    var el = e.target;
    if (el && el.classList.contains("respuesta-area") && sesion) {
      var qid = el.getAttribute("data-q");
      var r = sesion.respuestas[qid] || { texto: "", override: null };
      r.texto = el.value;
      r.corregida = false;
      sesion.respuestas[qid] = r;
      var btn = $('[data-action="comprobar-resp"]');
      if (btn) btn.disabled = !el.value.trim();
      var contador = el.parentNode.querySelector(".nota-mini");
      if (contador) contador.textContent = el.value.trim() ? el.value.trim().split(/\s+/).length + " palabras" : "Escribe al menos una idea";
    }
  });

  document.addEventListener("change", function (e) {
    var el = e.target;
    if (el && el.getAttribute("data-action") === "toggle-instant") {
      store.ajustes.instant = el.checked;
      if (sesion) sesion.instant = el.checked;
      guardar();
      if (sesion) pintarTest(); else vistaInicio();
    }
    if (el && el.id === "buscador-temario") filtroTemario = el.value;
  });

  document.addEventListener("keydown", function (e) {
    if ((e.key === "Enter" || e.key === " ") && e.target.classList && e.target.classList.contains("tarjeta-clic")) {
      e.preventDefault();
      e.target.click();
      return;
    }
    if (!sesion) return;
    var tag = (e.target.tagName || "").toLowerCase();
    if (tag === "textarea" || tag === "input") return;

    var accionable = e.target.closest && e.target.closest("[data-action]");
    if ((e.key === "Enter" || e.key === " ") && accionable && !/^(BUTTON|A)$/.test(accionable.tagName)) {
      e.preventDefault();
      accionable.click();
      return;
    }

    if (e.key === "ArrowRight") { e.preventDefault(); if (sesion.indice < sesion.qids.length - 1) { sesion.indice++; seleccionEmpareja = null; guardar(); pintarTest(); } }
    else if (e.key === "ArrowLeft") { e.preventDefault(); if (sesion.indice > 0) { sesion.indice--; seleccionEmpareja = null; guardar(); pintarTest(); } }
    else if (/^[1-9]$/.test(e.key)) {
      var q = preguntaActual();
      if (!q) return;
      var n = Number(e.key) - 1;
      if (tieneOpciones(q) && q.opciones[n] != null) responder(ordenOpciones(q)[n]);
      else if (q.tipo === "verdadero_falso" && n < 2) responder(n === 0);
    }
  });

  /* --------------------------------- tema --------------------------------- */
  function aplicarTema() {
    document.documentElement.setAttribute("data-theme", store.ajustes.tema || "dark");
    var btn = $("#btn-tema");
    if (btn) btn.textContent = (store.ajustes.tema === "dark") ? "☀" : "☾";
  }
  window.toggleTema = function () {
    store.ajustes.tema = store.ajustes.tema === "dark" ? "light" : "dark";
    guardar(); aplicarTema();
  };

  // La plataforma envía { type: "sim-theme", theme } cuando el usuario cambia su tema con "aplicar en las áreas"
  // (el servidor ya lo ha guardado en sus ajustes). Si llega antes de cargar el estado, se aplica después.
  var temaPlataforma = null;
  window.addEventListener("message", function (e) {
    if (e.origin !== location.origin || !e.data || e.data.type !== "sim-theme") return;
    temaPlataforma = e.data.theme === "dark" ? "dark" : "light";
    store.ajustes.tema = temaPlataforma;
    aplicarTema();
  });

  /* --------------------------------- inicio app ---------------------------- */
  cargar().then(function () {
    if (temaPlataforma) store.ajustes.tema = temaPlataforma;
    aplicarTema();
    window.addEventListener("hashchange", route);
    route();
  });
})();
