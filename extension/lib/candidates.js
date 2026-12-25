// Works out which of the media files a page has loaded are worth offering.
// A request is { url, contentType, size, time, stale? }.

const MAX_REQUESTS = 60;
const FILE_TYPES = /^video\//;
const FILE_NAMES = /\.(mp4|m4v|webm|mkv|mov|flv|ts)$/i;
const NOT_MEDIA = /^(text\/(html|javascript|css)|application\/(javascript|json|typescript)|image\/)/;
const ADS = /(^|\.)(doubleclick\.net|googlesyndication\.com|imasdk\.googleapis\.com|adnxs\.com|2mdn\.net)$/;

function parse(url) {
  try {
    const parsed = new URL(url);
    return /^https?:$/.test(parsed.protocol) ? parsed : null;
  } catch {
    return null;
  }
}

/** Returns "hls", "dash", "file", or null. */
export function classify({ url, contentType }) {
  const parsed = parse(url);
  const type = contentType.toLowerCase();
  if (!parsed || NOT_MEDIA.test(type) || ADS.test(parsed.hostname)) return null;
  const path = parsed.pathname;
  if (type.includes('mpegurl') || /\.m3u8$/i.test(path)) return 'hls';
  if (type.includes('dash+xml') || /\.mpd$/i.test(path)) return 'dash';
  if (/\.(m4s|cmf[va])$/i.test(path)) return null;
  return FILE_TYPES.test(type) || FILE_NAMES.test(path) ? 'file' : null;
}

/** Same folder and same name apart from its numbers, as segments of one stream have. */
function series({ url }) {
  const { origin, pathname } = new URL(url);
  return origin + pathname.replace(/\d+(?=[^/]*$)/g, '#');
}

const isTransport = ({ url, contentType }) => /\.ts$/i.test(new URL(url).pathname) || /mp2t/i.test(contentType);

function dropSegments(files, hasPlaylist) {
  const members = Map.groupBy(files, series);
  return files.filter((file) => {
    const count = members.get(series(file)).length;
    return count < 3 && !(hasPlaylist && isTransport(file));
  });
}

/** Adds a request, keeping the list short without letting segments push out real videos. */
export function addRequest(list, seen) {
  const next = [...list.filter((r) => r.url !== seen.url), seen];
  if (next.length <= MAX_REQUESTS) return next;
  const counts = Map.groupBy(next, series);
  const oldestSegment = next.findIndex((r) => counts.get(series(r)).length > 3);
  next.splice(Math.max(0, oldestSegment), 1);
  return next;
}

/** After an in-page navigation, earlier streams most likely belong to the previous video. */
export function markStale(list, now) {
  return list.map((r) => (now - r.time > 3000 ? { ...r, stale: true } : r));
}

/**
 * Best first: the address the clicked video plays from, then playlists named master, then the other
 * playlists in loading order since players load the master first, then files by size.
 */
export function rankCandidates(requests, playing = '') {
  const known = requests.map((r) => ({ ...r, kind: classify(r) })).filter((r) => r.kind);
  const playlists = known.filter((r) => r.kind !== 'file');
  const files = dropSegments(known.filter((r) => r.kind === 'file'), playlists.length > 0);
  const master = (r) => (/master|manifest|playlist/i.test(new URL(r.url).pathname.split('/').at(-1)) ? 0 : 1);
  playlists.sort((a, b) => master(a) - master(b) || a.time - b.time);
  files.sort((a, b) => b.size - a.size);
  const ranked = [...playlists, ...files].sort((a, b) => Boolean(a.stale) - Boolean(b.stale));
  if (!parse(playing)) return ranked;
  const own = known.find((r) => r.url === playing) ?? { url: playing, contentType: '', size: 0, time: 0, kind: 'file' };
  return [{ ...own, playing: true }, ...ranked.filter((r) => r.url !== playing)];
}

const folder = (url) => url.origin + url.pathname.replace(/[^/]*$/, '');

/** The part of a host name its owner registered, good enough to compare two servers. */
function owner({ hostname }) {
  if (/^[\d.]+$|:/.test(hostname)) return hostname;
  const labels = hostname.split('.');
  const shared = labels.at(-1).length === 2 && /^(ac|co|com|edu|go|gov|my|net|or|org|web)$/.test(labels.at(-2));
  return labels.slice(shared ? -3 : -2).join('.');
}

/** Variants sit under their master's folder, or load right after it from the same owner. */
function related(a, b) {
  const [first, second] = [new URL(a.url), new URL(b.url)];
  if (owner(first) !== owner(second)) return false;
  return folder(first).startsWith(folder(second)) || folder(second).startsWith(folder(first))
    || Math.abs(a.time - b.time) < 3000;
}

/** True when the page has loaded several different videos and nothing shows which one was clicked. */
export function needsChoice(ranked) {
  if (ranked[0]?.playing) return false;
  const current = ranked.filter((r) => !r.stale);
  const playlists = current.filter((r) => r.kind !== 'file');
  if (playlists.length) return playlists.some((r) => !related(playlists[0], r));
  return current.length > 1;
}
