# Zetryn Download Manager (ZDM)

A "Download video" button on videos playing in Google Chrome, backed by a desktop app for Ubuntu with a
queue, pause and resume, and history. Built for keeping reference videos to watch offline.

Works with YouTube (including Shorts), TikTok (including the feed), Bstation, the other sites yt-dlp
supports, and most sites whose player uses HLS, DASH, or plain video files, `.ts` included.

## Install

Needs Ubuntu with GTK 4 and libadwaita, `ffmpeg`, `python3-venv`, and Node.js (for YouTube). No sudo.

1. Run `./install.sh`.
2. Open `chrome://extensions`, turn on **Developer mode**, choose **Load unpacked**, and select `extension/`.
3. Reload any pages that were already open.

Keep this folder: Chrome loads the extension from it.

## Use

- Play a video, click **Download video**, choose a quality. Files go to `/mnt/data/ZDM/Video/<site>/`.
- Click the extension icon to open the app, or start it from the application menu.
- `+` in the app downloads from a pasted link.
- The menu under the button can turn it off for a site; the extension's options page turns it back on.
- For videos that need an account, add the site under **Pakai login saya** in the extension options.
  Only cookies of that site are used, and they are deleted when the download ends.

## Update and uninstall

- yt-dlp: **Pengaturan → Perbarui**. Do this first when a site stops working.
- ZDM: update this folder, run `./install.sh` again (quit the app first), reload the extension at `chrome://extensions`.
- Remove: `./uninstall.sh`. Videos are kept.

## Limits

- DRM-protected services (Netflix, Disney+ and similar) are refused, not worked around.
- No live streams, playlists, or whole channels.
- Players that build video in private script without a playlist are not detected.
- Players inside a shadow DOM get no button.
- When a site makes only the bare video element fullscreen, use the button outside fullscreen.
- Many sites restrict downloading in their terms. Save only what you may.

## Development

```
/usr/bin/python3 -m venv --system-site-packages .venv
.venv/bin/pip install pytest pytest-xdist 'yt-dlp[default,curl-cffi]'
npm install && npx playwright install chromium
./run-tests.sh
```

Design and plan are in `docs/`. Logs are in `~/.local/share/zdm/`.
