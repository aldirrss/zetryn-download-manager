// Connects detection, the button, and the background worker.
(() => {
  // A page that loads during an installation gets this script twice.
  if (ZDM.isRunning?.()) return;
  const { runtime } = chrome;
  ZDM.isRunning = () => Boolean(runtime?.id);

  const SCAN_MS = 1000;
  const videos = new Set();
  const dismissed = new WeakMap(); // video -> the address it was dismissed for
  let enabled = true;
  let frame = 0;
  let address = location.href;

  // The owner means the site in the address bar, also when the player is embedded from elsewhere.
  const site = (() => {
    try {
      return new URL([...location.ancestorOrigins].at(-1)).hostname || location.hostname;
    } catch {
      return location.hostname;
    }
  })();

  const resolve = (video) => ZDM.resolveVideoUrl(video, location);
  const identity = (video) => resolve(video) ?? `${location.href} ${video.currentSrc}`;
  const known = ZDM.hasResolver(location.hostname);

  async function send(message) {
    // After an extension update, scripts already in open pages lose their connection.
    if (!runtime?.id) return { ok: false, error_code: 'reloaded' };
    try {
      return await chrome.runtime.sendMessage(message);
    } catch (error) {
      return { ok: false, error_code: runtime?.id ? 'unknown' : 'reloaded', message: String(error) };
    }
  }

  const overlay = new ZDM.Overlay({
    async probe(choice) {
      const { video } = overlay;
      const url = resolve(video);
      if (known) return url ? send({ type: 'probe', pages: [url] }) : { ok: false, error_code: 'unsupported' };
      const reply = await send({ type: 'probe', detect: true, choice, playing: video.currentSrc, pages: [location.href].filter((page) => /^https?:/.test(page)) });
      // Many players only load their video once it plays.
      const waiting = reply.error_code === 'unsupported' && !video.played.length;
      return waiting ? { ...reply, error_code: 'not_played' } : reply;
    },
    enqueue: (reply, format, replace) => send({ type: 'enqueue', source: reply.source, video: reply.payload, format, replace }),
    open: (jobId) => send({ type: 'open', job_id: jobId, target: 'file' }),
    show: () => send({ type: 'show' }),
    login: () => send({ type: 'login' }),
    dismiss() {
      dismissed.set(overlay.video, identity(overlay.video));
      update();
    },
    async disableSite() {
      if (!runtime?.id) return;
      const { disabledSites = [] } = await chrome.storage.local.get('disabledSites');
      await chrome.storage.local.set({ disabledSites: [...new Set([...disabledSites, site])] });
    },
  });

  function choose() {
    if (!enabled) return null;
    for (const video of videos) if (!video.isConnected) videos.delete(video);
    const candidates = [...videos].filter((video) => !(known && !resolve(video))
      && !(dismissed.has(video) && dismissed.get(video) === identity(video)));
    return ZDM.pickVideo(candidates, { width: innerWidth, height: innerHeight });
  }

  function update() {
    // In-page navigation reuses the same player, so an open menu would show the old video.
    if (address !== location.href) {
      address = location.href;
      overlay.closeMenu();
    }
    const video = choose();
    if (video) overlay.attach(video); else overlay.detach();
  }

  let lastUpdate = 0;
  function tick(now) {
    // After an extension update a new copy of this script takes over.
    if (!runtime?.id) {
      overlay.detach();
      return;
    }
    if (now - lastUpdate > 250) {
      lastUpdate = now;
      update();
    }
    if (overlay.video) overlay.reposition();
    frame = videos.size ? requestAnimationFrame(tick) : 0;
  }

  function note(video) {
    if (!(video instanceof HTMLVideoElement)) return;
    videos.add(video);
    frame ||= requestAnimationFrame(tick);
  }

  // Media events do not bubble, but they can be captured.
  const watched = new WeakSet();
  function watch(root) {
    root.querySelectorAll('video').forEach(note);
    if (watched.has(root)) return;
    watched.add(root);
    root.addEventListener('playing', (event) => note(event.target), true);
  }
  // They do not leave a shadow root either, and nothing announces a new one.
  const scan = () => document.hidden || [document, ...ZDM.shadowRoots(document)].forEach(watch);
  watch(document);
  scan();
  const scanning = setInterval(() => (runtime?.id ? scan() : clearInterval(scanning)), SCAN_MS);
  document.addEventListener('fullscreenchange', () => overlay.raise());
  document.addEventListener('pointermove', () => overlay.video && overlay.wake(), { passive: true, capture: true });

  const applySites = (sites = []) => { enabled = !sites.includes(site); };
  chrome.storage.local.get('disabledSites').then(({ disabledSites }) => applySites(disabledSites));
  chrome.storage.onChanged.addListener((changes) => {
    if (changes.disabledSites) applySites(changes.disabledSites.newValue);
  });
})();
