import assert from 'node:assert/strict';
import { test } from 'node:test';
import { JSDOM } from 'jsdom';
import '../../extension/content/resolvers.js';

const { resolveVideoUrl, hasResolver } = globalThis.ZDM;

function resolve(url, body, selector = 'video') {
  const { document } = new JSDOM(body, { url }).window;
  return resolveVideoUrl(document.querySelector(selector), new URL(url));
}

const card = (n, id, name) => `<article id="one-column-item-${n}"><section id="media-card-${n}" data-e2e="feed-video">
  <div><div id="xgwrapper-0-${id}" class="xgplayer-container"><div><video class="${name}"></video></div></div></div>
  </section></article>`;
const feed = card(0, '7720097933189827848', 'a') + card(1, '7719140827452181812', 'b');

test('TikTok feed: each player resolves to its own video', () => {
  assert.equal(resolve('https://www.tiktok.com/foryou', feed, '.a'), 'https://www.tiktok.com/@_/video/7720097933189827848');
  assert.equal(resolve('https://www.tiktok.com/foryou', feed, '.b'), 'https://www.tiktok.com/@_/video/7719140827452181812');
});

test('TikTok video page: the player wins over the address bar after scrolling on', () => {
  const url = 'https://www.tiktok.com/@hankgreen1/video/7720097933189827848';
  assert.equal(resolve(url, feed, '.b'), 'https://www.tiktok.com/@_/video/7719140827452181812');
});

test('TikTok video page without a recognisable player uses the address bar', () => {
  assert.equal(resolve('https://www.tiktok.com/@a.b/video/7720097933189827848?x=1', '<video></video>'),
    'https://www.tiktok.com/@a.b/video/7720097933189827848');
});

test('TikTok feed without a recognisable player is not guessed', () => {
  assert.equal(resolve('https://www.tiktok.com/foryou', '<video></video>'), null);
});

const player = '<div id="movie_player"><a class="ytp-title-link" href="https://www.youtube.com/watch?v=mini1234567&t=3"></a><video></video></div>';

test('YouTube watch page', () => {
  assert.equal(resolve('https://www.youtube.com/watch?v=jNQXAC9IVRw&list=PL1&t=5s', player),
    'https://www.youtube.com/watch?v=jNQXAC9IVRw');
});

test('YouTube Shorts', () => {
  assert.equal(resolve('https://www.youtube.com/shorts/Kmkbtf2gQxY', '<div id="shorts-player"><video></video></div>'),
    'https://www.youtube.com/shorts/Kmkbtf2gQxY');
});

test('YouTube miniplayer resolves to the video that is playing, not the page', () => {
  assert.equal(resolve('https://www.youtube.com/', player), 'https://www.youtube.com/watch?v=mini1234567');
});

test('YouTube hover preview gets nothing', () => {
  assert.equal(resolve('https://www.youtube.com/', '<div id="inline-preview-player"><video></video></div>'), null);
  assert.equal(resolve('https://www.youtube.com/watch?v=jNQXAC9IVRw', '<div id="inline-preview-player"><video></video></div>'), null);
});

test('YouTube embed', () => {
  assert.equal(resolve('https://www.youtube-nocookie.com/embed/jNQXAC9IVRw?rel=0', player),
    'https://www.youtube.com/watch?v=jNQXAC9IVRw');
});

test('Bstation video and episode pages', () => {
  assert.equal(resolve('https://www.bilibili.tv/en/video/2045730385?bstar_from=x', '<div id="bilibiliPlayer"><video></video></div>'),
    'https://www.bilibili.tv/en/video/2045730385');
  assert.equal(resolve('https://www.bilibili.tv/id/play/34613/341736', '<video></video>'),
    'https://www.bilibili.tv/id/play/34613/341736');
  assert.equal(resolve('https://www.bilibili.tv/id', '<video></video>'), null);
});

test('a Bstation series page means the episode it is playing, never the whole series', () => {
  const episodes = `<video></video><div class="ep-list">
    <a class="ep-item" href="/id/play/2432940/31524599?bstar_from=x">E1</a>
    <a class="ep-item ep-item--active" href="/id/play/2432940/31524678?bstar_from=x">E2</a></div>`;
  assert.equal(resolve('https://www.bilibili.tv/id/play/2432940', episodes),
    'https://www.bilibili.tv/id/play/2432940/31524678');
  assert.equal(resolve('https://www.bilibili.tv/id/play/999', episodes), null);
  assert.equal(resolve('https://www.bilibili.tv/id/play/2432940', '<video></video>'), null);
});

test('other sites have no resolver, including look-alike hosts', () => {
  for (const host of ['example.com', 'nottiktok.com', 'youtube.com.evil.example']) {
    assert.equal(hasResolver(host), false);
  }
  assert.equal(hasResolver('m.youtube.com'), true);
});

test('YouTube playlist and live embeds have no single video address', () => {
  assert.equal(resolve('https://www.youtube.com/embed/videoseries?list=PL1', '<video></video>'), null);
  assert.equal(resolve('https://www.youtube.com/embed/live_stream?channel=x', '<video></video>'), null);
});

test('on Shorts the button sits below the controls of the player', () => {
  const { buttonOffset } = globalThis.ZDM;
  assert.ok(buttonOffset(new URL('https://www.youtube.com/shorts/tCyzdDvpVnA')) > 50);
  assert.equal(buttonOffset(new URL('https://www.youtube.com/watch?v=tCyzdDvpVnA')), 10);
  assert.equal(buttonOffset(new URL('https://a.example/shorts/tCyzdDvpVnA')), 10);
});

test('an X post is found from its feed entry, the post page, or the media viewer', () => {
  const media = '<div data-testid="tweetPhoto"></div>';
  const post = (id, inner) => `<article><a href="/NASA">NASA</a><a href="/NASA/status/${id}"><time>1h</time></a>${inner}</article>`;
  const player = '<div data-testid="tweetPhoto"><video></video></div>';
  assert.equal(resolve('https://x.com/home', post('111', '') + post('222', player)), 'https://x.com/NASA/status/222');
  assert.equal(resolve('https://x.com/home', post('222', media + player)), 'https://x.com/NASA/status/222/video/2');
  assert.equal(resolve('https://x.com/home', post('222', `${media}<div role="link">${player}</div>`)), 'https://x.com/NASA/status/222');
  assert.equal(resolve('https://twitter.com/NASA/status/333?s=20', '<video></video>'), 'https://x.com/NASA/status/333');
  assert.equal(resolve('https://x.com/NASA/status/333/video/2', '<video></video>'), 'https://x.com/NASA/status/333/video/2');
  assert.equal(resolve('https://x.com/i/status/333', '<video></video>'), 'https://x.com/i/status/333');
  assert.equal(resolve('https://x.com/home', '<video></video>'), null);
  assert.equal(hasResolver('netflix.com'), false);
});

test('a video inside an X post never takes the address of the page around it', () => {
  const page = 'https://x.com/NASA/status/999';
  assert.equal(resolve(page, '<article><a href="/NASA/status/111">5h</a><a href="/i/broadcasts/2jP">LIVE</a><video></video></article>'),
    'https://x.com/NASA/status/111');
  assert.equal(resolve(page, '<article><a href="/NASA/status/999/analytics">1M views</a><video></video></article>'), 'https://x.com/NASA/status/999');
  assert.equal(resolve(page, '<article><a href="/NASA">NASA</a><video></video></article>'), null);
});
