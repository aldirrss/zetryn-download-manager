import { normaliseSite } from './lib/cookies.js';

const byId = (id) => document.getElementById(id);

function rows(list, sites, label, remove) {
  list.replaceChildren(...sites.map((site) => {
    const row = document.createElement('li');
    const button = document.createElement('button');
    button.textContent = label;
    button.addEventListener('click', () => remove(site));
    row.append(site, button);
    return row;
  }));
}

async function render() {
  const { disabledSites = [], loginSites = [] } = await chrome.storage.local.get(['disabledSites', 'loginSites']);
  byId('none').hidden = disabledSites.length > 0;
  rows(byId('disabled'), disabledSites, 'Aktifkan lagi',
    (site) => chrome.storage.local.set({ disabledSites: disabledSites.filter((s) => s !== site) }));
  rows(byId('login'), loginSites, 'Matikan', async (site) => {
    const left = loginSites.filter((s) => s !== site);
    await chrome.storage.local.set({ loginSites: left });
    if (!left.length) await chrome.permissions.remove({ permissions: ['cookies'] });
  });
}

byId('login-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const site = normaliseSite(byId('login-site').value);
  byId('login-error').hidden = Boolean(site);
  // Chrome only shows its permission prompt in direct response to a click.
  if (!site || !await chrome.permissions.request({ permissions: ['cookies'] })) return;
  const { loginSites = [] } = await chrome.storage.local.get('loginSites');
  await chrome.storage.local.set({ loginSites: [...new Set([...loginSites, site])] });
  byId('login-site').value = '';
});

const asked = new URLSearchParams(location.search).get('login');
if (asked) byId('login-site').value = normaliseSite(asked) ?? '';

chrome.storage.onChanged.addListener(render);
render();

const reply = await chrome.runtime.sendMessage({ type: 'ping' });
byId('status').textContent = reply?.ok
  ? `Aplikasi terhubung. Versi ${reply.payload.app_version}, yt-dlp ${reply.payload.engine_version || 'belum terpasang'}.`
  : 'Aplikasi belum terpasang atau tidak bisa dijalankan. Jalankan install.sh dari folder proyek.';
