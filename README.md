# Zetryn Download Manager (ZDM)

A free download manager for Linux, made for people who miss Internet Download Manager. It puts a
**Download video** button on videos playing in Google Chrome, and a desktop app takes care of the queue,
pause and resume, and history.

![The app](docs/images/app.png)

![The button and its menu](docs/images/button.png)

*Video in the picture: Big Buck Bunny, © Blender Foundation, CC BY 3.0.*

Works with YouTube (including Shorts), TikTok (including the feed), X, Bstation, the other sites yt-dlp
supports, and most sites whose player uses HLS, DASH, or plain video files, `.ts` included.

## Install

Needs Google Chrome and Ubuntu 24.04 or newer (developed and tested on 26.04), or another Linux with
GTK 4.12 and libadwaita 1.5.

1. Install what it builds on.
   ```
   sudo apt update
   sudo apt install git curl ffmpeg python3-venv python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
   ```
2. Install Node.js 22 or newer, which YouTube downloads need.
   - Ubuntu 26.04: `sudo apt install nodejs`
   - Ubuntu 24.04: its own package is too old, so use [nvm](https://github.com/nvm-sh/nvm), then run
     `nvm install 24`. Remove an older `/usr/bin/node` with `sudo apt remove nodejs`, because ZDM would
     use that one first.
3. Get ZDM and install it for your user, without sudo.
   ```
   git clone https://github.com/aldirrss/zetryn-download-manager.git
   cd zetryn-download-manager
   ./install.sh
   ```
4. Open `chrome://extensions`, turn on **Developer mode**, choose **Load unpacked**, and select the
   `extension` folder inside `zetryn-download-manager`.
5. Reload pages that were already open, play a video, and click **Download video**.

Keep this folder: Chrome loads the extension from it. It is not in the Chrome Web Store, which does not
allow YouTube downloaders.

## Use

- Play a video, click **Download video**, choose a quality. ZDM then asks for the file name and folder;
  **Download Later** adds it to the list without starting it.
- Files go to `~/ZDM/videos/<site>/`, and audio to `~/ZDM/audio/<site>/`. **Options** changes the folder and
  turns off **Ask before each download**.
- The minus on the button tucks it into the edge of the video. Click the small tab to bring it back.
- Click the extension icon to open the app, or start it from the application menu.
- **Add URL** in the app downloads from a pasted link.
- The menu under the button can turn it off for a site; the extension's options page turns it back on.
- For videos that need an account, add the site under **Use my login** in the extension options.
  Only cookies of that site are used, and they are deleted when the download ends.

## Update and uninstall

- yt-dlp: **Options → Update**. Do this first when a site stops working.
- ZDM: run `git pull` and `./install.sh` in this folder, close the ZDM window, reload the extension at `chrome://extensions`.
- Remove: `./uninstall.sh`. Videos are kept.

## Limits

- DRM-protected services (Netflix, Disney+ and similar) are refused, not worked around.
- No live streams, playlists, or whole channels.
- Players that build video in private script without a playlist are not detected.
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

## License

[MIT](LICENSE). ZDM is not affiliated with Internet Download Manager or any site it works with. Downloads are
done by [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [ffmpeg](https://ffmpeg.org).
