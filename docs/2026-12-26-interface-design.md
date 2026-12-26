# Interface redesign

Approved by the owner on 2026-12-26 from two mockups. Goal: people who know Internet Download Manager
on Windows feel at home on Linux. The layout is familiar; the name, icons, and artwork are our own.

## Button on videos

- Always fully opaque with a white ring, so it stands out on any video.
- Three forms: full for 3 seconds, then a circle that expands on hover or focus, and a slim tab at the
  edge of the video after pressing the minus. The tab is remembered per site; a click brings the button back.
- There is no close button. The menu can turn the button off for a site.
- Menu: preview, title, site, duration; Video and Audio only; one row per quality with label and size.
- The preview is drawn from the playing video, because page policies may block loading an image.

## Desktop window

- Menu bar, toolbar with labels, categories on the left, sortable table, status bar.
- Columns: file name, size, status with progress, speed, time left, added, site.
- Several rows can be selected. Double click opens a finished file, right click opens a menu.
- Follows the light or dark style of the desktop. No thumbnails, so nothing extra is fetched.

## Asking before a download

- On by default; **Ask before each download** in Options turns it off. Applies to Chrome and Add URL.
- A window of its own, so a click in Chrome does not bring up the whole app: address, category, name,
  folder, quality, estimated size, free space. Start Download, Download Later (added as paused), Cancel.
- Nothing is downloaded or saved, login cookies included, until the owner agrees.
- Changing the category switches between the video and audio only, and suggests that category's folder.
- A folder can be remembered per category. It is then used as it is, without a folder per site; Options resets it.
- Each job keeps its own folder and name. A typed name has no ID, so a name already in use is refused, and
  only files with endings that ZDM writes are ever deleted under it.
- Continuing an unfinished download does not ask again.

## For other people

- New installations save to `~/ZDM`. A folder chosen earlier in Options is kept.
- MIT license.
