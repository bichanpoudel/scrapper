// Scrapper: the window's interface. One file, no libraries, nothing loaded from the network.
(function () {
  'use strict';

  const app = document.getElementById('app');
  const S = {
    route: { view: 'home', arg: null },
    projects: null, open: null, p: null,
    status: { job: { state: 'idle', running: false }, queue: [], revision: 0 }, revision: -1,
    sel: null, filter: 'all', search: '', chapter: null,
    settings: null, scope: 'project', storage: null, logs: [],
    newProject: null, stopConfirm: false, homeQuery: '', ask: null, output: null, shape: '',
  };

  // ------------------------------------------------------------ helpers

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const icon = (n) => `<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
  const num = (n) => Number(n || 0).toLocaleString();
  const NEWLINE = /\r?\n/;

  async function api(path, opts = {}) {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), opts.timeout || 20000);
    try {
      const init = { method: opts.method || (opts.body !== undefined ? 'POST' : 'GET'), signal: ctl.signal };
      if (opts.body !== undefined) { init.body = JSON.stringify(opts.body); init.headers = { 'Content-Type': 'application/json' }; }
      const res = await fetch(path, init);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || 'Something went wrong.');
      return data;
    } catch (e) {
      if (e.name === 'AbortError') throw new Error('That took too long. Please try again.');
      if (e instanceof TypeError) throw new Error('Scrapper is not answering. Try again, or close and reopen the app.');
      throw e;
    } finally { clearTimeout(timer); }
  }

  function toast(text, kind, opts = {}) {
    const box = $('#toasts');
    if (opts.key) { const old = $$('.toast', box).find((t) => t.dataset.key === opts.key); if (old) old.remove(); }
    const el = document.createElement('div');
    el.className = 'toast ' + (kind || '');
    if (kind === 'error') el.setAttribute('role', 'alert');
    if (opts.key) el.dataset.key = opts.key;
    if (opts.busy) el.insertAdjacentHTML('beforeend', '<span class="spin" aria-hidden="true"></span>');
    const span = document.createElement('span');
    span.className = 'toast-text';
    span.textContent = text;
    el.appendChild(span);
    (opts.actions || []).forEach((a) => {
      const b = document.createElement('button');
      b.className = 'toast-act';
      b.textContent = a.label;
      b.addEventListener('click', () => { el.remove(); a.fn(); });
      el.appendChild(b);
    });
    if (!opts.busy) {
      el.insertAdjacentHTML('beforeend', `<button class="toast-x" aria-label="Dismiss" title="Dismiss">${icon('close')}</button>`);
      el.lastElementChild.addEventListener('click', () => el.remove());
      setTimeout(() => el.remove(), kind === 'error' ? 9000 : opts.actions ? 8000 : 3500);
    }
    box.appendChild(el);
    return () => el.remove();
  }
  const friendly = (m) => {
    const t = String(m || '');
    if (/Executable doesn't exist|playwright install/i.test(t)) return 'The browser is not installed yet. Run build_app.bat once, or "playwright install chromium".';
    if (/no space|disk full/i.test(t)) return 'The disk is full. Free some space in Storage, then try again.';
    return t;
  };
  const attempt = (fn) => async (...a) => { try { return await fn(...a); } catch (e) { toast(friendly(e.message), 'error'); } };

  // A question inside the app. The first button is the safe one and takes the focus.
  function ask({ title, text, html, buttons }) {
    return new Promise((resolve) => {
      const back = document.activeElement;
      const el = document.createElement('div');
      el.className = 'scrim';
      el.innerHTML = `<div class="dialog narrow" role="alertdialog" aria-modal="true" aria-labelledby="askT">
        <div class="dialog-head"><h2 id="askT">${esc(title)}</h2></div>
        <div class="dialog-body">${html || `<p>${esc(text)}</p>`}</div>
        <div class="dialog-foot">${buttons.map((b, i) => `<button class="btn ${b.kind || ''}" data-ask="${i}">${esc(b.label)}</button>`).join('')}</div></div>`;
      const done = (value) => { el.remove(); S.ask = null; if (back && back.focus && document.contains(back)) back.focus(); resolve(value); };
      el.addEventListener('click', (e) => { const b = e.target.closest('[data-ask]'); if (b) done(buttons[Number(b.dataset.ask)].value); });
      S.ask = { cancel: () => done(null) };
      document.body.appendChild(el);
      el.querySelector('[data-ask="0"]').focus();
    });
  }

  // Right-click menu, also used by the "..." buttons.
  let menuEl = null;
  function closeMenu() { if (menuEl) { menuEl.remove(); menuEl = null; } }
  function openMenu(x, y, items) {
    closeMenu();
    const el = document.createElement('div');
    el.className = 'ctx';
    el.setAttribute('role', 'menu');
    el.innerHTML = items.map((it, i) => it === '-' ? '<div class="ctx-line"></div>'
      : `<button role="menuitem" class="${it.danger ? 'danger' : ''}" data-i="${i}" ${it.off ? 'disabled' : ''}>${esc(it.label)}</button>`).join('');
    el.addEventListener('click', (e) => { const b = e.target.closest('[data-i]'); if (b) { const it = items[Number(b.dataset.i)]; closeMenu(); it.fn(); } });
    document.body.appendChild(el);
    const r = el.getBoundingClientRect();
    el.style.left = Math.max(8, Math.min(x, innerWidth - r.width - 8)) + 'px';
    el.style.top = Math.max(8, Math.min(y, innerHeight - r.height - 8)) + 'px';
    menuEl = el;
    (el.querySelector('button:not(:disabled)') || el).focus();
  }

  function clock(sec) {
    sec = Math.max(0, Math.round(sec));
    const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60;
    return h ? `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}` : `${m}:${String(s).padStart(2, '0')}`;
  }
  function span(sec) {
    if (sec < 60) return `${Math.max(1, Math.round(sec))} s`;
    if (sec < 3600) return `${Math.round(sec / 60)} min`;
    const h = Math.floor(sec / 3600), m = Math.round(sec % 3600 / 60);
    return m ? `${h} h ${m} min` : `${h} h`;
  }
  function bytes(n) {
    if (n < 1024) return `${n} B`;
    if (n < 1048576) return `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB`;
    if (n < 1073741824) return `${(n / 1048576).toFixed(1)} MB`;
    return `${(n / 1073741824).toFixed(2)} GB`;
  }
  function ago(ts) {
    const s = Date.now() / 1000 - ts;
    if (!ts) return '';
    if (s < 60) return 'just now';
    if (s < 3600) return `${Math.round(s / 60)} min ago`;
    if (s < 86400) return `${Math.round(s / 3600)} h ago`;
    return `${Math.round(s / 86400)} days ago`;
  }

  const job = () => S.status.job;
  const running = () => !!job().running;
  const mine = () => S.p && running() && job().project === S.open;
  const queue = () => S.status.queue || [];
  const queuedAt = (name) => queue().indexOf(name) + 1;     // 0 when not scheduled

  // ------------------------------------------------------------ routing

  const GLOBAL_VIEWS = ['storage', 'log', 'settings'];
  const NAV = [['chapters', 'Pages'], ['output', 'Output'], ['source', 'Source'], ['settings', 'Settings'], ['storage', 'Storage'], ['log', 'Log']];
  const APP_NAV = ['storage', 'log'];

  function parseHash() {
    const [view, arg] = (location.hash.slice(1) || 'home').split('/');
    return { view: view || 'home', arg: arg ? decodeURIComponent(arg) : null };
  }
  const go = (hash) => { if (location.hash === '#' + hash) route(); else location.hash = hash; };

  async function route() {
    closeMenu();
    S.route = parseHash();
    const v = S.route.view;
    if (v === 'home') { S.open = null; S.p = null; return renderHome(); }
    if (v === 'open') { return openProject(S.route.arg); }
    if (!S.p && !GLOBAL_VIEWS.includes(v)) return go('home');
    renderWork();
  }

  async function loadProject() {
    if (!S.open) return;
    try { S.p = await api('/api/project?name=' + encodeURIComponent(S.open)); }
    catch (e) { toast(e.message, 'error'); S.p = null; S.open = null; go('home'); }
  }

  async function openProject(name) {
    S.open = name; S.sel = null; S.chapter = null; S.filter = 'all'; S.search = ''; S.settings = null; S.output = null;
    await loadProject();
    if (S.p) go('chapters');
  }

  // The window polls the engine. A changed revision means something happened.
  let tickBusy = false;
  async function tick() {
    if (tickBusy) return;
    tickBusy = true;
    try {
      const st = await api('/api/status', { timeout: 5000 });
      const was = S.status.job;
      const changed = st.revision !== S.revision;
      S.status = st; S.revision = st.revision;
      const finished = was.running && !st.job.running;
      if (finished && st.job.project === S.open) {
        if (st.job.state === 'done' && (st.queue || []).length) toast(`Finished. Next on the schedule: ${titleOf(st.queue[0])}.`, 'ok');
        else if (st.job.state === 'done') toast(`Finished. ${st.job.done} page${st.job.done === 1 ? '' : 's'} saved${st.job.failed ? `, ${st.job.failed} failed` : ''}.`, st.job.failed ? '' : 'ok');
        else if (st.job.state === 'failed') toast(friendly(st.job.message), 'error');
      }
      if (changed || finished) {
        if (S.route.view === 'home') refreshHome();
        else if (S.p && S.open) { await loadProject(); updateWork(); }
        else if (S.route.view === 'log') loadLogs();
      } else if (running()) updateDockOnly();
    } catch (e) { /* the next tick tries again */ } finally { tickBusy = false; }
  }

  // ------------------------------------------------------------ home

  const GUIDE = [
    ['Add a project', 'Paste a link and choose the page numbers, or paste a list of links.'],
    ['Start scraping', 'Pages are read one by one and saved as they arrive. Close the app any time and carry on later.'],
    ['Take the text', 'One clean text file, ready to read or search.'],
  ];
  const guideHtml = () => `<ol class="guide">${GUIDE.map(([t, d], i) => `<li><span class="n">${i + 1}</span><div><b>${t}</b><p>${d}</p></div></li>`).join('')}</ol>`;

  async function renderHome() {
    document.title = 'Scrapper';
    if (!S.projects) {
      app.innerHTML = `<div class="home"><div class="home-in"><div class="home-top"><div class="brand grow">Scrap<i>per</i></div></div>
        <div class="covers">${'<div class="skeleton" style="aspect-ratio:5/4"></div>'.repeat(6)}</div></div></div>`;
    }
    await refreshHome(true);
  }

  async function refreshHome(full) {
    const d = await api('/api/projects', { timeout: 30000 }).catch((e) => { toast(e.message, 'error'); return { projects: S.projects || [] }; });
    if (S.route.view !== 'home') return;
    S.projects = d.projects;
    const sig = JSON.stringify([d.projects.map((p) => [p.name, p.done, p.failed, p.total, p.title]), S.newProject ? 1 : 0, job().project, job().state, queue()]);
    if (!full && sig === S.shape) { updateBanner(); return; }
    S.shape = sig;
    const many = S.projects.length > 8;
    app.innerHTML = `<div class="home"><div class="home-in">
      <header class="home-top">
        <div class="brand-wrap grow"><div class="brand">Scrap<i>per</i></div><div class="brand-sub">Web pages into one clean text file</div></div>
        <nav class="home-links" aria-label="App">
          <a class="btn quiet" href="#storage">${icon('storage')}<span>Storage</span></a>
          <a class="btn quiet" href="#log">${icon('log')}<span>Log</span></a>
          <a class="btn quiet" href="#settings">${icon('settings')}<span>Settings</span></a>
        </nav>
        <div class="home-acts"><button class="btn primary lg" data-act="new" title="New project (Ctrl+N)">${icon('plus')}New project</button></div>
      </header>
      <div id="banner"></div>
      ${S.projects.length ? `<div class="home-bar"><h2>Projects <span class="count">${S.projects.length}</span></h2><span class="grow"></span>
          ${many ? `<input type="search" id="homeSearch" placeholder="Find a project" aria-label="Find a project" value="${esc(S.homeQuery)}">` : ''}</div>
        <div class="covers" id="covers">${S.projects.map(cover).join('')}</div>
        <p class="home-note" id="homeNone" hidden>No project has that name.</p>` : `
      <div class="firstrun"><h1>Scrape your first pages</h1>${guideHtml()}
        <div class="row wrap"><button class="btn primary lg" data-act="new">${icon('plus')}Add a project</button></div></div>`}
    </div></div>`;
    if (many) { $('#homeSearch').addEventListener('input', (e) => { S.homeQuery = e.target.value; filterCovers(); }); filterCovers(); }
    updateBanner();
  }
  function filterCovers() {
    const q = S.homeQuery.trim().toLowerCase();
    let shown = 0;
    $$('#covers .cover').forEach((c) => { const on = c.dataset.title.includes(q); c.hidden = !on; if (on) shown += 1; });
    const none = $('#homeNone'); if (none) none.hidden = shown > 0;
  }

  const hue = (s) => { let h = 0; for (const c of s) h = (h * 31 + c.charCodeAt(0)) % 360; return h; };
  function cover(p) {
    const pct = p.total ? Math.round(p.done / p.total * 100) : 0;
    const live = running() && job().project === p.name;
    const state = live ? ['live', job().state === 'running' ? 'Scraping' : 'Working']
      : queuedAt(p.name) ? ['wait', `Scheduled #${queuedAt(p.name)}`]
      : p.total && p.done === p.total ? ['ok', 'Complete']
      : p.failed ? ['bad', `${p.failed} failed`] : p.done ? ['wait', 'Unfinished'] : ['', ''];
    const h = hue(p.name);
    return `<div class="cover" data-name="${esc(p.name)}" data-title="${esc((p.title + ' ' + p.name).toLowerCase())}">
      <div class="cover-art" role="link" tabindex="0" aria-label="Open ${esc(p.title)}" data-open="${esc(p.name)}">
        <div class="cover-blank" style="background:linear-gradient(150deg,hsl(${h} 22% 17%),hsl(${(h + 40) % 360} 26% 11%))">${esc(p.title)}</div>
        <span class="cover-state ${state[0]}">${state[1]}</span>
        <div class="cover-prog"><i style="width:${pct}%"></i></div>
      </div>
      <button class="btn icon quiet cover-more" data-more="${esc(p.name)}" aria-label="More for ${esc(p.title)}" title="More">${icon('more')}</button>
      <div class="cover-meta"><div class="cover-title">${esc(p.title)}</div>
        <div class="cover-sub">${p.total ? `${num(p.done)} of ${num(p.total)} pages` : 'No pages'}${p.range ? ` · ${esc(p.range)}` : ''}${p.updated ? ` · ${ago(p.updated)}` : ''}</div></div></div>`;
  }

  function updateBanner() {
    const box = $('#banner');
    if (!box) return;
    const j = job(), q = queue();
    let html = '';
    if (j.running) {
      const pct = j.total ? Math.round((j.done + j.failed) / j.total * 100) : 0;
      html += `<div class="banner"><span class="spin"></span><div class="grow"><b>${esc(titleOf(j.project))}</b>
        <span class="dim small"> · ${j.current ? `page ${esc(j.current)} · ` : ''}${num(j.done + j.failed)} of ${num(j.total)}${j.eta ? ` · about ${span(j.eta)} left` : ''}</span>
        <div class="bar"><i style="width:${pct}%"></i></div></div>
        <button class="btn" data-open="${esc(j.project)}">Open</button></div>`;
    }
    if (q.length) {
      const note = j.running ? 'Runs one after another when the current job finishes.'
        : (j.state === 'paused' || j.state === 'stopped') ? 'Waiting: the last job was paused or stopped.' : 'Waiting to start.';
      html += `<div class="banner queue"><div class="grow"><div class="banner-title"><b>Schedule</b><span>${note}</span></div>
        <ol class="queue-list">${q.map((name, i) => `<li><span class="queue-n">${i + 1}</span><span class="grow">${esc(titleOf(name))}</span>
          ${i ? `<button class="btn slim quiet" data-qmove="${esc(name)}" title="Run this one sooner">Move up</button>` : ''}
          <button class="btn slim quiet" data-qdel="${esc(name)}">Remove</button></li>`).join('')}</ol></div>
        ${j.running ? '' : `<button class="btn primary" data-act="queueStart">${icon('play')}Start schedule</button>`}</div>`;
    }
    box.innerHTML = html;
  }
  const titleOf = (name) => ((S.projects || []).find((p) => p.name === name) || (S.p && S.p.name === name && S.p) || { title: name }).title;

  // New project dialog
  function openNew() {
    S.newProject = { mode: 'range', title: '', url: '', start: 1, end: 25, links: '', delay: '' };
    drawNew();
  }
  function drawNew() {
    $('#newDlg')?.remove();
    const n = S.newProject;
    const el = document.createElement('div');
    el.className = 'scrim';
    el.id = 'newDlg';
    el.innerHTML = `<div class="dialog" role="dialog" aria-modal="true" aria-labelledby="npT">
      <div class="dialog-head"><h2 id="npT">New project</h2><button class="btn icon quiet" data-np="cancel" aria-label="Close">${icon('close')}</button></div>
      <div class="dialog-body">
        <div class="choices two">
          <button class="choice ${n.mode === 'range' ? 'on' : ''}" data-np="mode" data-mode="range">Page range<small>A link with a number in it, and the pages to get</small></button>
          <button class="choice ${n.mode === 'links' ? 'on' : ''}" data-np="mode" data-mode="links">Pasted links<small>Any links, one per line</small></button>
        </div>
        ${n.mode === 'range' ? `
          <div><label class="lbl" for="npUrl">Link, with {n} where the page number goes</label>
            <input type="text" id="npUrl" placeholder="https://example.com/book/chapter-{n}" value="${esc(n.url)}" autocomplete="off" spellcheck="false"></div>
          <div class="row"><div class="grow"><label class="lbl" for="npStart">From page</label><input type="number" id="npStart" min="0" value="${esc(n.start)}"></div>
            <div class="grow"><label class="lbl" for="npEnd">To page</label><input type="number" id="npEnd" min="0" value="${esc(n.end)}"></div></div>`
        : `<div><label class="lbl" for="npLinks">Links, one per line</label>
            <textarea id="npLinks" rows="8" class="mono" placeholder="https://..." spellcheck="false">${esc(n.links)}</textarea></div>`}
        <div><label class="lbl" for="npTitle">Name <span class="dim">(optional: taken from the link)</span></label>
          <input type="text" id="npTitle" value="${esc(n.title)}" autocomplete="off"></div>
        <p class="err" id="npErr" hidden></p>
      </div>
      <div class="dialog-foot"><button class="btn" data-np="cancel">Cancel</button>
        <button class="btn" data-np="create">Create</button>
        <button class="btn primary" data-np="start">${icon('play')}Create and start</button></div></div>`;
    document.body.appendChild(el);
    (el.querySelector(n.mode === 'range' ? '#npUrl' : '#npLinks')).focus();
  }
  function readNew() {
    const n = S.newProject;
    const v = (id) => { const e = $('#' + id); return e ? e.value : undefined; };
    if (v('npUrl') !== undefined) n.url = v('npUrl');
    if (v('npStart') !== undefined) { n.start = v('npStart'); n.end = v('npEnd'); }
    if (v('npLinks') !== undefined) n.links = v('npLinks');
    n.title = v('npTitle');
    return n;
  }
  function closeNew() { $('#newDlg')?.remove(); S.newProject = null; }
  async function createProject(startNow) {
    const n = readNew();
    const err = $('#npErr');
    err.hidden = true;
    try {
      const body = { title: n.title, start: n.start, end: n.end };
      if (n.mode === 'range') body.url = n.url; else body.links = n.links;
      const r = await api('/api/create', { body });
      closeNew();
      S.projects = null;
      await openProject(r.name);
      if (startNow && S.p) await startJob();
    } catch (e) { err.textContent = e.message; err.hidden = false; }
  }

  async function deleteProject(name) {
    const title = titleOf(name);
    const r = await ask({ title: `Delete "${title}"?`, text: 'The project and its saved pages go to the Recycle Bin.',
      buttons: [{ label: 'Keep it', value: false }, { label: 'Delete', value: true, kind: 'danger' }] });
    if (!r) return;
    await attempt(async () => {
      await api('/api/delete', { body: { name } });
      toast('Deleted.', 'ok');
      S.projects = null;
      if (S.open === name) go('home'); else refreshHome(true);
    })();
  }
  // Schedule: projects run one after another. Nothing running? It starts now.
  function scheduleItem(name) {
    if (running() && job().project === name) return { label: 'Schedule (running now)', off: true, fn: () => {} };
    const at = queuedAt(name);
    if (at) return { label: `Remove from schedule (#${at})`, fn: () => unschedule(name) };
    return { label: running() ? 'Schedule' : 'Schedule (starts now)', fn: () => schedule(name) };
  }
  const schedule = attempt(async (name) => {
    const r = await api('/api/queue/add', { body: { name } });
    toast(r.how === 'started' ? `Started ${titleOf(name)}.` : `Scheduled ${titleOf(name)} as #${r.position}. It starts when the jobs before it finish.`, 'ok');
    await tick();
  });
  const unschedule = attempt(async (name) => {
    await api('/api/queue/remove', { body: { name } });
    toast(`Removed ${titleOf(name)} from the schedule.`, 'ok');
    await tick();
  });
  function projectMenu(name, x, y) {
    openMenu(x, y, [
      { label: 'Open', fn: () => openProject(name) },
      { label: 'Show in folder', fn: attempt(() => api('/api/open', { body: { name, what: 'project' } })) },
      scheduleItem(name),
      '-',
      { label: 'Delete…', danger: true, fn: () => deleteProject(name) },
    ]);
  }

  // ------------------------------------------------------------ workspace

  function renderWork() {
    const kind = S.p ? 'project' : 'global';
    let work = $('.work');
    if (work && work.dataset.kind !== kind) work = null;
    if (!work) {
      const mineNav = S.p ? NAV.filter(([k]) => !APP_NAV.includes(k)) : [];
      const appNav = NAV.filter(([k]) => APP_NAV.includes(k) || (!S.p && k === 'settings'));
      const link = ([k, label]) => `<a href="#${k}" data-nav="${k}" title="${label}" aria-label="${label}">${icon(k)}<span>${label}</span>${k === 'chapters' ? '<b class="navbadge" id="navFail" hidden></b>' : ''}</a>`;
      app.innerHTML = `<div class="work ${S.p ? '' : 'nodock'}" data-kind="${kind}">
        <aside class="rail" aria-label="Project">
          <div class="rail-top"><a class="rail-back" href="#home" title="All projects" aria-label="All projects">${icon('back')}<span>Projects</span></a>
            <div class="rail-title" id="railTitle"></div></div>
          <nav aria-label="Screens">${mineNav.length ? `<div class="nav-label">This project</div>${mineNav.map(link).join('')}<div class="nav-line"></div>` : ''}<div class="nav-label">App</div>${appNav.map(link).join('')}</nav>
          <div class="rail-foot"><button data-act="folder" title="Open the projects folder">${icon('folder')}<span>Projects folder</span></button></div>
        </aside>
        <main class="view" id="view"></main>
        ${S.p ? '<footer class="dock" id="dock" aria-label="Job"></footer>' : ''}
      </div>`;
      work = $('.work');
    }
    $('#railTitle').textContent = S.p ? S.p.title : 'All projects';
    document.title = S.p ? `${S.p.title} - Scrapper` : 'Scrapper';
    $$('[data-nav]').forEach((a) => {
      a.classList.toggle('on', a.dataset.nav === S.route.view);
      if (a.dataset.nav === S.route.view) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
    });
    (VIEWS[S.route.view] || VIEWS.chapters)();
    S.shape = '';
    renderDock();
  }
  function updateWork() {
    const u = UPDATES[S.route.view];
    if (u) u();
    renderDock();
  }
  const view = () => $('#view');

  // ---- dock: the run bar
  function nextAction() {
    const p = S.p;
    if (!p.total) return { label: 'No pages', off: true, note: 'This project has no pages. Change them in Source.' };
    const left = p.total - p.done;
    if (!left) return { label: 'Show the file', act: 'showfile', note: `All ${num(p.total)} pages saved. ${num(p.chars)} characters.` };
    if (p.failed && p.done + p.failed === p.total) return { label: `Retry ${p.failed} failed`, act: 'run', icon: 'redo', note: `${num(p.done)} saved, ${p.failed} failed. They are tried again.` };
    if (p.done) return { label: 'Resume', act: 'run', icon: 'play', note: `${num(p.done)} of ${num(p.total)} pages saved.` };
    return { label: 'Start scraping', act: 'run', icon: 'play', note: `${num(p.total)} pages to get${p.range ? ` (${p.range})` : ''}.` };
  }

  function renderDock() {
    const dock = $('#dock');
    if (!dock || !S.p) return;
    const j = job(), live = mine();
    const n = nextAction();
    const other = running() && !live;
    const shape = JSON.stringify([live, j.state, S.stopConfirm, n.label, other, S.open, j.message, queuedAt(S.open)]);
    if (dock.dataset.shape !== shape) {
      dock.dataset.shape = shape;
      let html;
      if (live) {
        html = `<div class="dock-main"><div class="dock-title" aria-live="polite"><b id="dkTitle"></b><span id="dkDetail"></span></div>
            <div class="bar" id="dkBarBox" role="progressbar" aria-label="Progress" aria-valuemin="0" aria-valuemax="100"><i id="dkBar"></i></div></div>
          ${S.stopConfirm ? `<span class="small muted">Stop now?</span><button class="btn quiet" data-act="stopNo">Keep going</button><button class="btn danger" data-act="stopYes">Yes, stop</button>`
          : `<button class="btn" data-act="pause" title="Finishes this page, then pauses">${icon('pause')}Pause</button><button class="btn quiet" data-act="stopAsk">${icon('stop')}Stop</button>`}`;
      } else if (other) {
        const at = queuedAt(S.open);
        html = `<div class="dock-main dock-note"><span>${esc(titleOf(j.project))} is being scraped. One job runs at a time.${at ? ` This project is scheduled #${at}.` : ''}</span></div>
          <button class="btn" data-open="${esc(j.project)}">Open it</button>
          ${at ? '<button class="btn quiet" data-act="unscheduleThis">Remove from schedule</button>'
               : `<button class="btn primary" data-act="scheduleThis">${icon('plus')}Schedule</button>`}`;
      } else if (j.state === 'failed' && j.project === S.open) {
        html = `<div class="dock-main"><div class="dock-title"><b class="bad">It stopped</b><span>${esc(friendly(j.message))}</span></div></div>
          <a class="btn" href="#log">Open log</a><button class="btn primary" data-act="run">${icon('redo')}Try again</button>`;
      } else if ((j.state === 'paused' || j.state === 'stopped') && j.project === S.open && S.p.done < S.p.total) {
        html = `<div class="dock-main"><div class="dock-title"><b>${j.state === 'paused' ? 'Paused' : 'Stopped'}</b><span>Nothing is lost. It continues from the last saved page.</span></div></div>
          <button class="btn primary" data-act="run">${icon('play')}Resume</button>`;
      } else {
        html = `<div class="dock-main dock-note"><span>${esc(n.note)}</span></div>
          <button class="btn primary" ${n.off ? 'disabled' : `data-act="${n.act}"`}>${n.icon ? icon(n.icon) : ''}${esc(n.label)}</button>`;
      }
      dock.innerHTML = html;
    }
    if (live) fillDock();
    const badge = $('#navFail');
    if (badge) { badge.hidden = !S.p.failed; badge.textContent = S.p.failed; badge.title = `${S.p.failed} failed`; }
  }
  function fillDock() {
    const j = job();
    if (!$('#dkTitle')) return;
    const doneN = j.done + j.failed;
    const pct = j.total ? Math.round(doneN / j.total * 100) : 0;
    $('#dkTitle').textContent = j.message || (j.current ? `Page ${j.current}` : 'Starting');
    const eta = j.eta ? `about ${span(j.eta)} left` : '';
    const since = j.started ? `running for ${clock(Date.now() / 1000 - j.started)}` : '';
    $('#dkDetail').textContent = [j.total ? `${num(doneN)} of ${num(j.total)}` : '', j.failed ? `${j.failed} failed` : '', eta].filter(Boolean).join(' · ') || since;
    $('#dkBar').style.width = pct + '%';
    const box = $('#dkBarBox');
    box.classList.toggle('busy', !j.total);
    box.setAttribute('aria-valuenow', pct);
  }
  function updateDockOnly() {
    if (S.route.view === 'home') updateBanner(); else if (mine()) fillDock();
  }

  async function startJob(opts = {}) {
    try { await api('/api/job/start', { body: { name: S.open, ...opts } }); S.stopConfirm = false; await tick(); }
    catch (e) { toast(friendly(e.message), 'error'); }
  }

  // ------------------------------------------------------------ chapters

  const STATUS = { done: ['pass', 'Saved'], failed: ['failed', 'Failed'], pending: ['missing', 'Waiting'] };

  function filtered() {
    const q = S.search.trim().toLowerCase();
    return S.p.chapters.filter((c) => (S.filter === 'all' || c.status === S.filter) && (!q || String(c.n).toLowerCase().includes(q)));
  }
  function chipsHtml() {
    const cs = S.p.chapters;
    const count = (s) => cs.filter((c) => c.status === s).length;
    return [['all', 'All', cs.length], ['done', 'Saved', count('done')], ['failed', 'Failed', count('failed')], ['pending', 'Waiting', count('pending')]]
      .map(([k, label, n]) => `<button class="chip ${S.filter === k ? 'on' : ''}" data-filter="${k}">${label} <b>${num(n)}</b></button>`).join('');
  }
  function rowHtml(c) {
    const [dot, label] = STATUS[c.status];
    const sub = c.status === 'done' ? `${num(c.chars)} characters` : c.status === 'failed' ? (c.error || 'Failed') : 'Not fetched yet';
    return `<div class="prow ${S.sel === c.key ? 'on' : ''}" data-key="${c.key}" role="button" tabindex="0">
      <div class="prow-text"><div class="prow-head"><span class="dot ${dot}" title="${label}"></span><b>Page ${esc(c.n)}</b></div>
        <div class="prow-line">${esc(sub)}</div></div></div>`;
  }

  function viewChapters() {
    if (!S.sel && S.p.chapters.length) S.sel = (S.p.chapters.find((c) => c.status !== 'pending') || S.p.chapters[0]).key;
    view().innerHTML = `<div class="chap">
      <section class="plist" aria-label="Pages">
        <div class="plist-top"><input type="search" id="chSearch" placeholder="Find a page number" aria-label="Find a page" value="${esc(S.search)}">
          <div class="chips" id="chChips">${chipsHtml()}</div></div>
        <div class="vscroll" id="chRows"></div></section>
      <section class="stage" id="chStage" aria-label="Page text"></section></div>`;
    $('#chSearch').addEventListener('input', (e) => { S.search = e.target.value; renderRows(); });
    renderRows();
    showChapter(S.sel, true);
  }
  function renderRows() {
    const rows = $('#chRows');
    if (!rows) return;
    const list = filtered();
    const top = rows.scrollTop;
    rows.innerHTML = list.length ? list.map(rowHtml).join('') : `<p class="home-note" style="padding:20px">${S.p.chapters.length ? 'No page matches.' : 'No pages.'}</p>`;
    rows.scrollTop = top;
    const chips = $('#chChips'); if (chips) chips.innerHTML = chipsHtml();
  }
  function updateChapters() {
    if (!$('#chRows')) return;
    renderRows();
    const c = S.p.chapters.find((x) => x.key === S.sel);
    if (c && (!S.chapter || S.chapter.status !== c.status || S.chapter.chars !== c.chars)) showChapter(S.sel, true);
  }

  async function showChapter(key, force) {
    S.sel = key;
    $$('.prow').forEach((r) => r.classList.toggle('on', r.dataset.key === key));
    const stage = $('#chStage');
    if (!stage) return;
    const base = S.p.chapters.find((c) => c.key === key);
    if (!base) { stage.innerHTML = `<div class="stage-art"><div class="none">${S.p.chapters.length ? 'Choose a page.' : 'This project has no pages.'}</div></div>`; return; }
    if (!force && S.chapter && S.chapter.key === key) return;
    let c = base;
    if (base.status === 'done') c = { ...base, ...(await api(`/api/chapter?name=${encodeURIComponent(S.open)}&key=${key}`).catch(() => ({ text: '' }))) };
    if (S.sel !== key) return;
    S.chapter = c;
    const live = mine() && job().current === String(c.n);
    const [dot, label] = STATUS[c.status];
    stage.innerHTML = `<div class="stage-bar"><span class="dot ${dot}"></span><b>Page ${esc(c.n)}</b>
        <span class="dim small">${c.status === 'done' ? `${num(c.words)} words · ${num(c.chars)} characters` : label}</span><span class="grow"></span>
        ${c.status === 'done' ? `<button class="btn slim" data-act="copyChapter">${icon('copy')}Copy text</button>` : ''}
        <button class="btn slim" data-act="redoChapter" ${running() ? 'disabled' : ''}>${icon('redo')}${c.status === 'done' ? 'Fetch again' : 'Fetch this one'}</button>
        <button class="btn slim" data-act="openPage" title="${esc(c.url)}">${icon('globe')}Open page</button></div>
      <div class="stage-art read">${c.status === 'done' ? `<article class="prose reader">${c.text.split(NEWLINE).filter((l) => l.trim()).map((l) => `<p>${esc(l)}</p>`).join('')}</article>`
        : c.status === 'failed' ? `<div class="none"><p class="err">${esc(c.error || 'This page failed.')}</p><p class="dim small">Press "Fetch this one", or Retry in the bar below to try all failed pages again.</p></div>`
        : live ? `<div class="none drawing"><span class="spin big"></span><div>Fetching page ${esc(c.n)}...</div></div>`
        : `<div class="none">Not fetched yet.<br><span class="small">${esc(c.url)}</span></div>`}</div>`;
  }

  // ------------------------------------------------------------ output

  async function viewOutput() {
    view().innerHTML = `<div class="pane"><div class="pane-in"><div class="pane-head"><h1>Output</h1></div><div id="outBody"><div class="skeleton" style="height:180px"></div></div></div></div>`;
    await drawOutput();
  }
  async function drawOutput() {
    const p = S.p;
    const o = await api('/api/output?name=' + encodeURIComponent(p.name)).catch(() => null);
    const body = $('#outBody');
    if (!body || !o) return;
    S.output = o;
    body.innerHTML = `<div class="bigstats">
        <div><b>${num(p.done)}<small class="dim" style="font-size:15px"> / ${num(p.total)}</small></b><span>pages saved</span></div>
        <div><b>${num(o.words)}</b><span>words</span></div>
        <div><b>${num(p.chars)}</b><span>characters</span></div>
        <div><b>${o.exists ? bytes(o.size) : '–'}</b><span>output file</span></div></div>
      <div class="row wrap" style="margin-bottom:18px">
        <button class="btn primary" data-act="build" ${p.done ? '' : 'disabled'}>${icon('output')}${o.exists ? 'Rebuild the file' : 'Build the file'}</button>
        <button class="btn" data-act="saveCopy" ${p.done ? '' : 'disabled'}>${icon('export')}Save a copy…</button>
        <button class="btn" data-act="showfile" ${o.exists ? '' : 'disabled'}>${icon('folder')}Show in folder</button>
        <button class="btn quiet" data-act="copyAll" ${p.done ? '' : 'disabled'}>${icon('copy')}Copy all text</button></div>
      ${o.exists ? `<div class="sec" style="padding-left:0"><div class="sec-head"><h2>Start of ${esc(o.name)}</h2><span class="dim small">${esc(o.path)}</span></div>
        <pre class="code" style="max-height:52vh;overflow:auto">${esc(o.preview)}${o.truncated ? '\n\n…' : ''}</pre></div>`
        : `<p class="muted">${p.done ? 'The file is built when a run ends, or press Build the file.' : 'Nothing is saved yet. Start scraping first.'}</p>`}`;
  }

  // ------------------------------------------------------------ source

  function viewSource() {
    const p = S.p, s = p.source || {};
    const links = !!(s.links && s.links.trim());
    S.src = { mode: links ? 'links' : 'range' };
    view().innerHTML = `<div class="pane"><div class="pane-in" style="max-width:720px">
      <div class="pane-head"><h1>Source</h1></div>
      <div class="stack" style="gap:16px">
        <div><label class="lbl" for="srTitle">Name</label><input type="text" id="srTitle" value="${esc(p.title)}"></div>
        <div class="seg" id="srMode"><button data-mode="range" class="${links ? '' : 'on'}">Page range</button><button data-mode="links" class="${links ? 'on' : ''}">Pasted links</button></div>
        <div id="srRange" ${links ? 'hidden' : ''}>
          <label class="lbl" for="srUrl">Link, with {n} where the page number goes</label><input type="text" id="srUrl" value="${esc(s.url || '')}" spellcheck="false">
          <div class="row" style="margin-top:10px"><div class="grow"><label class="lbl" for="srStart">From page</label><input type="number" id="srStart" min="0" value="${esc(s.start ?? 1)}"></div>
            <div class="grow"><label class="lbl" for="srEnd">To page</label><input type="number" id="srEnd" min="0" value="${esc(s.end ?? 25)}"></div></div></div>
        <div id="srLinks" ${links ? '' : 'hidden'}><label class="lbl" for="srLinksTa">Links, one per line</label>
          <textarea id="srLinksTa" rows="10" class="mono" spellcheck="false">${esc(s.links || '')}</textarea></div>
        <p class="small dim">Pages already saved stay when they are still in the list. Pages that fall outside it are removed.</p>
        <p class="err" id="srErr" hidden></p>
        <div class="row"><button class="btn primary" data-act="saveSource" ${running() && job().project === p.name ? 'disabled' : ''}>Save changes</button>
          ${running() && job().project === p.name ? '<span class="small dim">Stop the job to change the pages.</span>' : ''}</div>
      </div></div></div>`;
  }

  // ------------------------------------------------------------ settings

  const pending = {};
  let saveTimer = null;
  async function viewSettings() {
    if (!S.p) S.scope = 'defaults';
    else if (!S.scopeSet) S.scope = 'project';
    view().innerHTML = '<div class="setp"><div class="skeleton" style="margin:20px"></div></div>';
    await loadSettings();
    drawSettings();
  }
  async function loadSettings() {
    const name = S.scope === 'project' && S.p ? S.p.name : '';
    S.settings = await api('/api/settings' + (name ? '?name=' + encodeURIComponent(name) : ''));
  }
  function drawSettings() {
    const st = S.settings;
    if (!st || S.route.view !== 'settings') return;
    view().innerHTML = `<div class="setp">
      <nav class="setnav" aria-label="Setting groups">${st.groups.map((g) => `<button data-spy="${g.id}">${esc(g.title)}</button>`).join('')}</nav>
      <div class="setmain"><div class="sethead">
          ${S.p ? `<div class="seg" id="scopeSeg"><button data-scope="project" class="${S.scope === 'project' ? 'on' : ''}">This project</button><button data-scope="defaults" class="${S.scope === 'defaults' ? 'on' : ''}">New projects</button></div>` : '<h2>Settings for new projects</h2>'}
          <span class="grow"></span><span class="saved" id="savedNote" aria-live="polite"></span></div>
        <div class="setbody" id="setBody">${st.groups.map((g) => `<section class="setgroup" id="g-${g.id}"><h2>${esc(g.title)}</h2><p class="intro">${esc(g.intro)}</p>${g.fields.map(fieldHtml).join('')}</section>`).join('')}
          <section class="setgroup" id="g-check"><h2>This PC</h2><p class="intro">Checks the things the scraper needs.</p>
            <div class="row" style="margin-top:10px"><button class="btn" data-act="check">Run the check</button></div><div id="checkOut"></div></section>
        </div></div></div>`;
    $$('[data-spy]').forEach((b) => b.addEventListener('click', () => { const t = $('#g-' + b.dataset.spy); if (t) t.scrollIntoView({ behavior: 'smooth', block: 'start' }); }));
  }
  function fieldHtml(f) {
    const st = S.settings, v = st.values[f.key], changed = v !== st.defaults[f.key];
    let ctl;
    if (f.type === 'bool') ctl = `<label class="toggle"><input type="checkbox" data-key="${f.key}" ${v ? 'checked' : ''}><i></i><span>${v ? 'On' : 'Off'}</span></label>`;
    else if (f.type === 'number') ctl = `<div class="row"><input type="number" data-key="${f.key}" value="${esc(v)}" min="${f.min}" max="${f.max}" step="${f.step}">${f.unit ? `<span class="dim small">${f.unit}</span>` : ''}</div>`;
    else ctl = `<input type="text" data-key="${f.key}" value="${esc(v)}" spellcheck="false">`;
    return `<div class="field" data-field="${f.key}"><div><div class="field-name">${esc(f.label)}${changed ? '<span class="chg" title="Changed from the default"></span>' : ''}</div>
      <div class="field-help">${esc(f.help || '')}</div>${changed ? `<button class="reset" data-reset="${f.key}">Reset</button>` : ''}</div>
      <div class="field-ctl">${ctl}</div></div>`;
  }
  function onSetting(el) {
    const key = el.dataset.key;
    const v = el.type === 'checkbox' ? el.checked : el.value;
    pending[key] = v;
    S.settings.values[key] = el.type === 'number' ? Number(v) : v;
    if (el.type === 'checkbox') el.parentElement.querySelector('span').textContent = v ? 'On' : 'Off';
    const note = $('#savedNote'); if (note) note.textContent = 'Saving…';
    clearTimeout(saveTimer);
    saveTimer = setTimeout(flushSettings, 500);
  }
  async function flushSettings() {
    clearTimeout(saveTimer);
    const changes = { ...pending };
    if (!Object.keys(changes).length) return;
    for (const k of Object.keys(changes)) delete pending[k];
    const body = { scope: S.scope === 'project' && S.p ? 'project' : 'defaults', name: S.p ? S.p.name : '', changes };
    try {
      await api('/api/settings', { body });
      const note = $('#savedNote'); if (note) note.textContent = 'Saved';
      if (S.route.view === 'settings') {
        const focus = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.key : null;
        await loadSettings();
        // only refresh the "changed" markers so typing is never interrupted
        S.settings.groups.forEach((g) => g.fields.forEach((f) => {
          const row = $(`[data-field="${f.key}"]`); if (!row || f.key === focus) return;
          row.outerHTML = fieldHtml(f);
        }));
        if (focus) { const row = $(`[data-field="${focus}"]`); const changed = S.settings.values[focus] !== S.settings.defaults[focus];
          const name = row.querySelector('.field-name'); name.querySelector('.chg')?.remove(); if (changed) name.insertAdjacentHTML('beforeend', '<span class="chg" title="Changed from the default"></span>');
          if (!changed) row.querySelector('.reset')?.remove(); else if (!row.querySelector('.reset')) row.firstElementChild.insertAdjacentHTML('beforeend', `<button class="reset" data-reset="${focus}">Reset</button>`); }
      }
    } catch (e) { toast(e.message, 'error'); }
  }

  // ------------------------------------------------------------ storage and log

  async function viewStorage() {
    view().innerHTML = `<div class="pane"><div class="pane-in"><div class="pane-head"><h1>Storage</h1><span class="grow"></span>
      <button class="btn" data-act="folder">${icon('folder')}Open the projects folder</button></div><div id="stBody"><div class="skeleton" style="height:160px"></div></div></div></div>`;
    drawStorage();
  }
  async function drawStorage() {
    const d = await api('/api/storage').catch((e) => { toast(e.message, 'error'); return null; });
    const box = $('#stBody');
    if (!d || !box) return;
    S.storage = d;
    const total = d.projects.reduce((a, p) => a + p.total, 0);
    box.innerHTML = `<div class="bigstats"><div><b>${bytes(total)}</b><span>used by ${d.projects.length} project${d.projects.length === 1 ? '' : 's'}</span></div></div>
      <p class="small dim" style="margin-bottom:14px">${esc(d.root)}</p>
      ${d.projects.length ? `<div class="cast">${d.projects.map((p) => `<div class="card"><div class="row"><b class="grow">${esc(p.title)}</b><span class="muted">${bytes(p.total)}</span></div>
        <div class="stacked"><i style="width:${total ? Math.max(2, p.chapters / (p.total || 1) * 100) : 0}%;background:var(--seal)"></i><i style="width:${p.output / (p.total || 1) * 100}%;background:var(--ok)"></i></div>
        <div class="legend"><span><i style="background:var(--seal)"></i>Pages ${bytes(p.chapters)}</span><span><i style="background:var(--ok)"></i>Combined file ${bytes(p.output)}</span></div>
        <div class="act-row"><button class="btn slim" data-openp="${esc(p.name)}">${icon('folder')}Open</button>
          <button class="btn slim" data-clean="${esc(p.name)}" title="Removes failed-page notes and the rebuilt file; saved pages stay">Tidy</button>
          <button class="btn slim danger" data-del="${esc(p.name)}">Delete</button></div></div>`).join('')}</div>` : '<p class="muted">No projects yet.</p>'}`;
  }
  async function viewLog() {
    view().innerHTML = `<div class="logp"><div class="row"><h1 class="grow">Log</h1>
      <button class="btn" data-act="copyLog">${icon('copy')}Copy</button></div><div class="logbox" id="logBox" tabindex="0"></div></div>`;
    loadLogs();
  }
  async function loadLogs() {
    const d = await api('/api/logs').catch(() => null);
    const box = $('#logBox');
    if (!d || !box) return;
    S.logs = d.lines;
    const stick = box.scrollTop + box.clientHeight >= box.scrollHeight - 30;
    box.innerHTML = d.lines.length ? d.lines.map((l) => `<div class="${/FAILED|Error|stopped unexpectedly/.test(l) ? 'e' : /Trying again|Paus|Stopp/.test(l) ? 'w' : ''}">${esc(l)}</div>`).join('') : '<span class="dim">Nothing yet. Progress appears here while a job runs.</span>';
    if (stick) box.scrollTop = box.scrollHeight;
  }

  const VIEWS = { chapters: viewChapters, output: viewOutput, source: viewSource, settings: viewSettings, storage: viewStorage, log: viewLog };
  const UPDATES = { chapters: updateChapters, log: loadLogs };

  // ------------------------------------------------------------ actions

  const copyText = async (text, ok) => {
    try { await navigator.clipboard.writeText(text); toast(ok || 'Copied.', 'ok'); }
    catch (e) { toast('Could not copy. Select the text and press Ctrl+C.', 'error'); }
  };
  const ACTIONS = {
    new: openNew,
    queueStart: attempt(async () => { await api('/api/queue/start', { body: {} }); await tick(); }),
    scheduleThis: () => schedule(S.open),
    unscheduleThis: () => unschedule(S.open),
    run: () => startJob(),
    pause: attempt(async () => { await api('/api/job/pause', { body: {} }); await tick(); }),
    stopAsk: () => { S.stopConfirm = true; renderDock(); $('#dock [data-act="stopNo"]')?.focus(); },
    stopNo: () => { S.stopConfirm = false; renderDock(); },
    stopYes: attempt(async () => { S.stopConfirm = false; await api('/api/job/stop', { body: {} }); await tick(); }),
    folder: attempt(() => api('/api/open', { body: { what: 'root' } })),
    showfile: attempt(async () => { await api('/api/export', { body: { name: S.open } }); await api('/api/open', { body: { name: S.open, what: 'output', reveal: true } }); }),
    build: attempt(async () => { const r = await api('/api/export', { body: { name: S.open } }); toast(`Built a file with ${num(r.count)} pages.`, 'ok'); await drawOutput(); }),
    saveCopy: attempt(async () => { const r = await api('/api/save_copy', { body: { name: S.open }, timeout: 120000 }); if (r.saved) toast('Saved.', 'ok'); }),
    copyAll: attempt(async () => { await api('/api/export', { body: { name: S.open } }); const r = await api('/api/output?name=' + encodeURIComponent(S.open) + '&full=1'); await copyText(r.preview, 'All text copied.'); }),
    copyChapter: () => S.chapter && copyText(S.chapter.text, 'Page copied.'),
    redoChapter: () => S.chapter && startJob({ keys: [S.chapter.key], redo: true }),
    openPage: () => S.chapter && attempt(() => api('/api/open', { body: { url: S.chapter.url } }))(),
    copyLog: () => copyText(S.logs.join('\n'), 'Log copied.'),
    saveSource: attempt(async () => {
      const err = $('#srErr'); err.hidden = true;
      const links = !$('#srLinks').hidden;
      const body = { name: S.open, title: $('#srTitle').value, start: $('#srStart').value, end: $('#srEnd').value };
      if (links) body.links = $('#srLinksTa').value; else body.url = $('#srUrl').value;
      try { await api('/api/source', { body }); toast('Saved.', 'ok'); S.sel = null; await loadProject(); updateWork(); viewSource(); }
      catch (e) { err.textContent = e.message; err.hidden = false; }
    }),
    check: attempt(async () => {
      const d = await api('/api/system');
      $('#checkOut').innerHTML = `<div class="doctor"><span class="${d.browser ? 'OK' : 'FAIL'}">${d.browser ? 'OK  ' : 'FAIL'}</span> Browser (Chromium) ${d.browser ? 'is installed' : 'is missing: run build_app.bat once'}\n<span class="OK">OK  </span> Projects folder: ${esc(d.root)}\\projects\n<span class="${d.frozen ? 'OK' : 'WARN'}">${d.frozen ? 'OK  ' : 'WARN'}</span> Python for the scraper: ${esc(d.python)}</div>`;
    }),
  };

  document.addEventListener('click', (e) => {
    if (menuEl && !e.target.closest('.ctx')) closeMenu();
    const t = e.target;
    const np = t.closest('[data-np]');
    if (np) {
      const a = np.dataset.np;
      if (a === 'cancel') return closeNew();
      if (a === 'mode') { readNew(); S.newProject.mode = np.dataset.mode; return drawNew(); }
      return createProject(a === 'start');
    }
    const open = t.closest('[data-open]');
    if (open && !t.closest('.cover-more')) return void openProject(open.dataset.open);
    const more = t.closest('[data-more]');
    if (more) { const r = more.getBoundingClientRect(); return projectMenu(more.dataset.more, r.left, r.bottom + 4); }
    const qd = t.closest('[data-qdel]');
    if (qd) return void unschedule(qd.dataset.qdel);
    const qm = t.closest('[data-qmove]');
    if (qm) return void attempt(async () => { await api('/api/queue/move', { body: { name: qm.dataset.qmove, up: true } }); await tick(); })();
    const act = t.closest('[data-act]');
    if (act && ACTIONS[act.dataset.act]) return void ACTIONS[act.dataset.act]();
    const row = t.closest('.prow');
    if (row) return void showChapter(row.dataset.key);
    const chip = t.closest('[data-filter]');
    if (chip) { S.filter = chip.dataset.filter; return renderRows(); }
    const scope = t.closest('[data-scope]');
    if (scope) { S.scope = scope.dataset.scope; S.scopeSet = true; return void viewSettings(); }
    const rs = t.closest('[data-reset]');
    if (rs) return void attempt(async () => {
      await api('/api/settings/reset', { body: { scope: S.scope === 'project' && S.p ? 'project' : 'defaults', name: S.p ? S.p.name : '', keys: [rs.dataset.reset] } });
      await loadSettings(); drawSettings();
    })();
    const mode = t.closest('#srMode [data-mode]');
    if (mode) { $$('#srMode button').forEach((b) => b.classList.toggle('on', b === mode)); $('#srRange').hidden = mode.dataset.mode !== 'range'; $('#srLinks').hidden = mode.dataset.mode !== 'links'; return; }
    const op = t.closest('[data-openp]');
    if (op) return void attempt(() => api('/api/open', { body: { name: op.dataset.openp, what: 'project' } }))();
    const cl = t.closest('[data-clean]');
    if (cl) return void attempt(async () => { const r = await api('/api/storage/clean', { body: { name: cl.dataset.clean } }); toast(`Freed ${bytes(r.freed)}.`, 'ok'); drawStorage(); })();
    const del = t.closest('[data-del]');
    if (del) return void deleteProject(del.dataset.del);
  });
  document.addEventListener('contextmenu', (e) => {
    const c = e.target.closest('.cover');
    if (c) { e.preventDefault(); projectMenu(c.dataset.name, e.clientX, e.clientY); }
  });
  document.addEventListener('input', (e) => { if (e.target.matches('[data-key]')) onSetting(e.target); });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      if (S.ask) return S.ask.cancel();
      if (menuEl) return closeMenu();
      if (S.newProject) return closeNew();
    }
    if (e.key === 'Enter' && e.target.matches('#newDlg input')) { e.preventDefault(); return void createProject(false); }
    if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('.cover-art, .prow')) {
      e.preventDefault(); e.target.click();
    }
    if (e.ctrlKey && !e.shiftKey && !e.altKey) {
      if (e.key === 'n') { e.preventDefault(); if (S.route.view === 'home') openNew(); else { go('home'); setTimeout(openNew, 100); } }
      if (e.key === 'o') { e.preventDefault(); go('home'); }
    }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      const row = e.target.closest && e.target.closest('.prow');
      if (row) { const n = e.key === 'ArrowDown' ? row.nextElementSibling : row.previousElementSibling; if (n) { e.preventDefault(); n.focus(); showChapter(n.dataset.key); } }
    }
  });
  window.addEventListener('beforeunload', () => { clearTimeout(saveTimer); flushSettings(); });
  window.addEventListener('hashchange', () => { flushSettings(); route(); });

  // The window asks this when it is closed during a job.
  window.scrapperAskClose = async () => {
    fetch('/api/window/asked', { method: 'POST' });
    const r = await ask({ title: 'A job is running', text: 'Pause finishes the page in hand, then closes. Nothing saved is lost, and it continues next time.',
      buttons: [{ label: 'Keep working', value: null }, { label: 'Pause and close', value: 'pause', kind: 'primary' }, { label: 'Stop now and close', value: 'stop', kind: 'danger' }] });
    if (r) fetch('/api/window/close', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ how: r }) });
  };

  // ------------------------------------------------------------ start

  (async function start() {
    await tick();
    if (job().running && !location.hash) location.hash = '#home';
    route();
    setInterval(tick, 1000);
  })();
})();
