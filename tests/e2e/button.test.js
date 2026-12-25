import assert from 'node:assert/strict';
import { after, before, describe, test } from 'node:test';
import { clickButton, clickItem, launch, openPage, openedMenu, overlay, until } from './harness.js';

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

  test('no button for small, empty, or hover-preview videos', async () => {
    const pages = await Promise.all([
      openPage(browser, 'https://small.example/', clip.replace('640px', '180px')),
      openPage(browser, 'https://empty.example/', '<video style="width:640px;height:360px"></video>'),
      openPage(browser, 'https://m.youtube.com/', `<div id="inline-preview-player">${clip}</div>`),
    ]);
    await pages[0].waitForTimeout(1500);
    for (const page of pages) assert.equal(await overlay(page).count(), 0, page.url());
  });

  test('a video that waits for a click gets a button, and is saved as itself', async () => {
    const page = await openPage(browser, 'https://idle.example/', clip.replace('autoplay', 'preload="none"'));
    await clickButton(page);
    await until(() => probes('idle.example').length, 'probe');
  });

  for (const mode of ['open', 'closed']) {
    test(`a player inside a ${mode} shadow DOM gets a button that also works in fullscreen`, async () => {
      const page = await openPage(browser, `https://${mode}.example/`, `<my-player></my-player>
        <button id="full" style="position:fixed;bottom:0;left:0;width:90px;height:40px">f</button>
        <script>customElements.define('my-player', class extends HTMLElement { connectedCallback() {
          const root = this.attachShadow({ mode: '${mode}' });
          root.innerHTML = '<div>${clip}</div>';
          full.onclick = () => root.querySelector('div').requestFullscreen();
        } });</script>`);
      await overlay(page).waitFor({ state: 'attached', timeout: 5000 });
      await page.mouse.click(20, 690);
      await until(() => page.evaluate(() => Boolean(document.fullscreenElement)), 'fullscreen');
      await page.waitForTimeout(400);
      const before = browser.requests().length;
      // A closed root hides the button from the test too, so press where it must be.
      await page.mouse.click(640 - 12 - 80, 10 + 21);
      await until(() => browser.requests().length > before, 'probe from fullscreen', 3000);
    });
  }

  test('turning the button off in an embed affects the page, not the embedded site', async () => {
    const embed = 'https://www.youtube.com/embed/ccccccccccc';
    const page = await browser.context.newPage();
    await page.route('https://blog.example/**', (route) => route.fulfill({ contentType: 'text/html',
      body: `<style>body{margin:0}</style><iframe src="${embed}" allow="autoplay" style="border:0;width:700px;height:500px"></iframe>` }));
    await page.route('https://www.youtube.com/**', (route) => (route.request().url().endsWith('/clip.webm')
      ? route.fulfill({ body: browser.clip, contentType: 'video/webm' })
      : route.fulfill({ contentType: 'text/html', body: `<style>body{margin:0}</style>${clip}` })));
    await page.goto('https://blog.example/');
    const button = page.frameLocator('iframe').locator('zdm-overlay');
    await button.waitFor({ state: 'attached' });
    await clickButton(page, button);
    const menu = await openedMenu(button);
    await page.mouse.click(menu.x + menu.width - 60, menu.y + menu.height - 22);
    await until(async () => await button.count() === 0, 'button gone from the embed');
    const direct = await openPage(browser, 'https://www.youtube.com/watch?v=ccccccccccc', `<div id="movie_player">${clip}</div>`);
    await overlay(direct).waitFor({ state: 'attached', timeout: 4000 });
  });

  test('the button shrinks to a circle that stays visible, and grows on hover', async () => {
    const page = await openPage(browser, 'https://www.tiktok.com/@b/video/7720097933189827848', FEED);
    await until(async () => (await overlay(page).boundingBox())?.width > 180, 'full button');
    const circle = await until(async () => { const b = await overlay(page).boundingBox(); return b.width < 45 && b; }, 'circle', 5000);
    await page.mouse.move(circle.x + 20, circle.y + 20);
    await until(async () => (await overlay(page).boundingBox()).width > 180, 'full button on hover');
  });

  test('hiding tucks the button into the edge, also after a reload, and one click brings it back', async () => {
    const page = await openPage(browser, 'https://tuck.example/', clip);
    const box = await until(async () => { const b = await overlay(page).boundingBox(); return b?.width > 180 && b; }, 'button');
    await page.mouse.click(box.x + box.width - 19, box.y + 21);
    const tab = async () => { const b = await overlay(page).boundingBox(); return b && b.width < 30 && Math.abs(b.x + b.width - 640) < 2 && b; };
    await until(tab, 'tab at the edge of the video');
    await page.reload();
    await overlay(page).waitFor({ state: 'attached' });
    const edge = await until(tab, 'tab after a reload');
    await page.mouse.click(edge.x + 11, edge.y + 21);
    await until(async () => (await overlay(page).boundingBox()).width > 180, 'full button again');
  });

  test('pages that were open during an extension update get a working button without a reload', async () => {
    const page = await openPage(browser, 'https://www.youtube.com/watch?v=ddddddddddd', `<div id="movie_player">${clip}</div>`);
    await overlay(page).waitFor({ state: 'attached' });
    const manager = await browser.context.newPage();
    await manager.goto('chrome://extensions');
    await manager.evaluate(async () => {
      // Chrome turns off a reloaded unpacked extension without developer mode.
      await chrome.developerPrivate.updateProfileConfiguration({ inDeveloperMode: true });
      const [{ id }] = await chrome.developerPrivate.getExtensionsInfo({});
      await chrome.developerPrivate.reload(id, { failQuietly: true });
    });
    await page.bringToFront();
    await page.waitForTimeout(2500);
    assert.equal(await overlay(page).count(), 1, 'exactly one button');
    await clickButton(page);
    await until(() => probes('ddddddddddd').length, 'probe after the update');
  });
});
