// Contenedor de la plataforma: menú lateral + área de trabajo.
// Cada módulo se carga en su propio iframe (se mantiene vivo al cambiar de área para no perder el estado).
// Vistas propias (sin iframe): Inicio, Glosario, Glosario interactivo y Multicloud (que contiene el terminal y los portales desplegados).
// Azure y "Azure desplegado" comparten la app /azure: antes de mostrar una de las dos se fija en el servidor qué
// mundo sirve /azure (azWorld: 'base' o 'tienda').
(function () {
  'use strict';
  var $ = function (s) { return document.querySelector(s); };
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); };
  document.querySelectorAll('[data-icon]').forEach(function (el) { el.innerHTML = window.ICONS[el.dataset.icon] || ''; });

  var MODULES = {
    inicio: { title: 'Inicio', icon: 'inicio' },
    glosario: { title: 'Glosario', icon: 'glosario', desc: 'Todas las siglas y términos técnicos de la oferta y de los simuladores, con su significado en inglés y en español y una explicación.' },
    'glosario-interactivo': { title: 'Glosario interactivo', icon: 'glosarioInteractivo', cls: 'gi',
      desc: 'Todas las palabras del glosario en óvalos de colores según el tema. Pasa el ratón por una para ver su definición.' },
    azure: { title: 'Azure', icon: 'azure', src: '/azure', azWorld: 'base', desc: 'Portal de Azure: suscripciones, grupos de recursos, recursos, RBAC, políticas, monitorización y costos.' },
    gcp: { title: 'Google Cloud', icon: 'gcp', src: '/gcp/', desc: 'Consola de Google Cloud: proyectos, 35 productos con CRUD completo y Cloud Shell.' },
    aws: { title: 'AWS', icon: 'aws', src: '/aws/', desc: 'Consola de AWS: cuentas, 20 regiones, EKS (Apigee Hybrid en 8 regiones), VPC, IAM/IRSA, Route 53, CloudWatch, costes y CloudShell con AWS CLI.' },
    terminal: { title: 'Comandos', icon: 'terminal', src: '/terminal', desc: 'Terminal DevOps/SRE: AKS/GKE, Kustomize, CI/CD, bases de datos e incidentes de producción.' },
    tests: { title: 'Tests', icon: 'tests', src: '/tests/', desc: 'Cinco tipos de test de entrevista con corrección, revisión y repaso de falladas.' },
    'azure-tienda': { title: 'Azure desplegado', icon: 'azure', cls: 'azure deployed', src: '/azure', azWorld: 'tienda', sync: true,
      desc: 'La empresa Tienda ya montada en Azure: aks-dev/pre/prod, tiendaregistry, Key Vault, redes, alertas, presupuestos y bloqueos. Para administrarla, no para crearla.' },
    'gcp-tienda': { title: 'Google Cloud desplegado', icon: 'gcp', cls: 'gcp deployed', src: '/gcpd/', sync: true,
      desc: 'La empresa Tienda ya montada en Google Cloud: proyectos tienda-dev/pre/prod con GKE, microservicios Go, RabbitMQ, MongoDB, Artifact Registry y Monitoring.' },
    multicloud: { title: 'Multicloud + comandos', icon: 'multicloud', azWorld: 'tienda',
      desc: 'Terminal junto a Azure y Google Cloud desplegados: az, gcloud y kubectl actúan sobre lo que ya existe y los portales reflejan los cambios.' },
  };
  var FEED_TAG = { azure: 'Azure', gcp: 'Google Cloud', aws: 'AWS', terminal: 'Comandos', tests: 'Tests', tienda: 'Desplegado' };
  var state = { user: null, current: null, summary: null, filter: '', azWorld: 'base', prefs: { theme: 'dark', themeSync: true } };

  function api(method, url, body) {
    return fetch(url, { method: method, headers: body ? { 'Content-Type': 'application/json' } : {}, body: body ? JSON.stringify(body) : undefined, credentials: 'same-origin' })
      .then(function (r) {
        if (r.status === 401) { location.href = '/login'; throw new Error('Sesión caducada'); }
        return r.json().then(function (j) { if (!r.ok) throw new Error(j.message || 'Error'); return j; });
      });
  }
  function toast(msg) {
    var t = $('#toast'); t.textContent = msg; t.classList.add('show');
    clearTimeout(t._h); t._h = setTimeout(function () { t.classList.remove('show'); }, 2600);
  }
  function initials(name) {
    return String(name || '?').split(/\s+/).filter(Boolean).slice(0, 2).map(function (w) { return w[0]; }).join('').toUpperCase();
  }
  function renderUser() {
    var u = state.user;
    $('#me-name').textContent = u.displayName;
    $('#me-user').textContent = '@' + u.username + ' · ' + u.cmdRole;
    $('#me-avatar').textContent = initials(u.displayName);
    $('#hello').textContent = 'Hola, ' + u.displayName.split(' ')[0];
  }

  // ---------------------------------------------------------------- navegación entre áreas
  // Crea un iframe que, al cargar, recibe el tema de la plataforma. Sin src se queda esperando (se asigna después).
  function makeFrame(title, src, holder, loadingText) {
    var loading = document.createElement('div');
    loading.className = 'frame-loading';
    loading.textContent = loadingText || 'Cargando ' + title + '…';
    holder.appendChild(loading);
    var fr = document.createElement('iframe');
    fr.title = title;
    fr.addEventListener('load', function () {
      if (!fr.getAttribute('src')) return;
      loading.remove();
      if (state.prefs.themeSync) postTheme(fr, window.PlatformTheme.applied);
    });
    holder.appendChild(fr);
    if (src) fr.src = src;
    return fr;
  }
  function sectionFor(mod) {
    var sec = document.getElementById('view-' + mod);
    if (sec) return sec;
    var m = MODULES[mod];
    sec = document.createElement('section');
    sec.id = 'view-' + mod;
    sec.setAttribute('aria-label', m.title);
    if (m.sync) {
      // Áreas desplegadas: antes de cargar el portal se le llevan los cambios hechos en el terminal.
      sec.className = 'deployed-area';
      sec.innerHTML = '<div class="deployed-bar"><span class="mod-ico ' + m.cls + '">' + window.ICONS[m.icon] + '</span>' +
        '<p><b>' + esc(m.title) + '</b> · empresa Tienda (dev, pre y prod). Es el mismo entorno que el terminal de Comandos: ' +
        'lo que cambies con <code>az</code>, <code>gcloud</code> o <code>kubectl</code> aparece aquí y al revés. ' +
        '<a href="#/multicloud">Trabajar con el terminal al lado</a></p></div><div class="deployed-frame"></div>';
      var fr = makeFrame(m.title, null, sec.querySelector('.deployed-frame'), 'Sincronizando con el terminal…');
      syncTerminal().then(function () { fr.src = m.src; });
    } else {
      makeFrame(m.title, m.src, sec);
    }
    $('#work').appendChild(sec);
    return sec;
  }
  // Fija en el servidor el mundo que sirve /azure (sólo si cambia).
  // Devuelve true si el mundo cambió: los iframes de Azure ya cargados con el otro mundo deben recargarse.
  function ensureAzWorld(w) {
    if (!w || state.azWorld === w) return Promise.resolve(false);
    return api('PUT', '/api/me/prefs', { azWorld: w }).then(function (r) { state.azWorld = r.azWorld || w; return true; });
  }
  // Sincroniza el terminal con los portales desplegados. Devuelve { azure, gcp, terminal }: cambios en cada lado.
  function syncTerminal() {
    return api('POST', '/api/cmd/sync').then(function (r) { return r.synced || {}; }, function () { return {}; });
  }
  var openSeq = 0;
  function open(mod, opts) {
    if (!MODULES[mod]) mod = 'inicio';
    var prev = state.current;
    state.current = mod;
    document.querySelectorAll('#nav a').forEach(function (a) {
      if (a.dataset.mod === mod) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
    });
    document.title = MODULES[mod].title + ' · Plataforma de simuladores';
    if (prev !== mod && !(opts && opts.silent)) api('PUT', '/api/me/prefs', { module: mod }).catch(function () {});
    var seq = ++openSeq;
    var existed = !!document.getElementById('view-' + mod);
    ensureAzWorld(MODULES[mod].azWorld).catch(function (e) { toast(e.message); return false; }).then(function (worldChanged) {
      if (seq !== openSeq) return; // el usuario ya cambió de área
      var sec = sectionFor(mod);
      if (worldChanged && existed) {
        // /azure sirve ahora otro mundo: se recarga el iframe de Azure de esta área
        if (mod === 'multicloud') Multicloud.azureWorldChanged();
        else { var af = sec.querySelector('iframe'); if (af && af.getAttribute('src')) sec._stale = true; }
      }
      document.querySelectorAll('#work > section').forEach(function (s) { s.hidden = s !== sec; });
      if (mod === 'inicio') loadSummary();
      else if (mod === 'glosario') Glossary.show();
      else if (mod === 'glosario-interactivo') GlossaryPills.show();
      else if (mod === 'multicloud') Multicloud.show();
      else {
        var fr = sec.querySelector('iframe');
        if (fr && sec._stale && fr.getAttribute('src')) { sec._stale = false; try { fr.contentWindow.location.reload(); } catch (e) {} }
        if (fr) setTimeout(function () { try { fr.contentWindow.focus(); } catch (e) {} }, 0);
      }
    });
  }
  // Un comando del terminal cambió un portal desplegado: si su área está abierta pero oculta, se recarga al volver.
  window.addEventListener('message', function (e) {
    if (e.origin !== location.origin || !e.data || e.data.type !== 'sim-cmd-done') return;
    var r = e.data.synced || {};
    [['azure', 'azure-tienda'], ['gcp', 'gcp-tienda']].forEach(function (x) {
      var sec = document.getElementById('view-' + x[1]);
      if (r[x[0]] && sec) sec._stale = true;
    });
  });
  function fromHash() { return (location.hash.match(/^#\/([a-z-]+)/) || [])[1]; }
  window.addEventListener('hashchange', function () { open(fromHash() || 'inicio'); });

  // ---------------------------------------------------------------- panel de inicio
  function stat(n, label) { return '<div class="stat"><b>' + esc(n == null ? '–' : n) + '</b><span>' + esc(label) + '</span></div>'; }
  function card(mod, inner) {
    var m = MODULES[mod];
    return '<article class="card"><div class="card-head"><span class="mod-ico ' + (m.cls || mod) + '">' + window.ICONS[m.icon] + '</span>' +
      '<div><h3>' + esc(m.title) + '</h3><p>' + esc(m.desc) + '</p></div></div>' + inner +
      '<a class="btn" href="#/' + mod + '">Abrir ' + esc(m.title) + '</a></article>';
  }
  function renderCards() {
    var s = state.summary.modules, html = '';
    var az = s.azure || {};
    html += card('azure', az.used
      ? '<div class="stats">' + stat(az.resources, 'recursos') + stat(az.resourceGroups, 'grupos') + stat(az.operations, 'operaciones tuyas') + '</div>'
      : '<p class="empty">Aún no has entrado. Al abrirlo se crea tu propio tenant de Azure con datos de ejemplo.</p>');
    var g = s.gcp || {};
    html += card('gcp', g.used
      ? '<div class="stats">' + stat(g.projects, 'proyectos') + stat(g.resources, 'recursos') + stat(g.operations, 'operaciones tuyas') + '</div>'
      : '<p class="empty">Aún no has entrado. Al abrirlo se crean tus proyectos de ejemplo.</p>');
    var w = s.aws || {};
    html += card('aws', w.used
      ? '<div class="stats">' + stat(w.resources, 'recursos') + stat(w.clusters, 'clústeres EKS') + stat(w.operations, 'operaciones tuyas') + '</div>'
      : '<p class="empty">Aún no has entrado. Al abrirlo se crea tu cuenta de AWS de ejemplo (Apigee Hybrid sobre EKS en 8 regiones).</p>');
    var t = s.terminal || {};
    html += card('terminal', t.used
      ? '<div class="stats">' + stat(t.commands, 'comandos') + stat(t.incidents, 'incidentes resueltos') + stat(t.tasks, 'tareas hechas') + '</div>'
      : '<p class="empty">Aún no has ejecutado comandos. Tu rol en el terminal es <b>' + esc(t.role || state.user.cmdRole) + '</b>.</p>');
    var x = s.tests || {};
    html += card('tests', x.used
      ? '<div class="stats">' + stat(x.attempts, 'intentos') + stat(x.best == null ? null : x.best + ' %', 'mejor nota') + stat(x.avg == null ? null : x.avg + ' %', 'media') + '</div>'
      : '<p class="empty">Aún no has terminado ningún test.</p>');
    var d = s.tienda || {};
    html += card('azure-tienda', d.azure
      ? '<div class="stats">' + stat(d.azure.resources, 'recursos') + stat(d.azure.clusters, 'clústeres AKS') + stat(d.azure.operations, 'operaciones tuyas') + '</div>'
      : '<p class="empty">Al abrirlo se crea tu copia de la empresa Tienda en Azure, ya desplegada.</p>');
    html += card('gcp-tienda', d.gcp
      ? '<div class="stats">' + stat(d.gcp.projects, 'proyectos') + stat(d.gcp.resources, 'recursos') + stat(d.gcp.operations, 'operaciones tuyas') + '</div>'
      : '<p class="empty">Al abrirlo se crea tu copia de la empresa Tienda en Google Cloud, ya desplegada.</p>');
    html += card('multicloud', '<p class="empty">El terminal a la izquierda y el portal que elijas a la derecha. Prueba <code>az aks scale</code> o <code>kubectl scale</code> y mira cómo cambia el portal.</p>');
    html += card('glosario', '<div class="stats">' + stat(window.GLOSSARY.length, 'términos') + stat(Object.keys(window.GLOSSARY_CATS).length, 'temas') +
      stat(window.GLOSSARY.filter(function (g) { return g.en; }).length, 'con nombre en inglés') + '</div>');
    html += card('glosario-interactivo', '<p class="empty">Las ' + window.GLOSSARY.length + ' palabras de un vistazo, cada tema con su color. La definición aparece al pasar el ratón.</p>');
    $('#cards').innerHTML = html;
  }
  var fmtDate = new Intl.DateTimeFormat('es', { dateStyle: 'short', timeStyle: 'short' });
  function renderFeed() {
    var items = state.summary.activity.filter(function (a) { return !state.filter || a.module === state.filter; });
    if (!items.length) {
      $('#feed').innerHTML = '<li class="feed-empty">' + (state.filter ? 'Sin actividad en esta área todavía.' : 'Todavía no hay actividad. Crea, edita o borra algo en cualquier área y aparecerá aquí.') + '</li>';
      return;
    }
    $('#feed').innerHTML = items.map(function (a) {
      var txt = a.module === 'terminal' ? '<code>' + esc(a.text) + '</code>' : esc(a.text);
      var d = new Date(a.ts);
      return '<li><span class="tag ' + a.module + '">' + esc(FEED_TAG[a.module] || a.module) + '</span>' +
        '<span class="what' + (a.ok ? '' : ' fail') + '" title="' + esc(a.text) + '">' + txt + '</span>' +
        '<time datetime="' + esc(a.ts) + '">' + (isNaN(d) ? '' : fmtDate.format(d)) + '</time></li>';
    }).join('');
  }
  function loadSummary() {
    api('GET', '/api/me/summary').then(function (s) { state.summary = s; renderCards(); renderFeed(); }).catch(function (e) { toast(e.message); });
  }
  $('#filters').addEventListener('click', function (e) {
    var b = e.target.closest('.chip'); if (!b) return;
    state.filter = b.dataset.f;
    document.querySelectorAll('#filters .chip').forEach(function (c) { c.setAttribute('aria-pressed', String(c === b)); });
    if (state.summary) renderFeed();
  });

  // ---------------------------------------------------------------- tema: claro / oscuro / según el sistema
  // La preferencia se guarda en la cuenta del usuario (user_prefs: theme, themeSync). Con themeSync activo se aplica
  // también a las áreas: Azure lee la cookie "theme"; Google Cloud y Tests se actualizan en la base de datos (servidor)
  // y, si ya están abiertas, reciben un postMessage { type: 'sim-theme', theme } para cambiar sin recargar.
  var THEME_LABEL = { light: 'Claro', dark: 'Oscuro', system: 'Sistema' };
  var THEME_ICON = { light: 'sun', dark: 'moon', system: 'monitor' };
  var NEXT_THEME = { light: 'dark', dark: 'system', system: 'light' };
  function renderThemeBtn() {
    var p = state.prefs.theme, b = $('#btn-theme');
    b.querySelector('[data-slot="ico"]').innerHTML = window.ICONS[THEME_ICON[p]];
    b.querySelector('.txt').textContent = 'Tema: ' + THEME_LABEL[p];
    b.title = 'Tema: ' + THEME_LABEL[p] + ' (clic para cambiar a ' + THEME_LABEL[NEXT_THEME[p]].toLowerCase() + ')';
  }
  function postTheme(fr, applied) {
    try { fr.contentWindow.postMessage({ type: 'sim-theme', theme: applied }, location.origin); } catch (e) {}
  }
  function syncFrames(applied) {
    if (!state.prefs.themeSync) return;
    document.cookie = 'theme=' + applied + '; path=/; max-age=31536000; samesite=lax';
    try { localStorage.setItem('azure-sim-theme', applied); } catch (e) {}
    document.querySelectorAll('#work iframe').forEach(function (fr) { postTheme(fr, applied); });
  }
  // Aplica, guarda en la cuenta y propaga a las áreas. sync (opcional) cambia también "aplicar en las áreas".
  function setTheme(pref, sync) {
    state.prefs.theme = pref;
    if (typeof sync === 'boolean') state.prefs.themeSync = sync;
    var applied = window.PlatformTheme.apply(pref);
    renderThemeBtn();
    syncFrames(applied); // la cookie de Azure antes que nada; GCP/Tests ya abiertos cambian al momento
    return api('PUT', '/api/me/prefs', { theme: pref, themeSync: state.prefs.themeSync, appliedTheme: applied });
  }
  $('#btn-theme').addEventListener('click', function () {
    var next = NEXT_THEME[state.prefs.theme];
    setTheme(next).then(function () { toast('Tema: ' + THEME_LABEL[next] + (next === 'system' ? ' (' + (window.PlatformTheme.applied === 'dark' ? 'oscuro' : 'claro') + ')' : '')); })
      .catch(function (e) { toast(e.message); });
  });
  // Con "Según el sistema", si el sistema operativo cambia de claro a oscuro se sigue el cambio.
  window.PlatformTheme.onSystemChange(function (applied) {
    if (!state.prefs.themeSync) return;
    syncFrames(applied);
    api('PUT', '/api/me/prefs', { appliedTheme: applied }).catch(function () {});
  });

  // ---------------------------------------------------------------- menú lateral
  var app = $('#app');
  function setCollapsed(c) {
    app.classList.toggle('collapsed', c);
    $('#btn-collapse').setAttribute('aria-expanded', String(!c));
    $('#btn-collapse').title = c ? 'Expandir menú' : 'Contraer menú';
    try { localStorage.setItem('plataforma.collapsed', c ? '1' : '0'); } catch (e) {}
  }
  $('#btn-collapse').addEventListener('click', function () { setCollapsed(!app.classList.contains('collapsed')); });
  try { setCollapsed(localStorage.getItem('plataforma.collapsed') === '1'); } catch (e) {}

  $('#btn-reload').addEventListener('click', function () {
    if (state.current === 'inicio') return loadSummary();
    document.querySelectorAll('#view-' + state.current + ' iframe').forEach(function (fr) {
      if (!fr.getAttribute('src')) return;
      try { fr.contentWindow.location.reload(); } catch (e) { fr.src = fr.src; }
    });
  });
  $('#btn-logout').addEventListener('click', function () {
    api('POST', '/api/auth/logout').finally(function () { location.href = '/login'; });
  });

  // ---------------------------------------------------------------- perfil
  var dlg = $('#dlg-profile'), form = $('#form-profile');
  $('#btn-me').addEventListener('click', function () {
    form.reset();
    $('#p-user').value = state.user.username;
    $('#p-name').value = state.user.displayName;
    $('#p-role').value = state.user.cmdRole;
    form.elements.theme.value = state.prefs.theme;
    $('#p-sync').checked = state.prefs.themeSync;
    $('#p-error').textContent = '';
    dlg._saved = false;
    dlg.showModal();
  });
  $('#p-cancel').addEventListener('click', function () { dlg.close(); });
  // Vista previa del tema mientras el diálogo está abierto; si se cierra sin guardar se vuelve al tema guardado.
  form.addEventListener('change', function (e) {
    if (e.target.name === 'theme') window.PlatformTheme.apply(e.target.value, false);
  });
  dlg.addEventListener('close', function () {
    if (!dlg._saved) window.PlatformTheme.apply(state.prefs.theme, false);
  });
  form.addEventListener('submit', function (e) {
    e.preventDefault();
    var body = { displayName: $('#p-name').value.trim(), cmdRole: $('#p-role').value };
    if ($('#p-new').value) { body.password = $('#p-new').value; body.currentPassword = $('#p-cur').value; }
    $('#p-save').disabled = true;
    api('PUT', '/api/auth/profile', body).then(function (r) {
      var roleChanged = r.user.cmdRole !== state.user.cmdRole, nameChanged = r.user.displayName !== state.user.displayName;
      var theme = form.elements.theme.value || state.prefs.theme, sync = $('#p-sync').checked;
      var themeChanged = theme !== state.prefs.theme || sync !== state.prefs.themeSync;
      state.user = r.user; renderUser();
      if (themeChanged) setTheme(theme, sync).catch(function (err) { toast(err.message); });
      dlg._saved = true; dlg.close(); toast('Perfil actualizado');
      // El terminal y Azure muestran el rol/nombre: se recargan si ya estaban abiertos.
      if (roleChanged) document.querySelectorAll('#view-terminal iframe, iframe.is-terminal').forEach(function (t) { t.contentWindow.location.reload(); });
      if (nameChanged) { var a = document.querySelector('#view-' + (state.azWorld === 'tienda' ? 'azure-tienda' : 'azure') + ' iframe'); if (a) a.contentWindow.location.reload(); }
      if (state.current === 'inicio') loadSummary();
    }).catch(function (err) { $('#p-error').textContent = err.message; }).finally(function () { $('#p-save').disabled = false; });
  });

  // ---------------------------------------------------------------- glosario
  var Glossary = (function () {
    var CATS = window.GLOSSARY_CATS, ALL = window.GLOSSARY.slice();
    var g = { q: '', cat: '', order: 'normal', built: false };
    var norm = function (s) { return String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase(); };
    ALL.forEach(function (e, i) {
      e._id = 'g-' + i;
      e._i = i;
      e._key = norm(e.t).replace(/^[^a-z0-9]+/, '');
      e._name = norm([e.t, e.en, e.es].join(' '));
      e._hay = norm([e.t, e.en, e.es, e.d, e.ej, CATS[e.c]].join(' '));
      e._letter = /[a-z]/.test(e._key[0]) ? e._key[0].toUpperCase() : '#';
    });
    // ALL queda en el orden original del fichero (vista «Normal»); AZ es la copia alfabética.
    var AZ = ALL.slice().sort(function (a, b) { return a._key.localeCompare(b._key, 'es'); });

    function build() {
      if (g.built) return;
      g.built = true;
      var chips = '<button class="chip" type="button" data-cat="" aria-pressed="true">Todos <span class="n">' + ALL.length + '</span></button>';
      Object.keys(CATS).forEach(function (k) {
        var n = ALL.filter(function (e) { return e.c === k; }).length;
        chips += '<button class="chip" type="button" data-cat="' + k + '" aria-pressed="false">' + esc(CATS[k]) + ' <span class="n">' + n + '</span></button>';
      });
      $('#g-cats').innerHTML = chips;
      $('#g-cats').addEventListener('click', function (e) {
        var b = e.target.closest('.chip'); if (!b) return;
        setCat(b.dataset.cat);
        render();
      });
      var t;
      $('#g-q').addEventListener('input', function () { clearTimeout(t); t = setTimeout(function () { g.q = $('#g-q').value; render(); }, 120); });
      document.querySelectorAll('#view-glosario [data-order]').forEach(function (b) {
        b.addEventListener('click', function () {
          g.order = b.dataset.order;
          document.querySelectorAll('#view-glosario [data-order]').forEach(function (x) { x.setAttribute('aria-pressed', String(x === b)); });
          render();
        });
      });
      $('#g-letters').addEventListener('click', function (e) {
        var a = e.target.closest('a[data-letter]'); if (!a) return;
        e.preventDefault();
        var el = document.getElementById('g-letter-' + a.dataset.letter);
        if (el) el.scrollIntoView({ block: 'start', behavior: 'smooth' });
      });
      // "Ver también": busca ese término
      $('#g-list').addEventListener('click', function (e) {
        var r = e.target.closest('[data-goto]'); if (!r) return;
        $('#g-q').value = r.dataset.goto; g.q = r.dataset.goto;
        setCat('');
        render();
        $('#view-glosario').scrollTop = 0;
      });
      render();
    }
    function setCat(cat) {
      g.cat = cat;
      document.querySelectorAll('#g-cats .chip').forEach(function (c) { c.setAttribute('aria-pressed', String(c.dataset.cat === cat)); });
    }
    // Resalta las palabras buscadas (sin distinguir tildes ni mayúsculas) sobre el texto ya escapado.
    function hl(text, words) {
      var src = String(text || '');
      if (!words.length) return esc(src);
      var n = norm(src), marks = [];
      words.forEach(function (w) {
        var i = n.indexOf(w);
        while (w.length > 1 && i >= 0) { marks.push([i, i + w.length]); i = n.indexOf(w, i + w.length); }
      });
      if (!marks.length) return esc(src);
      marks.sort(function (a, b) { return a[0] - b[0]; });
      var out = '', pos = 0;
      marks.forEach(function (m) {
        if (m[0] < pos) return;
        out += esc(src.slice(pos, m[0])) + '<mark>' + esc(src.slice(m[0], m[1])) + '</mark>';
        pos = m[1];
      });
      return out + esc(src.slice(pos));
    }
    function entry(e, words) {
      var full = e.en && e.es ? e.en + ' – ' + e.es : (e.en || e.es || '');
      var html = '<article class="g-item" id="' + e._id + '"><h3><span class="g-term">' + hl(e.t, words) + '</span>' +
        (full ? ' <span class="g-full">(' + hl(full, words) + ')</span>' : '') + '</h3>' +
        '<span class="g-cat ' + e.c + '">' + esc(CATS[e.c]) + '</span>' +
        '<p>' + hl(e.d, words) + '</p>';
      if (e.ej) html += '<p class="g-ej"><span>Ejemplo</span><code>' + esc(e.ej) + '</code></p>';
      if (e.v && e.v.length) html += '<p class="g-rel">Ver también: ' + e.v.map(function (v) { return '<button type="button" class="g-link" data-goto="' + esc(v) + '">' + esc(v) + '</button>'; }).join(' ') + '</p>';
      return html + '</article>';
    }
    function render() {
      var words = norm(g.q).split(/\s+/).filter(Boolean);
      var list = (g.order === 'normal' ? ALL : AZ).filter(function (e) {
        if (g.cat && e.c !== g.cat) return false;
        return words.every(function (w) { return e._hay.indexOf(w) >= 0; });
      });
      if (words.length) {
        // Primero los términos cuyo nombre coincide con lo buscado; después los que lo mencionan en la explicación.
        var q = words.join(' ');
        var rank = function (e) { var k = norm(e.t); return k === q ? 0 : k.indexOf(q) === 0 ? 1 : e._name.indexOf(q) >= 0 ? 2 : 3; };
        list = list.slice().sort(function (a, b) { return rank(a) - rank(b) || (g.order === 'normal' ? a._i - b._i : a._key.localeCompare(b._key, 'es')); });
      }
      $('#g-count').textContent = list.length + (list.length === 1 ? ' término' : ' términos');
      var html = '', letters = {};
      if (!list.length) html = '<p class="g-empty">Ningún término coincide con la búsqueda.</p>';
      else if (g.order === 'cat') {
        Object.keys(CATS).forEach(function (k) {
          var items = list.filter(function (e) { return e.c === k; });
          if (items.length) html += '<section class="g-group"><h2>' + esc(CATS[k]) + ' <span>' + items.length + '</span></h2>' + items.map(function (e) { return entry(e, words); }).join('') + '</section>';
        });
      } else if (words.length || g.order === 'normal') {
        html = list.map(function (e) { return entry(e, words); }).join('');
      } else {
        var cur = null;
        list.forEach(function (e) {
          if (e._letter !== cur) {
            if (cur) html += '</section>';
            cur = e._letter; letters[cur] = true;
            html += '<section class="g-group"><h2 id="g-letter-' + cur + '">' + cur + '</h2>';
          }
          html += entry(e, words);
        });
        html += '</section>';
      }
      $('#g-list').innerHTML = html;
      var showLetters = g.order === 'az' && !words.length;
      $('#g-letters').hidden = !showLetters;
      if (showLetters) {
        $('#g-letters').innerHTML = '#ABCDEFGHIJKLMNOPQRSTUVWXYZ'.split('').map(function (l) {
          return letters[l] ? '<a href="#" data-letter="' + l + '">' + l + '</a>' : '<span aria-hidden="true">' + l + '</span>';
        }).join('');
      }
    }
    return { show: function () { build(); setTimeout(function () { $('#g-q').focus({ preventScroll: true }); }, 0); } };
  })();

  // ---------------------------------------------------------------- glosario interactivo
  // Todas las palabras en óvalos coloreados por tema; al pasar el ratón (o con el foco) una burbuja muestra la definición.
  // Un clic fija la burbuja (útil en pantallas táctiles); Escape u otro clic la cierran. Al hacer scroll sigue a la palabra.
  var GlossaryPills = (function () {
    var CATS = window.GLOSSARY_CATS;
    var norm = function (s) { return String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase(); };
    var ALL = window.GLOSSARY.map(function (e, i) {
      return { e: e, i: i, key: norm(e.t).replace(/^[^a-z0-9]+/, ''), hay: norm([e.t, e.en, e.es].join(' ')) };
    }).sort(function (a, b) { return a.key.localeCompare(b.key, 'es'); });
    var s = { q: '', cat: '', built: false, pinned: null, shown: null };
    var tip;

    function build() {
      if (s.built) return;
      s.built = true;
      tip = $('#gi-tip');
      var chips = '<button class="chip" type="button" data-cat="" aria-pressed="true">Todos <span class="n">' + ALL.length + '</span></button>';
      Object.keys(CATS).forEach(function (k) {
        var n = ALL.filter(function (x) { return x.e.c === k; }).length;
        chips += '<button class="chip gi-c-' + k + '" type="button" data-cat="' + k + '" aria-pressed="false"><span class="gi-dot" aria-hidden="true"></span>' +
          esc(CATS[k]) + ' <span class="n">' + n + '</span></button>';
      });
      $('#gi-legend').innerHTML = chips;
      $('#gi-legend').addEventListener('click', function (ev) {
        var b = ev.target.closest('.chip'); if (!b) return;
        s.cat = b.dataset.cat;
        document.querySelectorAll('#gi-legend .chip').forEach(function (c) { c.setAttribute('aria-pressed', String(c === b)); });
        render();
      });
      var t;
      $('#gi-q').addEventListener('input', function () { clearTimeout(t); t = setTimeout(function () { s.q = $('#gi-q').value; render(); }, 100); });

      var cloud = $('#gi-cloud');
      cloud.addEventListener('mouseover', function (ev) { var p = ev.target.closest('.gi-pill'); if (p && !s.pinned) showTip(p); });
      cloud.addEventListener('mouseout', function (ev) {
        var p = ev.target.closest('.gi-pill');
        if (p && !s.pinned && !p.contains(ev.relatedTarget)) hideTip();
      });
      cloud.addEventListener('focusin', function (ev) { var p = ev.target.closest('.gi-pill'); if (p) { s.pinned = null; showTip(p); } });
      cloud.addEventListener('focusout', function () { if (!s.pinned) hideTip(); });
      cloud.addEventListener('click', function (ev) {
        var p = ev.target.closest('.gi-pill'); if (!p) return;
        if (s.pinned === p) { s.pinned = null; hideTip(); return; }
        s.pinned = p; showTip(p);
      });
      document.addEventListener('keydown', function (ev) { if (ev.key === 'Escape' && s.shown) { s.pinned = null; hideTip(); } });
      document.addEventListener('click', function (ev) { if (s.pinned && !ev.target.closest('.gi-pill')) { s.pinned = null; hideTip(); } });
      $('#view-glosario-interactivo').addEventListener('scroll', function () { if (s.shown) place(s.shown); }, { passive: true });
      window.addEventListener('resize', function () { if (s.shown) place(s.shown); });
      render();
    }
    function render() {
      hideTip(); s.pinned = null;
      var q = norm(s.q).trim();
      var list = ALL.filter(function (x) { return (!s.cat || x.e.c === s.cat) && (!q || x.hay.indexOf(q) >= 0); });
      $('#gi-count').textContent = list.length + (list.length === 1 ? ' palabra' : ' palabras');
      $('#gi-cloud').innerHTML = list.length
        ? list.map(function (x) {
          return '<button type="button" class="gi-pill gi-c-' + x.e.c + '" data-i="' + x.i + '" aria-describedby="gi-tip">' + esc(x.e.t) + '</button>';
        }).join('')
        : '<p class="g-empty">Ninguna palabra coincide con el filtro.</p>';
    }
    function showTip(p) {
      var e = window.GLOSSARY[+p.dataset.i];
      var full = e.en && e.es ? e.en + ' – ' + e.es : (e.en || e.es || '');
      tip.className = 'gi-tip gi-c-' + e.c;
      tip.innerHTML = '<div class="gi-tip-head"><b>' + esc(e.t) + '</b>' + (full ? '<span>' + esc(full) + '</span>' : '') + '</div>' +
        '<span class="gi-tip-cat"><span class="gi-dot" aria-hidden="true"></span>' + esc(CATS[e.c]) + '</span>' +
        '<p>' + esc(e.d) + '</p>' +
        (e.ej ? '<p class="gi-tip-ej"><span>Ejemplo</span><code>' + esc(e.ej) + '</code></p>' : '');
      tip.hidden = false;
      document.querySelectorAll('#gi-cloud .gi-pill[aria-expanded]').forEach(function (x) { x.removeAttribute('aria-expanded'); });
      if (s.pinned === p) p.setAttribute('aria-expanded', 'true');
      s.shown = p;
      place(p);
    }
    // Coloca la burbuja debajo de la palabra (o encima si no cabe), sin salirse de la ventana.
    function place(p) {
      var r = p.getBoundingClientRect(), m = 10;
      tip.style.left = '0px'; tip.style.top = '0px';
      var w = tip.offsetWidth, h = tip.offsetHeight;
      var below = r.bottom + h + m + 8 <= window.innerHeight || r.top - h - m - 8 < 0;
      var top = below ? r.bottom + m : r.top - h - m;
      var left = Math.min(Math.max(8, r.left + r.width / 2 - w / 2), window.innerWidth - w - 8);
      tip.style.left = left + 'px';
      tip.style.top = Math.max(8, top) + 'px';
      tip.style.setProperty('--arrow-x', Math.min(Math.max(14, r.left + r.width / 2 - left), w - 14) + 'px');
      tip.classList.toggle('above', !below);
    }
    function hideTip() {
      if (!tip) return;
      tip.hidden = true;
      if (s.shown) s.shown.removeAttribute('aria-expanded');
      s.shown = null;
    }
    return { show: function () { build(); setTimeout(function () { $('#gi-q').focus({ preventScroll: true }); }, 0); }, hide: hideTip };
  })();

  // ---------------------------------------------------------------- Multicloud: terminal + portales desplegados
  var Multicloud = (function () {
    var mc = { built: false, view: 'azure', frames: {}, term: null };
    var CHEATS = [
      ['Antes de nada', [
        ['az login', 'Inicia sesión en Azure (suscripción tienda-sub-001)'],
        ['gcloud auth login', 'Inicia sesión en Google Cloud'],
        ['kubectl config get-contexts', 'Clústeres con credenciales descargadas'],
      ]],
      ['Azure · AKS', [
        ['az aks list -o table', 'Los clústeres aks-dev, aks-pre y aks-prod'],
        ['az aks show -g rg-tienda-dev -n aks-dev -o table', 'Detalle de aks-dev'],
        ['az aks scale -g rg-tienda-dev -n aks-dev --node-count 3', 'Escala aks-dev y mira el portal'],
        ['az aks get-upgrades -g rg-tienda-dev -n aks-dev -o table', 'Versiones a las que se puede actualizar'],
        ['az aks get-credentials -g rg-tienda-pre -n aks-pre', 'Credenciales de aks-pre para kubectl'],
        ['az acr repository list -n tiendaregistry -o table', 'Imágenes del registro'],
      ]],
      ['Google Cloud · GKE', [
        ['gcloud config set project tienda-dev', 'Elige el proyecto'],
        ['gcloud container clusters list', 'El clúster del proyecto'],
        ['gcloud container clusters resize gke-dev --num-nodes 4 --region europe-west1 --quiet', 'Redimensiona gke-dev y mira la consola'],
        ['gcloud container clusters get-credentials gke-dev --region europe-west1', 'Credenciales de gke-dev'],
      ]],
      ['kubectl en los dos clústeres', [
        ['kubectl config use-context gke-dev', 'Trabaja en gke-dev'],
        ['kubectl -n microservices get deploy', 'Microservicios Go de gke-dev'],
        ['kubectl -n microservices scale deploy go-orders --replicas=4', 'Escala go-orders: lo verás en Cargas de trabajo de GKE'],
        ['kubectl config use-context aks-dev', 'Trabaja en aks-dev'],
        ['kubectl get pods -A', 'Todos los pods (en el portal: AKS → Espacios de nombres)'],
        ['kubectl -n backend scale deploy php-api --replicas=3', 'Más pods en el namespace backend'],
      ]],
    ];

    function status(msg) { $('#mc-status').textContent = msg || ''; }
    function describe(r) {
      var parts = [];
      if (r.terminal) parts.push(r.terminal + (r.terminal > 1 ? ' cambios' : ' cambio') + ' de los portales aplicados en el terminal');
      if (r.azure) parts.push(r.azure + (r.azure > 1 ? ' recursos actualizados' : ' recurso actualizado') + ' en Azure');
      if (r.gcp) parts.push(r.gcp + (r.gcp > 1 ? ' recursos actualizados' : ' recurso actualizado') + ' en Google Cloud');
      return parts.join(' · ');
    }
    function reloadFrame(view) {
      var f = mc.frames[view]; if (!f) return;
      f.stale = false;
      try { f.iframe.contentWindow.location.reload(); } catch (e) { f.iframe.src = f.iframe.src; }
    }
    function frame(view) {
      if (mc.frames[view]) return mc.frames[view];
      var holder = document.createElement('div');
      holder.className = 'mc-frame';
      $('#mc-portal').appendChild(holder);
      var fr = makeFrame(view === 'azure' ? 'Azure desplegado' : 'Google Cloud desplegado', view === 'azure' ? '/azure' : '/gcpd/', holder);
      mc.frames[view] = { holder: holder, iframe: fr, stale: false };
      // La primera vez que se abre un portal se crea su mundo: se alinea con el terminal y se recarga si hubo cambios.
      fr.addEventListener('load', function first() {
        fr.removeEventListener('load', first);
        syncTerminal().then(function (r) { if (r[view]) reloadFrame(view); });
      });
      return mc.frames[view];
    }
    function setView(view) {
      mc.view = view;
      try { localStorage.setItem('plataforma.mc.view', view); } catch (e) {}
      document.querySelectorAll('#mc-view [data-view]').forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.view === view)); });
      $('#mc-body').classList.toggle('term-only', view === 'none');
      if (view !== 'none') frame(view);
      Object.keys(mc.frames).forEach(function (k) { mc.frames[k].holder.hidden = k !== view; });
      if (mc.frames[view] && mc.frames[view].stale) reloadFrame(view);
    }
    function toggleCheats(show) {
      $('#mc-cheats').hidden = !show;
      $('#mc-cheats-btn').setAttribute('aria-expanded', String(show));
      $('#mc-body').classList.toggle('with-cheats', show);
    }
    function runInTerminal(cmd) {
      try { mc.term.contentWindow.postMessage({ type: 'sim-run', cmd: cmd }, location.origin); mc.term.contentWindow.focus(); } catch (e) {}
    }
    function build() {
      if (mc.built) return;
      mc.built = true;
      mc.term = makeFrame('Terminal', '/terminal?mc=1', $('#mc-term'), 'Preparando el terminal…');
      mc.term.classList.add('is-terminal');
      var cheats = '<div class="mc-cheats-head"><b>Comandos útiles</b><button type="button" class="icon-btn" id="mc-cheats-close" aria-label="Cerrar comandos útiles">×</button></div>' +
        '<p class="mc-cheats-note">Haz clic en un comando para escribirlo en el terminal. El terminal y los portales comparten los mismos clústeres: aks-* en los grupos rg-tienda-* y gke-* en los proyectos tienda-*.</p>';
      CHEATS.forEach(function (grp) {
        cheats += '<h4>' + esc(grp[0]) + '</h4><ul>' + grp[1].map(function (c) {
          return '<li><button type="button" class="mc-cmd" data-cmd="' + esc(c[0]) + '"><code>' + esc(c[0]) + '</code><span>' + esc(c[1]) + '</span></button></li>';
        }).join('') + '</ul>';
      });
      $('#mc-cheats').innerHTML = cheats;
      $('#mc-cheats').addEventListener('click', function (e) {
        var b = e.target.closest('.mc-cmd');
        if (b) return runInTerminal(b.dataset.cmd);
        if (e.target.closest('#mc-cheats-close')) toggleCheats(false);
      });
      $('#mc-cheats-btn').addEventListener('click', function () { toggleCheats($('#mc-cheats').hidden); });
      document.querySelectorAll('#mc-view [data-view]').forEach(function (b) { b.addEventListener('click', function () { setView(b.dataset.view); }); });
      $('#mc-sync').addEventListener('click', function () {
        status('Sincronizando…');
        syncTerminal().then(function (r) {
          status((r.azure || r.gcp || r.terminal) ? 'Sincronizado: ' + describe(r) : 'Todo estaba ya sincronizado.');
          if (r.azure) reloadFrame('azure');
          if (r.gcp) reloadFrame('gcp');
        });
      });
      try { $('#mc-auto').checked = localStorage.getItem('plataforma.mc.auto') !== '0'; } catch (e) {}
      $('#mc-auto').addEventListener('change', function () { try { localStorage.setItem('plataforma.mc.auto', $('#mc-auto').checked ? '1' : '0'); } catch (e) {} });
      // Ancho del terminal: arrastrando el separador o con las flechas del teclado
      var body = $('#mc-body'), split = $('#mc-split'), width = 45;
      var setW = function (pct) {
        width = Math.max(22, Math.min(78, pct));
        body.style.setProperty('--mc-term-w', width + '%');
        split.setAttribute('aria-valuenow', String(Math.round(width)));
        try { localStorage.setItem('plataforma.mc.w', String(Math.round(width))); } catch (e) {}
      };
      split.setAttribute('aria-valuemin', '22');
      split.setAttribute('aria-valuemax', '78');
      try { setW(Number(localStorage.getItem('plataforma.mc.w')) || 45); } catch (e) { setW(45); }
      split.addEventListener('pointerdown', function (e) {
        e.preventDefault();
        split.setPointerCapture(e.pointerId);
        body.classList.add('dragging');
        var rect = body.getBoundingClientRect();
        var move = function (ev) { setW((ev.clientX - rect.left) / rect.width * 100); };
        var up = function () { body.classList.remove('dragging'); split.removeEventListener('pointermove', move); split.removeEventListener('pointerup', up); };
        split.addEventListener('pointermove', move);
        split.addEventListener('pointerup', up);
      });
      split.addEventListener('keydown', function (e) {
        if (e.key === 'ArrowLeft') { e.preventDefault(); setW(width - 3); }
        if (e.key === 'ArrowRight') { e.preventDefault(); setW(width + 3); }
      });
      var v = 'azure';
      try { v = localStorage.getItem('plataforma.mc.view') || 'azure'; } catch (e) {}
      setView(['azure', 'gcp', 'none'].indexOf(v) >= 0 ? v : 'azure');
    }
    // Cualquier terminal (el de Multicloud o el de Comandos) avisa tras cada comando de lo que se sincronizó.
    window.addEventListener('message', function (e) {
      if (e.origin !== location.origin || !e.data || e.data.type !== 'sim-cmd-done' || !mc.built) return;
      var r = e.data.synced || {};
      if (!(r.azure || r.gcp || r.terminal)) return;
      if (mc.term && e.source === mc.term.contentWindow) status(describe(r));
      ['azure', 'gcp'].forEach(function (view) {
        var f = mc.frames[view];
        if (!r[view] || !f) return;
        if (view === mc.view && state.current === 'multicloud' && $('#mc-auto').checked) reloadFrame(view);
        else f.stale = true; // se recarga al volver a mostrarlo
      });
    });
    function show() {
      build();
      if (mc.frames[mc.view] && mc.frames[mc.view].stale) reloadFrame(mc.view);
      setTimeout(function () { try { mc.term.contentWindow.focus(); } catch (e) {} }, 0);
    }
    return { show: show, azureWorldChanged: function () { if (mc.frames.azure) mc.frames.azure.stale = true; } };
  })();

  // ---------------------------------------------------------------- arranque
  api('GET', '/api/auth/me').then(function (r) {
    state.user = r.user;
    renderUser();
    var p = r.prefs || {};
    state.prefs.theme = ['light', 'dark', 'system'].indexOf(p.theme) >= 0 ? p.theme : 'dark';
    state.prefs.themeSync = p.themeSync !== false;
    state.azWorld = p.azWorld === 'tienda' ? 'tienda' : 'base';
    var applied = window.PlatformTheme.apply(state.prefs.theme); // la cuenta manda sobre lo recordado en este navegador
    renderThemeBtn();
    if (state.prefs.themeSync) {
      syncFrames(applied);
      // con "Según el sistema" el tema efectivo depende de este equipo: se lleva a las áreas antes de abrirlas
      api('PUT', '/api/me/prefs', { appliedTheme: applied }).catch(function () {});
    }
    var mod = fromHash() || (r.prefs && r.prefs.module) || 'inicio';
    if (fromHash() !== mod) history.replaceState(null, '', '#/' + mod);
    open(mod, { silent: true });
  });
})();
