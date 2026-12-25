// Names a video better than the engine alone can.

/** Bstation episodes are only called "E1 - Name", but the tab title starts with the series. */
export function fullTitle(url, title, tabTitle) {
  const { hostname, pathname } = new URL(url);
  const episode = title.match(/^E\d+(?= - )/)?.[0];
  if (!episode || !/(^|\.)bilibili\.tv$/.test(hostname) || !pathname.includes('/play/')) return title;
  // The tab may still show the previous episode, so its number has to match.
  const end = tabTitle?.indexOf(` ${episode} - `) ?? -1;
  return end > 0 ? `${tabTitle.slice(0, end)} ${title}` : title;
}
