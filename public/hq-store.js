/* HQ store selector — shared by report.html, payment.html and orders.html.
 *
 * An HQ login holds several merchants. Which one a page shows travels on the
 * X-Store request header: with a store picked the server answers exactly as it
 * does for that merchant's own login, so every existing endpoint keeps working
 * unchanged. "All Stores" sends no header and the server aggregates instead.
 *
 * A merchant login never has an HQ session, so the header is simply ignored —
 * these pages behave for them exactly as before.
 */
window.HQ = (function () {
  const KEY = 'hqStore';                       // '' / absent = All Stores
  let stores = [];
  let hqName = '';

  const current  = () => sessionStorage.getItem(KEY) || '';
  const isHq     = () => stores.length > 0 || sessionStorage.getItem('hqIsHq') === '1';
  const clear    = () => sessionStorage.removeItem(KEY);

  /* Merge into any fetch's headers. */
  function headers() {
    const s = current();
    return s ? { 'X-Store': s } : {};
  }

  function auth() {
    return Object.assign(
      { 'Authorization': 'Bearer ' + (sessionStorage.getItem('merchantToken') || '') },
      headers()
    );
  }

  /* /api/merchant/me for the current scope.
   * A 403 badStore means the pick went stale (an admin unbound that store while the
   * page was open) — drop it and fall back to All Stores rather than showing numbers
   * under a store name they do not belong to. Returns null when the session is gone. */
  async function me(retried) {
    const r = await fetch('/api/merchant/me', { headers: auth() });
    if (r.status === 403 && !retried) {
      const d = await r.json().catch(() => ({}));
      if (d.badStore) { clear(); return me(true); }
    }
    if (!r.ok) return null;
    return r.json();
  }

  /* Is this session still real?  Used to second-guess a 401 before logging out:
   * in an HQ's All-Stores view the endpoints that only mean something for one
   * merchant (its quota meter, its member lookups, its Item Master) answer 401 by
   * design, and that is not a dead session. /api/merchant/me answers for a
   * merchant and an HQ alike, so it is the one honest test. */
  async function sessionAlive() {
    try {
      const r = await fetch('/api/merchant/me', { headers: auth() });
      return r.ok || r.status === 403;     // 403 = stale store pick, session is fine
    } catch { return false; }
  }

  /* Feed it the /me payload. Draws the picker for an HQ; does nothing otherwise. */
  function mount(info) {
    if (!info || !info.isHq) { sessionStorage.removeItem('hqIsHq'); return false; }
    sessionStorage.setItem('hqIsHq', '1');
    stores = info.stores || [];
    hqName = info.hqName || '';
    // Keep the name the page's own localStorage keys are built from in step with
    // the scope, so one store's invoice settings never load under another's.
    sessionStorage.setItem('merchantName', info.name || hqName);
    render(info.store || '');
    // The quota meter reads ONE merchant's Pospal allowance, so across stores there
    // is nothing for it to show — and its Refresh would spend a call per store.
    // Pick a store and it comes back.
    if (!info.store) {
      const q = document.getElementById('quotaMeter');
      if (q) q.style.display = 'none';
    }
    // AutoCount / SQL Accounting stay off for an HQ, with a store picked or not:
    // those exports number documents per merchant (JVPOSPAL<date>01, POS <receipt
    // no.>) and an HQ needs a numbering rule of its own first.  The server refuses
    // these endpoints for an HQ too — hiding the buttons is the courtesy, not the
    // control.
    ['acWrap', 'sqlWrap'].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.style.display = 'none';
    });
    return true;
  }

  function pick(v) {
    if (v === current()) return;
    if (v) sessionStorage.setItem(KEY, v); else sessionStorage.removeItem(KEY);
    const st = stores.find(s => s.id === v);
    sessionStorage.setItem('merchantName', st ? st.name : hqName);
    location.reload();          // every panel on the page is scope-dependent
  }

  function render(selected) {
    if (document.getElementById('hqStoreSel')) return;
    const anchor = document.getElementById('merchantName');
    if (!anchor) return;

    if (!document.getElementById('hqStoreCss')) {
      const css = document.createElement('style');
      css.id = 'hqStoreCss';
      css.textContent =
        '.hq-store{display:flex;align-items:center;gap:6px;margin-left:10px}' +
        '.hq-store .hq-tag{font-size:10px;font-weight:700;letter-spacing:.5px;' +
        'background:var(--or,#f60);color:#fff;padding:2px 6px;border-radius:4px}' +
        '#hqStoreSel{background:#27272a;color:#fafafa;border:1px solid #3f3f46;' +
        'border-radius:6px;font-size:12px;font-weight:600;padding:4px 8px;max-width:220px;cursor:pointer}' +
        '#hqStoreSel:focus{outline:none;border-color:var(--or,#f60)}' +
        '@media(max-width:700px){.hq-store{margin-left:0}#hqStoreSel{max-width:150px}}';
      document.head.appendChild(css);
    }

    const wrap = document.createElement('div');
    wrap.className = 'hq-store';
    const tag = document.createElement('span');
    tag.className = 'hq-tag';
    tag.textContent = 'HQ';
    const sel = document.createElement('select');
    sel.id = 'hqStoreSel';
    sel.title = 'Which store this page shows';

    const all = document.createElement('option');
    all.value = '';
    all.textContent = 'All Stores (' + stores.length + ')';
    sel.appendChild(all);
    stores.forEach(s => {
      const o = document.createElement('option');
      o.value = s.id;
      o.textContent = s.name;
      sel.appendChild(o);
    });
    sel.value = selected || '';
    sel.addEventListener('change', e => pick(e.target.value));

    wrap.appendChild(tag);
    wrap.appendChild(sel);
    anchor.insertAdjacentElement('afterend', wrap);
  }

  /* True when this page is showing several stores at once — the caller uses it to
   * hide anything that only means something for one merchant. */
  const isAggregate = () => isHq() && !current();

  return { headers, auth, me, mount, pick, clear, current, isHq, isAggregate,
           sessionAlive,
           storeName: id => (stores.find(s => s.id === id) || {}).name || '' };
})();
