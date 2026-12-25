// Finds the page address of the video inside a given player.
// Content scripts cannot be modules, so they share one namespace in their isolated world.
globalThis.ZDM ??= {};

(() => {
  const isHost = (host, domain) => host === domain || host.endsWith(`.${domain}`);

  function tiktok(video, location) {
    // The feed never puts the video in a link, but the player wrapper carries its ID.
    const id = video.closest('[id^="xgwrapper-"]')?.id.match(/^xgwrapper-\d+-(\d{15,})$/)?.[1];
    if (id) return `https://www.tiktok.com/@_/video/${id}`;
    const page = location.pathname.match(/^\/@[\w.-]+\/video\/\d+/)?.[0];
    return page ? `https://www.tiktok.com${page}` : null;
  }

  function youtube(video, location) {
    const watch = (id) => (/^(?!videoseries$|live_stream$)[\w-]{11}$/.test(id ?? '') ? `https://www.youtube.com/watch?v=${id}` : null);
    if (video.closest('#inline-preview-player, ytd-video-preview')) return null;
    const [, kind, id] = location.pathname.match(/^\/(shorts|embed|live)\/([\w-]{11})/) ?? [];
    if (kind === 'shorts') return video.closest('#shorts-player') ? `https://www.youtube.com/shorts/${id}` : null;
    if (kind) return watch(id);
    if (location.pathname === '/watch') return watch(location.searchParams.get('v'));
    // The miniplayer keeps playing while the address bar shows another page.
    const link = video.closest('#movie_player')?.querySelector('a.ytp-title-link[href]')?.href;
    return link ? watch(new URL(link).searchParams.get('v')) : null;
  }

  function bstation(video, location) {
    const page = (path) => path.match(/^(\/[a-z]{2})?\/(video\/\d+|play\/\d+\/\d+)/)?.[0];
    // A series page plays an episode that only its episode list names.
    const series = location.pathname.match(/\/play\/\d+(?=\/?$)/)?.[0];
    const active = series && video.ownerDocument.querySelector(`a.ep-item--active[href*="${series}/"]`);
    const path = page(active ? active.getAttribute('href') : location.pathname);
    return path ? `https://www.bilibili.tv${path}` : null;
  }

  function x(video, location) {
    const POST = /^\/(\w+|i\/web)\/status\/\d+(\/video\/\d+)?/;
    const post = video.closest('article');
    // The time of a post links to it. Some versions of the site do not mark it, but its link comes first.
    const link = post?.querySelector('a[href*="/status/"]:has(time)') ?? post?.querySelector('a[href*="/status/"]');
    // Without a link of its own the video may belong to any post on the page.
    const page = (post ? link?.getAttribute('href') : location.pathname)?.match(POST)?.[0];
    if (!page) return null;
    const media = [...post?.querySelectorAll('[data-testid="tweetPhoto"]') ?? []].filter((m) => !m.closest('div[role="link"]'));
    const index = media.findIndex((m) => m.contains(video));
    return `https://x.com${page}${media.length > 1 && index >= 0 && !page.includes('/video/') ? `/video/${index + 1}` : ''}`;
  }

  const RESOLVERS = [
    ['tiktok.com', tiktok], ['youtube.com', youtube], ['youtube-nocookie.com', youtube],
    ['bilibili.tv', bstation], ['x.com', x], ['twitter.com', x],
  ];
  const find = (host) => RESOLVERS.find(([domain]) => isHost(host, domain))?.[1];

  /** Distance from the top of the video. Shorts keeps its own controls in the corner where the button would go. */
  ZDM.buttonOffset = ({ hostname, pathname }) => (
    isHost(hostname, 'youtube.com') && pathname.startsWith('/shorts/') ? 72 : 10);

  ZDM.hasResolver = (host) => Boolean(find(host));

  /** Returns null when unsure: a wrong video is worse than none. */
  ZDM.resolveVideoUrl = (video, location) => find(location.hostname)?.(video, new URL(location.href)) ?? null;
})();
