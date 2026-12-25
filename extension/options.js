const list = document.getElementById('disabled');

async function renderDisabled() {
  const { disabledSites = [] } = await chrome.storage.local.get('disabledSites');
  document.getElementById('none').hidden = disabledSites.length > 0;
  list.replaceChildren(...disabledSites.map((site) => {
    const row = document.createElement('li');
    const button = document.createElement('button');
    button.textContent = 'Aktifkan lagi';
    button.addEventListener('click', () => chrome.storage.local.set({ disabledSites: disabledSites.filter((s) => s !== site) }));
    row.append(site, button);
    return row;
  }));
}

chrome.storage.onChanged.addListener(renderDisabled);
renderDisabled();

const reply = await chrome.runtime.sendMessage({ type: 'ping' });
document.getElementById('status').textContent = reply?.ok
  ? `Aplikasi terhubung. Versi ${reply.payload.app_version}, yt-dlp ${reply.payload.engine_version || 'belum terpasang'}.`
  : 'Aplikasi belum terpasang atau tidak bisa dijalankan. Jalankan install.sh dari folder proyek.';
