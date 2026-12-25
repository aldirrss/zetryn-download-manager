import assert from 'node:assert/strict';
import { test } from 'node:test';
import '../../extension/content/detector.js';

const { isEligible, pickVideo } = globalThis.ZDM;
const view = { width: 1000, height: 800 };
const video = (rect, extra = {}) => ({
  isConnected: true, paused: false, readyState: 4, querySelector: () => null, checkVisibility: () => true,
  getBoundingClientRect: () => ({ left: 0, top: 0, ...rect, right: (rect.left ?? 0) + rect.width, bottom: (rect.top ?? 0) + rect.height }),
  ...extra,
});

test('small, hidden, detached, and off-screen videos are not eligible', () => {
  assert.equal(isEligible(video({ width: 640, height: 360 }), view), true);
  assert.equal(isEligible(video({ width: 200, height: 150 }), view), true);
  assert.equal(isEligible(video({ width: 199, height: 150 }), view), false);
  assert.equal(isEligible(video({ width: 640, height: 149 }), view), false);
  assert.equal(isEligible(video({ width: 640, height: 360 }, { checkVisibility: () => false }), view), false);
  assert.equal(isEligible(video({ width: 640, height: 360 }, { isConnected: false }), view), false);
  assert.equal(isEligible(video({ width: 640, height: 360, top: 900 }), view), false);
});

test('a video that waits for a click counts, an empty player does not', () => {
  const idle = { paused: true, readyState: 0 };
  assert.equal(pickVideo([video({ width: 640, height: 360 }, idle)], view), null);
  for (const extra of [{ readyState: 1 }, { currentSrc: 'https://a.example/v.mp4' }, { poster: 'https://a.example/p.jpg' }, { querySelector: () => ({}) }]) {
    assert.ok(pickVideo([video({ width: 640, height: 360 }, { ...idle, ...extra })], view));
  }
});

test('the playing video is picked over a paused neighbour, then the most visible one', () => {
  const paused = video({ width: 900, height: 700 }, { paused: true });
  const partly = video({ width: 640, height: 600, top: 700 });
  const full = video({ width: 640, height: 360 });
  assert.equal(pickVideo([paused, partly, full], view), full);
});

test('a transparent video element still counts, because TikTok shows its frames through another layer', () => {
  const transparent = video({ width: 432, height: 768 }, { checkVisibility: (options = {}) => !options.opacityProperty });
  assert.equal(isEligible(transparent, view), true);
});
