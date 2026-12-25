// Decides which video on the page should carry the button.
globalThis.ZDM ??= {};

(() => {
  const MIN_WIDTH = 200;
  const MIN_HEIGHT = 150;

  function visibleArea(rect, view) {
    const width = Math.min(rect.right, view.width) - Math.max(rect.left, 0);
    const height = Math.min(rect.bottom, view.height) - Math.max(rect.top, 0);
    return Math.max(0, width) * Math.max(0, height);
  }

  // Chrome lets extensions look into closed shadow roots as well.
  const shadowOf = (element) => globalThis.chrome?.dom?.openOrClosedShadowRoot(element) ?? null;

  /** Shadow roots of custom elements, nested ones included. Players use those, and scanning all elements is slow. */
  ZDM.shadowRoots = (root) => {
    const found = [];
    for (const element of root.querySelectorAll('*')) {
      const shadow = element.localName.includes('-') && element.localName !== 'zdm-overlay' && shadowOf(element);
      if (shadow) found.push(shadow, ...ZDM.shadowRoots(shadow));
    }
    return found;
  };

  /** The place inside a fullscreen element where an added button is drawn and clickable. */
  ZDM.innermost = (full) => {
    let place = full;
    for (let shadow = shadowOf(place); shadow; shadow = shadowOf(place)) {
      // Outside a shadow root only its host counts as fullscreen, and children of a host are not drawn.
      if (!shadow.fullscreenElement) return shadow;
      place = shadow.fullscreenElement;
    }
    return place instanceof HTMLVideoElement ? document.documentElement : place;
  };

  ZDM.isEligible = (video, view) => {
    if (!video.isConnected) return false;
    const rect = video.getBoundingClientRect();
    return rect.width >= MIN_WIDTH && rect.height >= MIN_HEIGHT && visibleArea(rect, view) > 0
      && video.checkVisibility({ visibilityProperty: true });
  };

  // Some pages keep empty players around for later use.
  const hasVideo = (video) => Boolean(video.readyState || video.currentSrc || video.poster || video.querySelector('source'));

  /** Prefers a playing video, then the one that fills most of the screen. */
  ZDM.pickVideo = (videos, view) => {
    let best = null;
    let bestScore = 0;
    for (const video of videos) {
      if (!hasVideo(video) || !ZDM.isEligible(video, view)) continue;
      const score = visibleArea(video.getBoundingClientRect(), view) + (video.paused ? 0 : 1e9);
      if (score > bestScore) [best, bestScore] = [video, score];
    }
    return best;
  };
})();
