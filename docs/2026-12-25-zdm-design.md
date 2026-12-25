# Zetryn Download Manager (ZDM): Design

Status: approved by the owner on 2026-12-25 (`.ts` support added at the owner's request)
Items marked **(call)** were decided by Claude, not stated by the owner.

## Intent

Zetryn Download Manager (ZDM) puts a floating "Download video" button on videos playing in Chrome and
saves them through a desktop app on Ubuntu, in the style of Internet Download
Manager. The owner studies video concepts and wants to replay the material
offline instead of streaming it again. The files are private reference material,
not for re-upload or redistribution.

The owner intends ZDM to handle more than video later. Version 1 is video only.

## Goals

- One click on a playing video, one quality choice, and a playable local file.
- Works on TikTok, on Bstation (bilibili.tv), on YouTube, and on sites where inspecting the
  player shows only a `blob:` address.
- A desktop window with queue, progress, pause/resume, and history.

## Non-goals

- Firefox or any browser other than Google Chrome. Owner's decision.
- DRM-protected services (Netflix, Disney+, iflix and similar). Owner accepts this.
- Uploading, whole-channel or playlist downloads, live-stream recording. **(call)**
- Other file types (zip, iso, documents) in version 1. They are planned for later.
- Subscriber-only content. The owner needs only what is viewable without paying.
- Chrome Web Store publication; the extension is loaded unpacked. **(call)**

## Anti-goals

- A button that covers player controls or appears on every tiny preview or ad.
- A download that reports success but has no sound or does not play.
- Reading login cookies without the owner enabling it for that site.

## Environment (checked 2026-12-25)

Ubuntu 26.04.1, GNOME on Wayland, Chrome 159, system Python 3.14 with GTK 4.22
and libadwaita 1.9, ffmpeg 8.1 at `~/.local/bin/ffmpeg`, Node 24 under nvm.
yt-dlp is not installed. The default `python3` is miniconda, so ZDM must use
`/usr/bin/python3` explicitly. Chrome does not load the shell profile, so tools
are resolved by absolute path. Free space: 26 GB on home, 88 GB on `/mnt/data`.

## Approaches considered

| Approach | Trade-off |
|---|---|
| A. Extension + small helper | Least to build, wide site support; no queue window |
| B. Extension only | Easiest install; weak on long videos, per-site rules to maintain |
| **C. Extension + desktop app** | Closest to IDM; most work |

The owner picked **C**. Claude had recommended A first; C contains A's download
path, so that path is built and proven before the full window.

## Architecture

```
Chrome extension --native messaging--> bridge --D-Bus--> ZDM app
 (button, stream                      (short relay)     (queue, window)
  detection)                                              |
                                                          v
                                                   yt-dlp + ffmpeg
```

- **Extension** (Manifest V3): finds videos, draws the button and quality menu,
  observes media requests, sends requests to the bridge.
- **Bridge**: started by Chrome, accepts only ZDM's extension ID, relays
  messages. Holds no state and opens no network port.
- **App** (Python, GTK 4, libadwaita): single instance, activated over D-Bus so
  downloads survive Chrome closing. Owns the queue, history, and settings.
- **Engine**: yt-dlp in a private virtual environment, run as one child process
  per job so that a crash or pause affects only that job.

The extension ID is fixed with a manifest key so it survives reinstalling.

## Behaviour

### Button
- Appears at the top-right of a video once it is playing and at least
  200x150 px; fades when the pointer is idle; can be dismissed for that video.
- Follows the video through scrolling, resizing, fullscreen, and in-page
  navigation. Works in iframes. Can be disabled per site.

### Identifying the video
1. **Known site** (any site yt-dlp has a dedicated extractor for): send the
   individual video's page URL to yt-dlp. In a feed the
   address bar may not identify the visible video, so TikTok, Bstation,
   and YouTube (including Shorts) each get a small resolver that finds the link belonging to that player.
2. **Other sites:** use media requests seen in that tab (`.m3u8`, `.mpd`, or
   direct video files), with the page's Referer and user agent. Master playlists
   rank above variants; segments and ads are filtered where recognisable.
   Several candidates are listed for the owner to choose from.
   - **`.ts` files:** numbered segments belonging to a playlist are never offered one by
     one; the playlist is downloaded and joined. A standalone `.ts` video is offered as
     a direct file and repackaged to MP4 (or MKV) without re-encoding.
3. **Neither works:** say so clearly. Players that assemble segments in private
   script without a manifest are a known gap in version 1.

### Quality menu
Shows a spinner while formats are read, then the available heights with estimated
size when known, plus "Best" and "Audio only". Output is MP4 when the codecs
allow it without re-encoding, otherwise MKV. **(call)**

### Queue
- Two simultaneous downloads by default, adjustable from 1 to 5. **(call)**
- States: queued, downloading, processing, paused, done, failed.
- Pause stops the job and keeps partial data; resume continues where the site
  permits, otherwise restarts and says so.
- Queue and history live in SQLite. After a restart, interrupted jobs return as
  paused, not started automatically. **(call)**
- Expired stream links fail with a prompt to reopen the page and click again.
- Requesting an existing video offers "open" or "download again".
- Closing the window keeps active downloads running; the app exits when idle.

### Window
Tabs for Downloading, Done, and Failed; paste-a-link; pause all; settings. Rows
show thumbnail, title, site, progress, speed, and pause. Finished rows offer play,
open folder, and delete with confirmation. A desktop notification marks completion.
Everything is English, interface text included. **(changed 2026-12-26 by the owner)**

### Files
`/mnt/data/ZDM/Video/<site>/<title> [<id>].<ext>`, with available subtitles and an
info JSON (title, creator, date, source URL) beside it. The owner chose
`/mnt/data/ZDM/`; the `Video` level is there so later file types get sibling
folders **(call)**. The root is configurable. If the drive is not mounted, jobs
fail with a clear message and never write to the bare mount point.
Non-automatic subtitles are saved in all languages offered. **(call)** A job is
refused when the known size would leave less than 2 GB free. **(call)**

### Login cookies
Off by default. When enabled for a site, only that site's cookies are passed, in a
file readable only by the owner and removed when the job ends. Never logged.

### Updating yt-dlp
Settings shows the version and an update button. A failed update keeps the old
version. When a known site fails, the error suggests updating.

## Error handling

Messages distinguish: login required, DRM-protected, region-blocked, unavailable,
link expired, network failure, disk full, app not installed. DRM is reported and
never worked around. Technical details can be copied from the Failed tab. A job is
done only after ffprobe confirms video, and audio when the source has it.

## Installation

One user-level script, no sudo: creates the virtual environment, registers the
bridge with Chrome, adds the D-Bus service and launcher entry. An uninstaller
removes these and leaves downloaded videos alone. Loading the extension at
`chrome://extensions` is a manual step the owner performs once.

## Build order

1. **Prove the risk:** yt-dlp against one TikTok, one Bstation, and one YouTube video here. The
   test is anonymous. If a site fails or needs login, report to the owner before
   using any cookies or building further. If login proves necessary, the cookie
   option moves from step 5 to step 2. **(call)**
2. **First usable path:** button, bridge, minimal app, finished file.
3. **Generic detection** for `blob:` players.
4. **Queue and window:** pause, resume, history, settings.
5. **Hardening:** login option, updates, error messages, uninstaller.

## Acceptance

- One TikTok video from the feed, one free Bstation video, one YouTube video, one
  YouTube Short, and one non-DRM `blob:` video from another site each download through the button and play offline with sound.
- The TikTok feed test saves the visible video, not a neighbour.
- Pause, quit, reopen, resume yields a playable file.
- Closing Chrome mid-download does not stop the job.
- An HLS stream made of `.ts` segments and a standalone `.ts` file each become one
  playable file.
- A DRM site gives a clear refusal, with no broken file.

Automated tests cover candidate ranking, message validation, queue transitions, and
file naming, using local fixtures instead of live sites.

## Constraints and risks

- YouTube needs a JavaScript runtime for yt-dlp. Node exists only under nvm, so the
  installer records an absolute path to a supported runtime.
- YouTube's terms generally forbid downloads outside its own features. The owner was
  told, and Claude recommended using it for own or permitted videos.
- Keep the job type explicit (video now) in the queue and storage so other types can
  be added later. Build nothing else for them yet.
- Sites change without notice; yt-dlp updates are routine maintenance.
- Downloading may breach a site's terms even for private study. The owner is
  responsible for what is saved.
- Page data is untrusted: titles and URLs are validated and never reach a shell.
- The extension needs access to all sites to detect videos. It sends page data only
  to the local app; there is no telemetry.

## Left to the builder

Module layout, message format, database schema, button styling, test tooling, and
the resolver technique for each site.
