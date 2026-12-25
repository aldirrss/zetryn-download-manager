// Relays requests from pages to the desktop app through native messaging.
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

/** Tries each page address in turn; only sites the engine knows accept one. */
async function probe({ pages }) {
  let last = failure('unsupported');
  for (const url of pages) {
    const source = { url, page_url: url, headers: {} };
    const reply = await request('probe', { ...source, page_only: true });
    if (reply.ok) return { ...reply, source };
    last = reply;
    if (reply.error_code !== 'unsupported') break;
  }
  return last;
}

function enqueue({ source, video, format, replace }) {
  const { site, media_id, title, thumbnail_url } = video;
  return request('enqueue', { ...source, site, media_id, title, thumbnail_url, format, replace });
}

const HANDLERS = {
  probe,
  enqueue,
  open: ({ job_id, target }) => request('open', { job_id, target }),
  show: () => request('show'),
  ping: () => request('ping'),
};

chrome.runtime.onMessage.addListener((message, _sender, respond) => {
  const handler = HANDLERS[message?.type];
  if (!handler) return false;
  handler(message).then(respond, (error) => respond(failure('unknown', String(error))));
  return true;
});

chrome.action.onClicked.addListener(async () => {
  const reply = await request('show');
  if (!reply.ok) chrome.runtime.openOptionsPage();
});
