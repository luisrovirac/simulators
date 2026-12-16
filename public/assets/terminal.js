// Terminal web del simulador DevOps/SRE: envía cada comando a /api/cmd/exec (puente Python) y pinta la
// salida ANSI. Soporta historial (↑/↓), Tab para completar el comando, Ctrl+L, Ctrl+C, líneas con "\"
// y heredocs (<<EOF … EOF) escritos línea a línea o pegados de golpe.
// Tras cada comando avisa a la plataforma (postMessage 'sim-cmd-done') de lo sincronizado con los portales
// desplegados; la plataforma puede escribir un comando con postMessage { type: 'sim-run', cmd }.
// Con ?mc=1 (área Multicloud) los atajos de la barra son de az, gcloud y kubectl.
(function () {
  'use strict';
  var out = document.getElementById('out'), input = document.getElementById('cmd'), promptEl = document.getElementById('prompt');
  var lineEl = document.getElementById('line'), term = document.getElementById('term');
  var history = [], hIdx = 0, draft = '', busy = false, prompt = '$ ';
  var pending = null; // { lines: [], tag: 'EOF' | null (continuación con \) }
  var HEREDOC = /<<-?\s*(['"]?)(\w+)\1/;

  var esc = function (s) { return s.replace(/[&<>]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]; }); };
  function ansiToHtml(text) {
    var html = '', open = false, re = /\x1b\[([0-9;]*)m/g, last = 0, m;
    while ((m = re.exec(text))) {
      html += esc(text.slice(last, m.index));
      last = re.lastIndex;
      if (open) { html += '</span>'; open = false; }
      var cls = (m[1] || '0').split(';').map(function (c) {
        c = Number(c);
        if (c === 1) return 'b'; if (c === 2) return 'dim'; if (c === 4) return 'u';
        if ((c >= 30 && c <= 37) || (c >= 90 && c <= 97)) return 'c' + c;
        return '';
      }).filter(Boolean);
      if (cls.length) { html += '<span class="' + cls.join(' ') + '">'; open = true; }
    }
    html += esc(text.slice(last).replace(/\x1b\[[0-9;]*[A-Za-z]/g, ''));
    if (open) html += '</span>';
    return html;
  }
  function print(text, cls) {
    if (!text) return;
    var span = document.createElement('span');
    if (cls) span.className = cls;
    span.innerHTML = ansiToHtml(text);
    out.appendChild(span);
    // Limitar el tamaño del DOM en sesiones largas
    while (out.childNodes.length > 4000) out.removeChild(out.firstChild);
    term.scrollTop = term.scrollHeight;
  }
  function setPrompt(p) { prompt = p; promptEl.innerHTML = ansiToHtml(pending ? '> ' : p); }
  function setBusy(b) {
    busy = b; lineEl.classList.toggle('busy', b);
    input.readOnly = b;
    if (b) promptEl.innerHTML = '<span class="busy-ind">ejecutando…</span> ';
    else { setPrompt(prompt); input.focus(); }
  }

  function api(method, url, body) {
    return fetch(url, { method: method, credentials: 'same-origin', headers: body ? { 'Content-Type': 'application/json' } : {}, body: body ? JSON.stringify(body) : undefined })
      .then(function (r) {
        if (r.status === 401) { window.top.location.href = '/login'; throw new Error('Sesión caducada'); }
        return r.json().then(function (j) { if (!r.ok) throw new Error(j.message || j.error || 'Error'); return j; });
      });
  }

  // Todo lo que se pasa a print() es texto plano/ANSI: ansiToHtml ya escapa el HTML.
  function submitLine(raw) {
    if (pending) {
      print('> ' + raw + '\n');
      pending.lines.push(raw);
      if (pending.tag) {
        if (raw.replace(/^\t+/, '') === pending.tag) finish();
        return;
      }
      if (/\\$/.test(raw)) return;               // sigue la continuación con "\"
      var joined = pending.lines.join(' ');
      var mh = HEREDOC.exec(joined);
      if (mh) { pending.tag = mh[2]; return; }   // la línea completa abre un heredoc
      finish();
      return;
    }
    print(prompt + raw + '\n');
    if (/\\$/.test(raw)) { pending = { lines: [raw], tag: null }; setPrompt(prompt); return; }
    var m = HEREDOC.exec(raw);
    if (m) { pending = { lines: [raw], tag: m[2] }; setPrompt(prompt); return; }
    pending = { lines: [raw], tag: null };
    finish();
  }
  function finish() {
    var lines = pending.lines; pending = null;
    pushHistory(lines[0]);
    var text = lines.join('\n');
    if (text.trim() === 'clear' || text.trim() === 'reset') { out.innerHTML = ''; setPrompt(prompt); return; }
    sendRaw(text);
  }
  function run(cmd) { if (!busy && !pending) submitLine(cmd); }
  function sendRaw(text) {
    setBusy(true);
    api('POST', '/api/cmd/exec', { text: text })
      .then(function (r) {
        print(r.output); if (r.prompt) prompt = r.prompt;
        if (window.parent !== window) {
          try { window.parent.postMessage({ type: 'sim-cmd-done', rc: r.rc, synced: r.synced || {} }, location.origin); } catch (e) {}
        }
      })
      .catch(function (e) { print('\x1b[31m' + e.message + '\x1b[0m\n'); })
      .finally(function () { setBusy(false); });
  }
  function pushHistory(cmd) {
    if (cmd.trim() && history[history.length - 1] !== cmd) history.push(cmd);
    hIdx = history.length; draft = '';
  }

  input.addEventListener('keydown', function (e) {
    if (busy) { e.preventDefault(); return; }
    if (e.key === 'Enter') {
      e.preventDefault();
      var v = input.value; input.value = '';
      if (!v.trim() && !pending) { print(prompt + '\n'); return; }
      submitLine(v);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (hIdx === history.length) draft = input.value;
      if (hIdx > 0) { hIdx--; input.value = history[hIdx]; }
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (hIdx < history.length) { hIdx++; input.value = hIdx === history.length ? draft : history[hIdx]; }
    } else if (e.key === 'Tab') {
      e.preventDefault();
      var v2 = input.value;
      if (/\s/.test(v2.trim()) || !v2.trim()) return;
      api('POST', '/api/cmd/complete', { word: v2.trim() }).then(function (r) {
        if (r.options.length === 1) input.value = r.options[0] + ' ';
        else if (r.options.length > 1) { print(prompt + v2 + '\n'); print(r.options.join('  ') + '\n'); }
      }).catch(function () {});
    } else if (e.key === 'l' && e.ctrlKey) {
      e.preventDefault(); out.innerHTML = '';
    } else if (e.key === 'c' && e.ctrlKey && !window.getSelection().toString()) {
      e.preventDefault();
      print((pending ? '> ' : prompt) + input.value + '^C\n');
      input.value = ''; pending = null; setPrompt(prompt);
    }
  });
  // Pegar varias líneas: se envían como un bloque (heredocs y scripts incluidos).
  input.addEventListener('paste', function (e) {
    var text = (e.clipboardData || window.clipboardData).getData('text');
    if (!/\n/.test(text) || busy) return;
    e.preventDefault();
    var full = (input.value + text).replace(/\r\n/g, '\n').replace(/\n+$/, '');
    input.value = '';
    print(full.split('\n').map(function (l, i) { return (i ? '> ' : prompt) + l; }).join('\n') + '\n');
    full.split('\n').forEach(function (l) { if (l.trim()) pushHistory(l); });
    sendRaw(full);
  });
  term.addEventListener('mouseup', function () { if (!window.getSelection().toString()) input.focus(); });
  document.getElementById('btn-clear').addEventListener('click', function () { out.innerHTML = ''; input.focus(); });
  var MC = /[?&]mc=1/.test(location.search);
  if (MC) {
    document.querySelector('.term-title').firstChild.textContent = 'Terminal Multicloud · ';
    document.querySelector('.term-actions').innerHTML =
      '<button type="button" data-cmd="az aks list -o table" title="Clústeres AKS">az aks</button>' +
      '<button type="button" data-cmd="gcloud container clusters list" title="Clúster GKE del proyecto actual">gcloud gke</button>' +
      '<button type="button" data-cmd="kubectl config get-contexts" title="Contextos de kubectl">contextos</button>' +
      '<button type="button" data-cmd="kubectl get pods -A" title="Pods del contexto actual">pods</button>' +
      '<button type="button" id="btn-clear" title="Limpiar pantalla (Ctrl+L)">limpiar</button>';
    document.getElementById('btn-clear').addEventListener('click', function () { out.innerHTML = ''; input.focus(); });
  }
  document.querySelectorAll('[data-cmd]').forEach(function (b) {
    b.addEventListener('click', function () { run(b.dataset.cmd); });
  });
  // La plataforma (botones "Comandos útiles") escribe un comando: se deja en la línea para que lo revises y pulses Intro.
  window.addEventListener('message', function (e) {
    if (e.origin !== location.origin || !e.data || e.data.type !== 'sim-run' || typeof e.data.cmd !== 'string') return;
    if (busy || pending) return;
    input.value = e.data.cmd;
    input.focus();
    input.setSelectionRange(input.value.length, input.value.length);
  });

  // Arranque: prompt, bienvenida e historial guardado del usuario
  setBusy(true);
  promptEl.innerHTML = '<span class="busy-ind">preparando tu entorno…</span> ';
  Promise.all([api('GET', '/api/cmd/info'), api('GET', '/api/auth/me')]).then(function (r) {
    var info = r[0];
    document.getElementById('who').textContent = r[1].user.username + ' (' + r[1].user.cmdRole + ')';
    history = info.history || []; hIdx = history.length;
    prompt = info.prompt;
    print(info.welcome + '\n');
    if (MC) print('\x1b[36mMulticloud:\x1b[0m los clústeres aks-dev/pre/prod y gke-dev/pre/prod de este terminal son los mismos que ves en el portal de la derecha.\n' +
      'Empieza con \x1b[1maz login\x1b[0m y \x1b[1mgcloud auth login\x1b[0m; tras cada comando, el portal se actualiza con lo que cambie.\n\n');
  }).catch(function (e) {
    print('\x1b[31mNo se pudo iniciar el terminal: ' + e.message + '\x1b[0m\n');
  }).finally(function () { setBusy(false); });
})();
