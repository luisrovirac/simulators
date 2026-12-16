(function () {
  'use strict';
  document.querySelectorAll('[data-icon]').forEach(function (el) { el.innerHTML = window.ICONS[el.dataset.icon] || ''; });

  var tabs = { login: document.getElementById('tab-login'), register: document.getElementById('tab-register') };
  var forms = { login: document.getElementById('form-login'), register: document.getElementById('form-register') };
  function show(which) {
    Object.keys(tabs).forEach(function (k) {
      tabs[k].setAttribute('aria-selected', String(k === which));
      forms[k].hidden = k !== which;
    });
    document.getElementById('title').textContent = which === 'login' ? 'Bienvenido' : 'Crea tu cuenta';
    document.getElementById('subtitle').textContent = which === 'login'
      ? 'Inicia sesión para continuar donde lo dejaste.'
      : 'Se creará tu propio entorno en cada simulador.';
    var first = forms[which].querySelector('input');
    if (first) first.focus();
  }
  tabs.login.addEventListener('click', function () { show('login'); });
  tabs.register.addEventListener('click', function () { show('register'); });
  if (location.hash === '#registro') show('register');

  function nextUrl() {
    var n = new URLSearchParams(location.search).get('next') || '/';
    return n.charAt(0) === '/' && n.charAt(1) !== '/' ? n : '/';
  }

  function submit(form, url, errEl) {
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      errEl.textContent = '';
      var data = {};
      new FormData(form).forEach(function (v, k) { data[k] = typeof v === 'string' ? v.trim() : v; });
      if (data.username) data.username = data.username.toLowerCase();
      var btn = form.querySelector('button[type="submit"]');
      btn.disabled = true;
      fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) })
        .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
        .then(function (r) {
          if (!r.ok) throw new Error(r.j.message || 'No se pudo completar la operación.');
          location.replace(nextUrl());
        })
        .catch(function (err) { errEl.textContent = err.message; btn.disabled = false; });
    });
  }
  submit(forms.login, '/api/auth/login', document.getElementById('l-error'));
  submit(forms.register, '/api/auth/register', document.getElementById('r-error'));
})();
