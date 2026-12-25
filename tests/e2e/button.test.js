import assert from 'node:assert/strict';
import { after, before, describe, test } from 'node:test';
import { clickButton, clickItem, launch, openPage, overlay, until } from './harness.js';

const clip = '<video src="/clip.webm" muted autoplay loop style="width:640px;height:360px;display:block"></video>';
const card = (id) => `<article style="height:700px"><div id="xgwrapper-0-${id}">${clip}</div></article>`;
const FEED = card('7720097933189827848') + card('7719140827452181812');

describe('button', { concurrency: 1 }, () => {
  let browser;
  before(async () => { browser = await launch(); });
  after(() => browser?.close());
  const probes = (part) => browser.requests().filter((r) => r.type === 'probe' && r.payload.url.includes(part));

  test('TikTok feed saves the visible video, not its neighbour', async () => {
    const page = await openPage(browser, 'https://www.tiktok.com/foryou', FEED);
    await overlay(page).waitFor({ state: 'attached' });
    await page.evaluate(() => scrollTo(0, 700));
    await until(async () => (await overlay(page).boundingBox())?.y < 60, 'button on the second video');
    await page.waitForTimeout(400);
    await clickButton(page);
    await clickItem(page, 1);
    const sent = await until(() => browser.requests().find((r) => r.type === 'enqueue' && r.payload.url.includes('tiktok')), 'enqueue');
    assert.equal(sent.payload.url, 'https://www.tiktok.com/@_/video/7719140827452181812');
    assert.equal(sent.payload.format, '720');
  });

  test('scrolling to another video while formats load closes the menu', async () => {
    const page = await openPage(browser, 'https://www.tiktok.com/@a/video/7720097933189827848', FEED);
    await clickButton(page);
    await page.evaluate(() => scrollTo(0, 700));
    await page.waitForTimeout(1200);
    assert.ok((await overlay(page).boundingBox()).height < 60, 'menu should be closed');
  });

  test('in-page navigation uses the new address', async () => {
    const page = await openPage(browser, 'https://www.youtube.com/watch?v=aaaaaaaaaaa', `<div id="movie_player">${clip}</div>`);
    await overlay(page).waitFor({ state: 'attached' });
    await page.evaluate(() => history.pushState({}, '', '/watch?v=bbbbbbbbbbb'));
    await page.waitForTimeout(500);
    await clickButton(page);
    await until(() => probes('bbbbbbbbbbb').length, 'probe of the new video');
    assert.equal(probes('aaaaaaaaaaa').length, 0);
  });

  test('stays visible in fullscreen and survives strict page policies', async () => {
    const page = await openPage(browser, 'https://www.bilibili.tv/en/video/2045730385',
      `<meta http-equiv="Content-Security-Policy" content="style-src 'unsafe-inline'; require-trusted-types-for 'script'"><div id="p">${clip}</div>
       <button id="full" style="position:fixed;bottom:0;left:0;width:90px;height:40px" onclick="p.requestFullscreen()">f</button>`);
    await overlay(page).waitFor({ state: 'attached' });
    await page.mouse.click(20, 690);
    await until(() => page.evaluate(() => Boolean(document.fullscreenElement)), 'fullscreen');
    await until(async () => {
      const box = await overlay(page).boundingBox();
      return box && await page.evaluate(([x, y]) => document.elementFromPoint(x, y)?.tagName === 'ZDM-OVERLAY', [box.x + 20, box.y + 15]);
    }, 'button above the fullscreen player', 3000);
  });

  test('no button for small, never-played, or hover-preview videos', async () => {
    const pages = await Promise.all([
      openPage(browser, 'https://small.example/', clip.replace('640px', '180px')),
      openPage(browser, 'https://idle.example/', clip.replace('autoplay', '')),
      openPage(browser, 'https://m.youtube.com/', `<div id="inline-preview-player">${clip}</div>`),
    ]);
    await pages[0].waitForTimeout(1500);
    for (const page of pages) assert.equal(await overlay(page).count(), 0, page.url());
  });

  test('dismissing hides the button for that video only', async () => {
    const page = await openPage(browser, 'https://www.tiktok.com/explore', FEED);
    await overlay(page).waitFor({ state: 'attached' });
    const box = await until(() => overlay(page).boundingBox(), 'button');
    await page.mouse.click(box.x + box.width - 14, box.y + 15);
    // The neighbour may take over, but the dismissed video at the top must not.
    await page.waitForTimeout(600);
    await page.evaluate(() => { document.querySelectorAll('video')[1].remove(); });
    await page.waitForTimeout(600);
    assert.equal(await overlay(page).count(), 0);
  });
});
