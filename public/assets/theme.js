// Tema de la plataforma: "dark" (oscuro, el valor por defecto), "light" (claro) o "system" (según el sistema operativo).
// Se carga en <head> antes del CSS pintado: aplica el último tema usado en este navegador para que no haya parpadeo.
// La preferencia real del usuario está en su cuenta (user_prefs.theme) y la confirma app.js al arrancar.
(function () {
  'use strict';
  var KEY = 'plataforma.theme';
  var root = document.documentElement;
  var mq = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  var pref = 'dark';
  var listeners = [];
  try { pref = localStorage.getItem(KEY) || 'dark'; } catch (e) {}

  function valid(p) { return p === 'light' || p === 'system' ? p : 'dark'; }
  function resolve(p) { p = valid(p); return p === 'system' ? (mq && mq.matches ? 'dark' : 'light') : p; }
  function paint(p) {
    pref = valid(p);
    var applied = resolve(pref);
    root.setAttribute('data-theme', applied);
    root.setAttribute('data-theme-pref', pref);
    root.style.colorScheme = applied;
    return applied;
  }
  paint(pref);

  if (mq) {
    var onChange = function () {
      if (pref !== 'system') return;
      var applied = paint('system');
      listeners.forEach(function (f) { try { f(applied); } catch (e) {} });
    };
    if (mq.addEventListener) mq.addEventListener('change', onChange); else if (mq.addListener) mq.addListener(onChange);
  }

  window.PlatformTheme = {
    get pref() { return pref; },
    get applied() { return resolve(pref); },
    resolve: resolve,
    // persist=false sirve para previsualizar sin recordar el tema en este navegador
    apply: function (p, persist) {
      var applied = paint(p);
      if (persist !== false) { try { localStorage.setItem(KEY, pref); } catch (e) {} }
      return applied;
    },
    onSystemChange: function (f) { listeners.push(f); },
  };
})();
