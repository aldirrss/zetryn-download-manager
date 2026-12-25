// The floating button and its menu.
globalThis.ZDM ??= {};

(() => {
  const FADE_MS = 2500;
  const CSS = `
    :host { all: initial; }
    * { box-sizing: border-box; font: 500 13px/1.35 system-ui, sans-serif; }
    .bar { display: flex; justify-content: flex-end; transition: opacity .25s; }
    .bar.idle { opacity: .4; }
    .bar:hover, .bar:focus-within { opacity: 1; }
    button { border: 0; cursor: pointer; color: #fff; background: #1f6feb; }
    button:hover { background: #3b82f6; }
    button:focus-visible { outline: 2px solid #fff; outline-offset: -3px; }
    .main { padding: 8px 12px; border-radius: 8px 0 0 8px; display: flex; gap: 6px; align-items: center; }
    .close { padding: 8px 9px; border-radius: 0 8px 8px 0; border-left: 1px solid #ffffff40; }
    .main svg { width: 15px; height: 15px; }
    .menu { margin-top: 6px; width: 264px; max-height: 320px; overflow: auto; padding: 6px;
      border-radius: 10px; background: #17191e; color: #f2f4f8; box-shadow: 0 8px 28px #0009; }
    .title { padding: 6px 8px; color: #b6bdc9; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .text { padding: 6px 8px; overflow-wrap: anywhere; }
    .item { display: flex; justify-content: space-between; gap: 10px; width: 100%; padding: 8px;
      border-radius: 6px; background: none; text-align: left; }
    .item:hover { background: #2b303a; }
    .item span:first-child { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .item span + span { color: #98a1b0; white-space: nowrap; }
    .minor { color: #98a1b0; font-size: 12px; margin-top: 4px; border-top: 1px solid #ffffff1a; border-radius: 0; }
    .spin { width: 14px; height: 14px; margin: 8px; border: 2px solid #ffffff40; border-top-color: #fff;
      border-radius: 50%; animation: spin .8s linear infinite; }
    .row { display: flex; align-items: center; }
    @keyframes spin { to { transform: rotate(1turn); } }
    @media (prefers-reduced-motion: reduce) { .spin { animation-duration: 3s; } .bar { transition: none; } }`;

  const ERRORS = {
    login_required: 'Video ini perlu login atau langganan.',
    drm: 'Video ini dilindungi DRM, jadi tidak bisa diunduh.',
    region_blocked: 'Video ini tidak tersedia di wilayah Anda.',
    unavailable: 'Video tidak tersedia atau sudah dihapus.',
    link_expired: 'Link video sudah kedaluwarsa. Muat ulang halaman, lalu coba lagi.',
    network: 'Koneksi bermasalah. Coba lagi.',
    disk_full: 'Ruang penyimpanan tidak cukup.',
    storage_missing: 'Drive penyimpanan tidak terpasang.',
    app_missing: 'Aplikasi Zetryn Download Manager belum terpasang atau tidak bisa dijalankan.',
    unsupported: 'Player di halaman ini belum didukung.',
    reloaded: 'Extension baru diperbarui. Muat ulang halaman ini.',
    unknown: 'Terjadi kesalahan. Coba lagi.',
  };

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function sizeLabel(bytes) {
    if (!bytes) return '';
    const mb = bytes / 1048576;
    if (mb >= 1024) return `± ${(mb / 1024).toFixed(1).replace('.', ',')} GB`;
    return `± ${mb < 10 ? mb.toFixed(1).replace('.', ',') : Math.round(mb)} MB`;
  }

  ZDM.Overlay = class {
    /** actions: probe(choice), enqueue(result, format, replace), open(jobId), show(), login(), dismiss(), disableSite() */
    constructor(actions) {
      this.actions = actions;
      this.video = null;
      this.session = 0; // Answers that belong to a closed menu are ignored.
      this.host = document.createElement('zdm-overlay');
      this.host.popover = 'manual'; // The top layer keeps it visible over fullscreen players.
      this.host.style.cssText = 'all:initial;position:fixed;inset:auto;margin:0;padding:0;border:0;'
        + 'background:none;overflow:visible;width:max-content;height:max-content;z-index:2147483647';
      const root = this.host.attachShadow({ mode: 'closed' });
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(CSS);
      root.adoptedStyleSheets = [sheet];

      this.bar = element('div', 'bar');
      const main = element('button', 'main');
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.setAttribute('viewBox', '0 0 24 24');
      const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      for (const [name, value] of Object.entries({ d: 'M12 4v11m-5-5 5 5 5-5M5 20h14', fill: 'none', stroke: 'currentColor', 'stroke-width': 2.4, 'stroke-linecap': 'round' })) path.setAttribute(name, value);
      svg.append(path);
      main.append(svg, 'Download video');
      const close = element('button', 'close', '✕');
      close.setAttribute('aria-label', 'Sembunyikan untuk video ini');
      main.addEventListener('click', () => (this.menu.hidden ? this.openMenu() : this.closeMenu()));
      close.addEventListener('click', () => this.actions.dismiss());
      this.bar.append(main, close);
      this.menu = element('div', 'menu');
      this.menu.hidden = true;
      this.menu.style.display = 'none';
      root.append(this.bar, this.menu);
      // Players react to clicks and keys on their surface; ours must not reach them.
      for (const type of ['click', 'dblclick', 'mousedown', 'mouseup', 'pointerdown', 'pointerup', 'keydown', 'keyup']) {
        this.host.addEventListener(type, (event) => event.stopPropagation());
      }
      this.wake = this.wake.bind(this);
    }

    attach(video) {
      if (video === this.video) return;
      this.closeMenu();
      this.video = video;
      this.raise();
      this.reposition();
      this.wake();
    }

    detach() {
      if (!this.video) return;
      this.closeMenu();
      this.video = null;
      this.host.remove();
    }

    /** Called on every attach and fullscreen change. Appending again also renews our place in the top layer. */
    raise() {
      if (!this.video) return;
      // Fullscreen makes everything outside its element unclickable, so move inside when possible.
      const full = document.fullscreenElement;
      const parent = full ? ZDM.innermost(full) : document.documentElement;
      parent.append(this.host);
      if (!this.host.matches(':popover-open')) this.host.showPopover();
    }

    reposition() {
      const rect = this.video.getBoundingClientRect();
      const right = Math.max(8, document.documentElement.clientWidth - Math.min(rect.right, innerWidth) + 10);
      const top = Math.max(8, rect.top + ZDM.buttonOffset(location));
      const style = `${right}px ${top}px`;
      if (style === this.lastPosition) return;
      this.lastPosition = style;
      this.host.style.right = `${right}px`;
      this.host.style.top = `${top}px`;
    }

    wake() {
      this.bar.classList.remove('idle');
      clearTimeout(this.fadeTimer);
      this.fadeTimer = setTimeout(() => this.menu.hidden && this.bar.classList.add('idle'), FADE_MS);
    }

    closeMenu() {
      this.session += 1;
      this.menu.hidden = true;
      this.menu.style.display = 'none';
      this.menu.replaceChildren();
      this.wake();
    }

    render(...nodes) {
      this.menu.hidden = false;
      this.menu.style.display = 'block';
      this.menu.replaceChildren(...nodes);
    }

    item(label, detail, action, className = '') {
      const button = element('button', `item ${className}`);
      button.append(element('span', '', label), element('span', '', detail));
      button.addEventListener('click', action);
      return button;
    }

    busy(text) {
      const row = element('div', 'row');
      row.append(element('div', 'spin'), element('div', 'text', text));
      this.render(row);
    }

    fail(reply) {
      this.render(element('div', 'text', ERRORS[reply?.error_code] ?? ERRORS.unknown),
        ...(reply?.error_code === 'login_required'
          ? [this.item('Pakai login saya di situs ini', '', () => this.run('Membuka…', () => this.actions.login(), () => this.closeMenu()))] : []),
        ...(reply?.error_code === 'reloaded' ? [] : [this.item('Coba lagi', '', () => this.openMenu())]),
        this.disableItem());
    }

    disableItem() {
      return this.item('Matikan tombol di situs ini', '', () => this.actions.disableSite(), 'minor');
    }

    /** Runs a request and drops its answer if the menu was closed or moved on meanwhile. */
    async run(text, work, then) {
      const session = ++this.session;
      this.busy(text);
      const reply = await work();
      if (session !== this.session) return;
      if (reply?.ok) then(reply); else this.fail(reply);
    }

    openMenu(choice) {
      this.run('Membaca format…', () => this.actions.probe(choice), (reply) => {
        if (reply.choose) this.showOthers(reply.choose);
        else if (reply.payload.existing) this.showExisting(reply); else this.showFormats(reply, false);
      });
    }

    showExisting(reply) {
      const { job_id: jobId, state } = reply.payload.existing;
      const done = state === 'done';
      this.render(element('div', 'title', reply.payload.title),
        element('div', 'text', done ? 'Video ini sudah pernah diunduh.' : 'Video ini sedang ada di antrean.'),
        ...(done ? [this.item('Putar', '', () => this.run('Membuka…', () => this.actions.open(jobId), () => this.closeMenu())),
          this.item('Unduh ulang', 'mengganti yang lama', () => this.showFormats(reply, true))] : []),
        this.item('Buka ZDM', '', () => this.showApp()));
    }

    showFormats(reply, replace) {
      const { title, heights } = reply.payload;
      const choose = (format) => () => this.run('Menambahkan…', () => this.actions.enqueue(reply, format, replace), (added) => this.showQueued(added.payload?.existing));
      this.render(element('div', 'title', title),
        this.item('Terbaik', '', choose('best')),
        ...heights.filter(({ height }) => height >= 10).map(({ height, size }) => this.item(`${height}p`, sizeLabel(size), choose(String(height)))),
        this.item('Audio saja', '', choose('audio')),
        ...(reply.others?.length ? [this.item('Video lain di halaman ini', `${reply.others.length}`, () => this.showOthers(reply.others))] : []),
        this.disableItem());
    }

    showOthers(videos) {
      this.render(element('div', 'title', 'Pilih video'),
        ...videos.map(({ url, name, kind, size }) => this.item(name.slice(0, 26) || kind, sizeLabel(size) || kind.toUpperCase(), () => this.openMenu(url))));
    }

    showQueued(existing) {
      const session = this.session;
      this.render(element('div', 'text', existing ? 'Sudah ada di ZDM' : '✓ Masuk antrean unduhan'), this.item('Buka ZDM', '', () => this.showApp()));
      setTimeout(() => session === this.session && this.closeMenu(), 5000);
    }

    showApp() {
      this.run('Membuka…', () => this.actions.show(), () => this.closeMenu());
    }
  };
})();
