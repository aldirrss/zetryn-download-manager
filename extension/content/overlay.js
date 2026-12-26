// The floating button and its menu.
globalThis.ZDM ??= {};

(() => {
  const SHRINK_MS = 3000;
  const MENU_WIDTH = 330;
  const CSS = `
    :host { all: initial; }
    * { box-sizing: border-box; font: 500 13px/1.35 system-ui, sans-serif; }
    button { border: 0; padding: 0; margin: 0; background: none; color: inherit; cursor: pointer; text-align: left; }
    svg { width: 16px; height: 16px; flex: none; fill: none; stroke: currentColor; stroke-width: 2.6;
      stroke-linecap: round; stroke-linejoin: round; }

    .bar { display: flex; margin-left: auto; width: max-content; height: 42px; border-radius: 21px; overflow: hidden;
      background: #1668dc; color: #fff; box-shadow: 0 0 0 2px #fff, 0 6px 20px #0008; }
    .main { display: flex; align-items: center; height: 42px; padding: 0 5px; }
    .main:hover, .tuck:hover { background: #1f78f2; }
    .bar button:focus-visible { outline: 3px solid #ffd54a; outline-offset: -4px; border-radius: 21px; }
    .disc { display: grid; place-items: center; width: 32px; height: 32px; border-radius: 50%; background: #fff; color: #1668dc; }
    .label { max-width: 130px; padding: 0 9px; overflow: hidden; white-space: nowrap; font-size: 14px; font-weight: 700;
      transition: max-width .2s, padding .2s; }
    .tuck { display: grid; place-items: center; width: 38px; overflow: hidden; border-left: 1px solid #ffffff55; transition: width .2s; }
    .untuck { display: none; place-items: center; width: 22px; height: 42px; }
    .bar.small:not(:hover, :focus-within) .label { max-width: 0; padding: 0; }
    .bar.small:not(:hover, :focus-within) .tuck { width: 0; border: 0; }
    .bar.tucked { border-radius: 10px 0 0 10px; }
    .bar.tucked .main, .bar.tucked .tuck { display: none; }
    .bar.tucked .untuck { display: grid; }

    .menu { display: flex; flex-direction: column; margin-top: 10px; width: ${MENU_WIDTH}px; overflow: hidden;
      border-radius: 14px; background: #fff; color: #1d2330; box-shadow: 0 0 0 1px #0002, 0 14px 44px #000a; }
    .menu[hidden] { display: none; }
    .head { display: flex; gap: 11px; align-items: center; padding: 13px; }
    .preview { flex: none; width: 76px; height: 44px; border-radius: 6px; background: linear-gradient(135deg, #8fa5ba, #33475e); }
    .title { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
      overflow-wrap: anywhere; font-weight: 700; line-height: 1.3; }
    .meta { color: #5d6675; font-size: 12px; }
    .tabs { display: flex; margin: 0 13px 6px; padding: 3px; border-radius: 8px; background: #e9edf2; }
    .tabs button { flex: 1; padding: 5px; border-radius: 6px; text-align: center; color: #485163; }
    .tabs [aria-pressed=true] { background: #fff; color: #1d2330; font-weight: 700; box-shadow: 0 1px 3px #0003; }
    .list { overflow: auto; scrollbar-width: thin; scrollbar-color: #b6bfcc transparent; }
    .row { display: flex; align-items: center; gap: 8px; width: 100%; height: 40px; padding: 0 15px; }
    .row:hover, .row:focus-visible, .row.first { background: #1668dc; color: #fff; outline: 0; }
    .list:hover .row.first:not(:hover) { background: #e4eefc; color: #1d2330; }
    .name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 14px; font-weight: 600; }
    .tag { flex: none; padding: 0 4px; border: 1.5px solid; border-radius: 4px; font-size: 11px; font-weight: 700; opacity: .75; }
    .detail { margin-left: auto; white-space: nowrap; font-variant-numeric: tabular-nums; opacity: .85; }
    .text { padding: 14px 15px; overflow-wrap: anywhere; font-size: 14px; }
    .foot { display: flex; justify-content: space-between; gap: 12px; margin-top: 5px; padding: 4px 7px; border-top: 1px solid #e3e7ed; }
    .foot button { padding: 7px 8px; border-radius: 6px; color: #4c5565; }
    .foot button:hover, .foot button:focus-visible { background: #e9edf2; color: #1d2330; outline: 0; }
    .busy { display: flex; align-items: center; }
    .spin { flex: none; width: 16px; height: 16px; margin-left: 15px; border: 2px solid #d5dbe3; border-top-color: #1668dc;
      border-radius: 50%; animation: spin .8s linear infinite; }
    @keyframes spin { to { transform: rotate(1turn); } }
    @media (prefers-reduced-motion: reduce) { .spin { animation-duration: 3s; } .label, .tuck { transition: none; } }`;

  const ICONS = {
    download: 'M12 4v11m-5-5 5 5 5-5M5 20h14', minus: 'M6 12h12', back: 'm15 6-6 6 6 6', play: 'M8 5l11 7-11 7z', next: 'm9 6 6 6-6 6',
  };

  const ERRORS = {
    login_required: 'This video needs a login or a subscription.',
    drm: 'This video is protected by DRM and cannot be downloaded.',
    region_blocked: 'This video is not available in your region.',
    unavailable: 'This video is unavailable or was removed.',
    link_expired: 'The video link has expired. Reload the page and try again.',
    network: 'Connection problem. Try again.',
    disk_full: 'Not enough disk space.',
    storage_missing: 'The storage drive is not connected.',
    app_missing: 'The Zetryn Download Manager app is not installed or cannot start.',
    unsupported: 'The player on this page is not supported yet.',
    not_played: 'Play the video first, then try again.',
    reloaded: 'The extension was updated. Reload this page.',
    unknown: 'Something went wrong. Try again.',
  };

  function element(tag, className, ...children) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.append(...children.filter((child) => child !== undefined && child !== ''));
    return node;
  }

  function icon(name) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    path.setAttribute('d', ICONS[name]);
    svg.append(path);
    return svg;
  }

  function button(className, action, ...children) {
    const node = element('button', className, ...children);
    node.type = 'button';
    node.addEventListener('click', action);
    return node;
  }

  ZDM.sizeLabel = (bytes) => {
    if (!bytes) return '';
    const mb = bytes / 1048576;
    if (mb >= 1024) return `${(mb / 1024).toFixed(1)} GB`;
    return `${mb < 10 ? mb.toFixed(1) : Math.round(mb)} MB`;
  };

  ZDM.qualityTag = (height) => {
    if (height >= 4320) return '8K';
    if (height >= 2160) return '4K';
    if (height >= 1440) return '2K';
    return height >= 720 ? 'HD' : '';
  };

  ZDM.durationLabel = (seconds) => {
    if (!Number.isFinite(seconds) || seconds < 1) return '';
    const parts = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, Math.floor(seconds) % 60];
    if (!parts[0]) parts.shift();
    return parts.map((part, index) => (index ? String(part).padStart(2, '0') : part)).join(':');
  };

  /** What the menu says once the app has answered a download request. */
  ZDM.addedLabel = ({ existing, asking } = {}) => {
    if (asking) return 'Continue in the ZDM window';
    return existing ? 'Already in ZDM' : '✓ Added to downloads';
  };

  ZDM.Overlay = class {
    /** actions: probe(choice), enqueue(result, format, replace), open(jobId), show(), login(), tuck(tucked), disableSite() */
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

      const main = button('main', () => (this.menu.hidden ? this.openMenu() : this.closeMenu()),
        element('span', 'disc', icon('download')), element('span', 'label', 'Download video'));
      main.setAttribute('aria-label', 'Download video');
      const tuck = button('tuck', () => this.actions.tuck(true), icon('minus'));
      const untuck = button('untuck', () => this.actions.tuck(false), icon('back'));
      for (const [node, label] of [[tuck, 'Hide at the edge'], [untuck, 'Show the download button']]) {
        node.title = label;
        node.setAttribute('aria-label', label);
      }
      this.bar = element('div', 'bar', main, tuck, untuck);
      this.menu = element('div', 'menu');
      this.menu.hidden = true;
      root.append(this.bar, this.menu);
      // Players react to clicks and keys on their surface; ours must not reach them.
      for (const type of ['click', 'dblclick', 'mousedown', 'mouseup', 'pointerdown', 'pointerup', 'keydown', 'keyup']) {
        this.host.addEventListener(type, (event) => event.stopPropagation());
      }
    }

    attach(video) {
      if (video === this.video) return;
      this.closeMenu();
      this.video = video;
      this.raise();
      this.reposition();
    }

    detach() {
      if (!this.video) return;
      this.closeMenu();
      this.video = null;
      this.host.remove();
    }

    setTucked(tucked) {
      this.bar.classList.toggle('tucked', tucked);
      if (tucked) this.closeMenu(); else this.expand();
      if (this.video) this.reposition();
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
      const width = document.documentElement.clientWidth;
      const tucked = this.bar.classList.contains('tucked');
      const edge = width - Math.min(rect.right, width);
      let right = tucked ? edge : Math.max(8, edge + 12);
      // A video at the left side has no room for the menu, so the menu may reach past it.
      if (!this.menu.hidden) right = Math.max(8, Math.min(right, width - MENU_WIDTH - 8));
      const top = Math.max(8, rect.top + ZDM.buttonOffset(location));
      const style = `${right}px ${top}px`;
      if (style === this.lastPosition) return;
      this.lastPosition = style;
      this.host.style.right = `${right}px`;
      this.host.style.top = `${top}px`;
      this.menu.style.maxHeight = `${Math.max(160, innerHeight - top - 60)}px`;
    }

    /** Shows the full button, which shrinks to a circle after a while. */
    expand() {
      this.bar.classList.remove('small');
      clearTimeout(this.shrinkTimer);
      this.shrinkTimer = setTimeout(() => this.menu.hidden && this.bar.classList.add('small'), SHRINK_MS);
    }

    closeMenu() {
      this.session += 1;
      this.menu.hidden = true;
      this.menu.replaceChildren();
      this.expand();
    }

    render(...nodes) {
      this.menu.hidden = false;
      this.menu.replaceChildren(...nodes);
      this.bar.classList.remove('small');
      if (this.video) this.reposition();
    }

    row({ name, tag, detail, symbol = 'download', first }, action) {
      return button(`row${first ? ' first' : ''}`, action, element('span', 'name', name),
        tag ? element('span', 'tag', tag) : '', element('span', 'detail', detail ?? ''), icon(symbol));
    }

    head(title) {
      const preview = element('canvas', 'preview');
      [preview.width, preview.height] = [152, 88];
      const { videoWidth, videoHeight, readyState, duration } = this.video;
      if (readyState >= 2 && videoWidth) {
        const scale = Math.max(152 / videoWidth, 88 / videoHeight);
        const [width, height] = [videoWidth * scale, videoHeight * scale];
        preview.getContext('2d').drawImage(this.video, (152 - width) / 2, (88 - height) / 2, width, height);
      }
      const meta = [location.hostname.replace(/^www\./, ''), ZDM.durationLabel(duration)].filter(Boolean).join(' · ');
      return element('div', 'head', preview, element('div', '', element('div', 'title', title), element('div', 'meta', meta)));
    }

    foot() {
      return element('div', 'foot', button('', () => this.showApp(), 'Open ZDM'),
        button('', () => this.actions.disableSite(), 'Turn off on this site'));
    }

    fail(reply) {
      const code = reply?.error_code;
      this.render(element('div', 'text', ERRORS[code] ?? ERRORS.unknown), element('div', 'list',
        code === 'login_required' ? this.row({ name: 'Use my login on this site', symbol: 'next' },
          () => this.run('Opening…', () => this.actions.login(), () => this.closeMenu())) : '',
        code === 'reloaded' ? '' : this.row({ name: 'Try again', symbol: 'next' }, () => this.openMenu())), this.foot());
    }

    /** Runs a request and drops its answer if the menu was closed or moved on meanwhile. */
    async run(text, work, then) {
      const session = ++this.session;
      this.render(element('div', 'busy', element('div', 'spin'), element('div', 'text', text)));
      const reply = await work();
      if (session !== this.session) return;
      if (reply?.ok) then(reply); else this.fail(reply);
    }

    openMenu(choice) {
      this.run('Reading formats…', () => this.actions.probe(choice), (reply) => {
        if (reply.choose) this.showOthers(reply.choose);
        else if (reply.payload.existing) this.showExisting(reply); else this.showFormats(reply, false);
      });
    }

    showExisting(reply) {
      const { job_id: jobId, state } = reply.payload.existing;
      const done = state === 'done';
      this.render(this.head(reply.payload.title),
        element('div', 'text', done ? 'You already downloaded this video.' : 'This video is already in the queue.'),
        element('div', 'list', ...(done ? [
          this.row({ name: 'Play', symbol: 'play', first: true }, () => this.run('Opening…', () => this.actions.open(jobId), () => this.closeMenu())),
          this.row({ name: 'Download again', detail: 'replaces the old file' }, () => this.showFormats(reply, true))] : [])),
        this.foot());
    }

    showFormats(reply, replace, audio = false) {
      const { title, heights } = reply.payload;
      const choose = (format) => () => this.run('Adding…', () => this.actions.enqueue(reply, format, replace), (added) => this.showQueued(added.payload));
      const tab = (label, forAudio) => {
        const node = button('', () => this.showFormats(reply, replace, forAudio), label);
        node.setAttribute('aria-pressed', String(audio === forAudio));
        return node;
      };
      // The best quality is the highest one, so that one needs no second row.
      const [best, ...rest] = heights.filter(({ height }) => height >= 10);
      const rows = audio ? [this.row({ name: 'Original quality', first: true }, choose('audio'))] : [
        this.row({ name: 'Best quality', tag: best && (best.height >= 1440 ? ZDM.qualityTag(best.height) : `${best.height}p`), detail: ZDM.sizeLabel(best?.size), first: true }, choose('best')),
        ...rest.map(({ height, size }) => this.row({ name: `${height}p`, tag: ZDM.qualityTag(height), detail: ZDM.sizeLabel(size) }, choose(String(height))))];
      if (reply.others?.length) {
        rows.push(this.row({ name: 'Other videos on this page', detail: `${reply.others.length}`, symbol: 'next' }, () => this.showOthers(reply.others)));
      }
      this.render(this.head(title), element('div', 'tabs', tab('Video', false), tab('Audio only', true)),
        element('div', 'list', ...rows), this.foot());
    }

    showOthers(videos) {
      this.render(element('div', 'text', 'This page loaded several videos. Choose one:'),
        element('div', 'list', ...videos.map(({ url, name, kind, size }) => this.row(
          { name: name || kind, detail: ZDM.sizeLabel(size) || kind.toUpperCase(), symbol: 'next' }, () => this.openMenu(url)))),
        this.foot());
    }

    showQueued(added) {
      const session = this.session;
      this.render(element('div', 'text', ZDM.addedLabel(added)), this.foot());
      setTimeout(() => session === this.session && this.closeMenu(), 5000);
    }

    showApp() {
      this.run('Opening…', () => this.actions.show(), () => this.closeMenu());
    }
  };
})();
