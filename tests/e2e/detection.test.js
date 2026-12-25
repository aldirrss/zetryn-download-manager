import assert from 'node:assert/strict';
import { after, before, describe, test } from 'node:test';
import { clickButton, clickItem, launch, openPage, overlay, until } from './harness.js';

// Loads a playlist and segments by script, then plays from a blob: address, as streaming players do.
const player = (name) => `<!doctype html><title>Film ${name}</title><body style="margin:0"><video id="v" muted loop style="width:640px;height:360px"></video>
<script>(async () => {
  if ('${name}' !== 'none') {
    await fetch('/${name}/stream?id=1'); await fetch('/${name}/720/index.m3u8');
    await Promise.all([1, 2, 3].map((n) => fetch('/${name}/720/seg' + n + '.ts')));
  }
  v.src = URL.createObjectURL(await (await fetch('/clip.bin')).blob()); await v.play();
})()</script>`;

describe('generic detection', { concurrency: 1 }, () => {
  let browser;
  before(async () => { browser = await launch(); });
  after(() => browser?.close());

  async function open(name) {
    const { default: http } = await import('node:http');
    const server = http.createServer((request, response) => {
      const path = request.url.split('?')[0];
      const type = path.endsWith('/stream') || path.endsWith('.m3u8') ? 'application/vnd.apple.mpegurl'
        : path.endsWith('.ts') ? 'video/mp2t' : path === '/clip.bin' ? 'application/octet-stream' : 'text/html';
      response.writeHead(200, { 'content-type': type });
      response.end(path === '/clip.bin' ? browser.clip : type === 'text/html' ? player(name) : 'x');
    });
    await new Promise((done) => server.listen(0, '127.0.0.1', done));
    after(() => { server.closeAllConnections(); server.close(); });
    const page = await browser.context.newPage();
    await page.goto(`http://127.0.0.1:${server.address().port}/watch`);
    await overlay(page).waitFor({ state: 'attached' });
    return page;
  }
  const probes = (part) => browser.requests().filter((r) => r.type === 'probe' && r.payload.url.includes(part));

  test('a blob player is saved through its master playlist, with the page title', async () => {
    const page = await open('one');
    await clickButton(page);
    await until(() => probes('/one/').length, 'probe');
    const { url, headers } = probes('/one/')[0].payload;
    assert.ok(url.endsWith('/one/stream?id=1'), url);
    assert.equal(headers.Referer, page.url());
    assert.ok(!('Cookie' in headers));
    await clickItem(page, 0);
    const sent = await until(() => browser.requests().find((r) => r.type === 'enqueue'), 'enqueue');
    assert.equal(sent.payload.title, 'Film one');
    assert.equal(sent.payload.page_url, page.url());
  });

  test('tabs do not mix, and the list survives a worker restart', async () => {
    const [first] = [await open('two'), await open('three')];
    const [worker] = browser.context.serviceWorkers();
    const options = await browser.context.newPage();
    await options.goto(new URL('options.html', worker.url()).href);
    const devtools = await browser.context.newCDPSession(options);
    await devtools.send('ServiceWorker.enable');
    await devtools.send('ServiceWorker.stopAllWorkers');
    await until(async () => !(await devtools.send('Target.getTargets')).targetInfos
      .some((target) => target.type === 'service_worker'), 'worker stopped');
    await options.close();
    await first.bringToFront();
    await clickButton(first);
    await until(() => probes('/two/').length, 'probe after restart');
    assert.equal(probes('/three/').length, 0);
  });

  test('after in-page navigation the new stream is saved, not the previous one', async () => {
    const page = await open('before');
    await page.waitForTimeout(3300);
    await page.evaluate(async () => { history.pushState({}, '', '/next'); await fetch('/after/stream'); });
    await page.waitForTimeout(400);
    await clickButton(page);
    await until(() => probes('/after/').length, 'probe of the new stream');
    assert.equal(probes('/before/').length, 0);
  });

  test('a video playing a direct file is saved itself, not a larger neighbour', async () => {
    const page = await openPage(browser, 'http://127.0.0.1:9/two', `<video src="/big/clip.webm" muted preload="auto" style="width:300px;height:200px"></video>
      <video src="/small/clip.webm" muted autoplay loop style="width:640px;height:360px"></video>`);
    await clickButton(page);
    const sent = await until(() => browser.requests().find((r) => !r.payload.page_only && /small|big/.test(r.payload.url ?? '')), 'probe');
    assert.ok(sent.payload.url.endsWith('/small/clip.webm'), sent.payload.url);
  });

  test('a page without any stream says so instead of guessing', async () => {
    const page = await open('none');
    const before = browser.requests().length;
    await clickButton(page);
    await page.waitForTimeout(1200);
    const later = browser.requests().slice(before);
    assert.deepEqual(later.map((r) => r.payload.page_only), [true]);
  });
});
