// Login cookies, sent only for sites the owner has enabled.

const matches = (host, site) => host === site || host.endsWith(`.${site}`);

export function loginSiteFor(url, sites) {
  const host = URL.canParse(url) ? new URL(url).hostname : '';
  return sites.find((site) => matches(host, site)) ?? null;
}

/** Reduces what was typed to a host such as "tiktok.com". */
export function normaliseSite(text) {
  const typed = text.trim();
  const address = /^https?:\/\//i.test(typed) ? typed : `https://${typed}`;
  if (!URL.canParse(address)) return null;
  const { hostname, port, username } = new URL(address);
  const site = hostname.replace(/^www\./, '');
  return !port && !username && /^([a-z0-9-]+\.)+[a-z][a-z0-9-]+$/.test(site) ? site : null;
}

export function toNetscape(cookies) {
  const lines = cookies.map((c) => [
    (c.httpOnly ? '#HttpOnly_' : '') + c.domain, c.hostOnly ? 'FALSE' : 'TRUE', c.path,
    c.secure ? 'TRUE' : 'FALSE', Math.floor(c.expirationDate ?? 0), c.name, c.value,
  ]).filter((fields) => !fields.some((field) => /[\t\r\n]/.test(field))).map((fields) => fields.join('\t'));
  return ['# Netscape HTTP Cookie File', ...lines, ''].join('\n');
}
