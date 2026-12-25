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

  ZDM.isEligible = (video, view) => {
    if (!video.isConnected) return false;
    const rect = video.getBoundingClientRect();
    return rect.width >= MIN_WIDTH && rect.height >= MIN_HEIGHT && visibleArea(rect, view) > 0
      && video.checkVisibility({ opacityProperty: true, visibilityProperty: true });
  };

  /** Prefers a playing video, then the one that fills most of the screen. */
  ZDM.pickVideo = (videos, played, view) => {
    let best = null;
    let bestScore = 0;
    for (const video of videos) {
      if (!played.has(video) || !ZDM.isEligible(video, view)) continue;
      const score = visibleArea(video.getBoundingClientRect(), view) + (video.paused ? 0 : 1e9);
      if (score > bestScore) [best, bestScore] = [video, score];
    }
    return best;
  };
})();
