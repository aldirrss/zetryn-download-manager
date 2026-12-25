// Starts Chromium with the extension and a fake app. Branded Chrome refuses --load-extension.
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { chromium } from 'playwright';

const here = import.meta.dirname;
const extension = path.join(here, '../../extension');

function findChromium() {
  if (process.env.ZDM_CHROMIUM) return process.env.ZDM_CHROMIUM;
  const found = fs.globSync(`${os.homedir()}/.cache/ms-playwright/chromium-*/*/chrome`).sort();
  if (!found.length) throw new Error('Chromium is missing. Run: npx playwright install chromium');
  return found.at(-1);
}

export async function launch() {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'zdm-e2e-'));
  const hosts = path.join(folder, 'profile/NativeMessagingHosts');
  fs.mkdirSync(hosts, { recursive: true });
  const host = path.join(folder, 'fake_host.py');
  fs.copyFileSync(path.join(here, 'fake_host.py'), host);
  fs.chmodSync(host, 0o755);
  const { id } = JSON.parse(fs.readFileSync(path.join(here, '../../packaging/extension_key.json')));
  fs.writeFileSync(path.join(hosts, 'id.zetryn.download_manager.json'), JSON.stringify({
    name: 'id.zetryn.download_manager', description: 'test', path: host, type: 'stdio',
    allowed_origins: [`chrome-extension://${id}/`],
  }));
  const clip = path.join(folder, 'clip.webm');
  execFileSync('ffmpeg', ['-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=320x240:r=10:d=20', '-c:v', 'libvpx', clip]);
  const context = await chromium.launchPersistentContext(path.join(folder, 'profile'), {
    executablePath: findChromium(), headless: false, viewport: { width: 1000, height: 700 },
    args: ['--headless=new', '--disable-gpu', `--disable-extensions-except=${extension}`, `--load-extension=${extension}`,
      '--autoplay-policy=no-user-gesture-required'],
  });
  const log = path.join(folder, 'requests.jsonl');
  return {
    context,
    clip: fs.readFileSync(clip),
    requests: () => (fs.existsSync(log) ? fs.readFileSync(log, 'utf8').trim().split('\n').map(JSON.parse) : []),
    async close() {
      await context.close();
      fs.rmSync(folder, { recursive: true, force: true });
    },
  };
}

/** Serves one HTML page for a real site address, with a playable clip for its videos. */
export async function openPage(browser, url, body) {
  const page = await browser.context.newPage();
  const origin = new URL(url).origin;
  await page.route(`${origin}/**`, (route) => (route.request().url().endsWith('/clip.webm')
    ? route.fulfill({ body: browser.clip, contentType: 'video/webm' })
    : route.fulfill({ body: `<!doctype html><title>t</title><style>body{margin:0}</style>${body}`, contentType: 'text/html' })));
  await page.goto(url);
  return page;
}

export const overlay = (page) => page.locator('zdm-overlay');

export async function until(check, message, ms = 8000) {
  const end = Date.now() + ms;
  for (;;) {
    const value = await check();
    if (value) return value;
    if (Date.now() > end) throw new Error(`Timed out: ${message}`);
    await new Promise((done) => setTimeout(done, 100));
  }
}

/** The shadow root is closed to pages, so tests click by position. */
export async function clickButton(page) {
  await overlay(page).waitFor({ state: 'attached' });
  const box = await until(() => overlay(page).boundingBox(), 'button position');
  await page.mouse.click(box.x + box.width - 80, box.y + 15);
}

export async function clickItem(page, index) {
  // Title is 30 px tall, each item 34 px, below a 34 px button and a 6 px gap.
  const box = await until(async () => {
    const found = await overlay(page).boundingBox();
    return found && found.height > 150 && found;
  }, 'open menu');
  await page.mouse.click(box.x + box.width - 200, box.y + 34 + 6 + 6 + 30 + 34 * index + 17);
}
