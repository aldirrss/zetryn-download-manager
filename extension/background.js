// Relays requests from pages to the desktop app, and remembers the media each page has loaded.
import { addRequest, classify, markStale, needsChoice, rankCandidates } from './lib/candidates.js';
import { loginSiteFor, toNetscape } from './lib/cookies.js';
import { fullTitle } from './lib/titles.js';

const HOST = 'id.zetryn.download_manager';
const IDLE_MS = 30_000;
const REQUEST_TIMEOUT_MS = 130_000;

let port = null;
let idleTimer = null;
let nextId = 0;
const pending = new Map();

const failure = (code, message = '') => ({ ok: false, error_code: code, message });

function settle(id, reply) {
  const entry = pending.get(id);
  if (!entry) return;
  clearTimeout(entry.timer);
  pending.delete(id);
  entry.resolve(reply);
  if (!pending.size) idleTimer = setTimeout(() => { port?.disconnect(); port = null; }, IDLE_MS);
}

function connect() {
  if (port) return port;
  const opened = chrome.runtime.connectNative(HOST);
  opened.onMessage.addListener((reply) => settle(reply.id, reply));
  opened.onDisconnect.addListener(() => {
    const reason = chrome.runtime.lastError?.message ?? 'Disconnected';
    if (port === opened) port = null;
    for (const [id, entry] of [...pending]) {
      if (entry.port === opened) settle(id, failure('app_missing', reason));
    }
  });
  port = opened;
  return opened;
}

function request(type, payload = {}) {
  return new Promise((resolve) => {
    clearTimeout(idleTimer);
    const id = `r${++nextId}-${Date.now()}`;
    const timer = setTimeout(() => settle(id, failure('network', 'No answer')), REQUEST_TIMEOUT_MS);
    const target = connect();
    pending.set(id, { resolve, timer, port: target });
    target.postMessage({ v: 1, id, type, payload });
  });
}

// Chrome may stop this worker at any time, so what pages have loaded lives in session storage.
// Changes run one after another, or two quick requests would overwrite each other.
let changes = Promise.resolve();
const frameKey = (tabId, frameId) => `media:${tabId}:${frameId}`;

function change(work) {
  changes = changes.then(work).catch((error) => console.warn('Media list:', error));
  return changes;
}

async function mediaKeys(tabId) {
  const all = await chrome.storage.session.get(null);
  return Object.keys(all).filter((key) => key.startsWith(`media:${tabId}:`));
}

chrome.webRequest.onBeforeRequest.addListener(({ tabId, frameId, type }) => {
  if (tabId < 0) return;
  change(async () => chrome.storage.session.remove(type === 'main_frame' ? await mediaKeys(tabId) : frameKey(tabId, frameId)));
}, { urls: ['<all_urls>'], types: ['main_frame', 'sub_frame'] });

chrome.webRequest.onResponseStarted.addListener((details) => {
  if (details.tabId < 0 || details.statusCode >= 400) return;
  const header = (name) => details.responseHeaders?.find((h) => h.name.toLowerCase() === name)?.value ?? '';
  const seen = {
    url: details.url, contentType: header('content-type'), time: details.timeStamp,
    size: Number(header('content-range').split('/')[1] || header('content-length')) || 0,
  };
  if (!classify(seen)) return;
  const key = frameKey(details.tabId, details.frameId);
  change(async () => {
    const { [key]: list = [] } = await chrome.storage.session.get(key);
    await chrome.storage.session.set({ [key]: addRequest(list, seen) });
  });
}, { urls: ['http://*/*', 'https://*/*'], types: ['xmlhttprequest', 'media', 'object', 'other'] }, ['responseHeaders']);

chrome.tabs.onUpdated.addListener((tabId, info) => {
  // Chrome reports an in-page navigation as "loading" too. Real ones have already cleared the list.
  if (!info.url) return;
  const now = Date.now();
  change(async () => {
    for (const key of await mediaKeys(tabId)) {
      const { [key]: list = [] } = await chrome.storage.session.get(key);
      await chrome.storage.session.set({ [key]: markStale(list, now) });
    }
  });
});

chrome.tabs.onRemoved.addListener((tabId) => {
  change(async () => chrome.storage.session.remove(await mediaKeys(tabId)));
});

async function candidatesFor({ tab, frameId }, playing) {
  await changes;
  const own = frameKey(tab.id, frameId);
  const { [own]: list = [] } = await chrome.storage.session.get(own);
  const ranked = rankCandidates(list, playing);
  if (ranked.length) return ranked;
  const all = await chrome.storage.session.get(await mediaKeys(tab.id));
  return rankCandidates(Object.values(all).flat());
}

/** Rebuilds the headers a media server may check. Cookies are never included. */
function sourceFor(candidate, sender) {
  const frame = new URL(sender.url.startsWith('http') ? sender.url : sender.tab.url);
  const sameOrigin = new URL(candidate.url).origin === frame.origin;
  const headers = { 'User-Agent': navigator.userAgent, Referer: sameOrigin ? frame.href : `${frame.origin}/` };
  if (!sameOrigin) headers.Origin = frame.origin;
  return { url: candidate.url, page_url: sender.tab.url, headers };
}

// The size of a playlist says nothing about its video.
const describe = ({ url, kind, size }) => ({ url, kind, size: kind === 'file' ? size : 0, name: new URL(url).pathname.split('/').at(-1) });

/** Returns { cookies } when the owner enabled login for this site, otherwise nothing. */
async function loginFor(pageUrl) {
  const { loginSites = [] } = await chrome.storage.local.get('loginSites');
  const site = loginSiteFor(pageUrl, loginSites);
  if (!site || !await chrome.permissions.contains({ permissions: ['cookies'] })) return {};
  const cookies = await chrome.cookies.getAll({ domain: site });
  return cookies.length ? { cookies: toNetscape(cookies) } : {};
}

async function probeCandidates(list, others, sender) {
  let last = failure('unsupported');
  for (const candidate of list) {
    const source = sourceFor(candidate, sender);
    const reply = await request('probe', { ...source, ...await loginFor(source.page_url) });
    if (reply.ok) {
      const title = sender.tab.title || reply.payload.title;
      return { ...reply, payload: { ...reply.payload, title }, source, others: others.filter((c) => c.url !== candidate.url).map(describe) };
    }
    last = reply;
    if (['app_missing', 'drm'].includes(reply.error_code)) break;
  }
  return last;
}

/** Tries the page addresses first, because the engine knows many sites; then what the page has loaded. */
async function probe({ pages, detect, choice, playing }, sender) {
  if (choice) {
    const list = await candidatesFor(sender, playing);
    return probeCandidates(list.filter((c) => c.url === choice), list, sender);
  }
  let last = failure('unsupported');
  for (const url of pages) {
    const source = { url, page_url: url, headers: {} };
    const reply = await request('probe', { ...source, page_only: true, ...await loginFor(url) });
    if (reply.ok) {
      const title = fullTitle(url, reply.payload.title, sender.tab.title);
      return { ...reply, payload: { ...reply.payload, title }, source };
    }
    last = reply;
    if (reply.error_code !== 'unsupported') break;
  }
  if (!detect || last.error_code === 'app_missing') return last;
  const list = await candidatesFor(sender, playing);
  if (needsChoice(list)) return { ok: true, choose: list.map(describe) };
  return list.length ? probeCandidates(list.slice(0, 3), list, sender) : last;
}

async function enqueue({ source, video, format, replace }) {
  const { site, media_id } = video;
  // The app refuses longer values, and neither matters enough to lose the download over.
  const title = video.title.slice(0, 1900);
  const thumbnail_url = video.thumbnail_url.length > 8000 ? '' : video.thumbnail_url;
  return request('enqueue', { ...source, site, media_id, title, thumbnail_url, format, replace, ...await loginFor(source.page_url) });
}

const HANDLERS = {
  probe,
  enqueue,
  open: ({ job_id, target }) => request('open', { job_id, target }),
  show: () => request('show'),
  ping: () => request('ping'),
  login: async (_message, { url }) => {
    const site = encodeURIComponent(new URL(url).hostname);
    await chrome.tabs.create({ url: chrome.runtime.getURL(`options.html?login=${site}`) });
    return { ok: true };
  },
};

chrome.runtime.onMessage.addListener((message, sender, respond) => {
  const handler = HANDLERS[message?.type];
  if (!handler) return false;
  handler(message, sender).then(respond, (error) => respond(failure('unknown', String(error))));
  return true;
});

// Chrome adds content scripts to new pages only, so pages that are already open would have no button.
chrome.runtime.onInstalled.addListener(async () => {
  const [{ js: files }] = chrome.runtime.getManifest().content_scripts;
  for (const { id } of await chrome.tabs.query({ url: ['http://*/*', 'https://*/*'], discarded: false })) {
    // Some pages, such as the Chrome Web Store, refuse all extensions.
    chrome.scripting.executeScript({ target: { tabId: id, allFrames: true }, files }).catch(() => {});
  }
});

chrome.action.onClicked.addListener(async () => {
  const reply = await request('show');
  if (!reply.ok) chrome.runtime.openOptionsPage();
});
