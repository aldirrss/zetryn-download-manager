#!/bin/bash
# Installs Zetryn Download Manager for the current user. Safe to run again.
set -euo pipefail

SOURCE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ID=id.zetryn.DownloadManager
HOST=id.zetryn.download_manager
EXTENSION_ID=ojobfnalignpfkgdgkhchaadnbdpjblp
DATA="${ZDM_DATA_DIR:-${HOME:?}/.local/share/zdm}"
SHARE="${XDG_DATA_HOME:-${HOME:?}/.local/share}"
CHROME_HOSTS="${ZDM_CHROME_HOSTS:-${HOME:?}/.config/google-chrome/NativeMessagingHosts}"
PYTHON=/usr/bin/python3

fail() { echo "Error: $1" >&2; exit 1; }

"$PYTHON" -c "import gi; gi.require_version('Gtk', '4.0'); gi.require_version('Adw', '1')
from gi.repository import Adw, Gtk; raise SystemExit(Gtk.check_version(4, 12, 0) or (Adw.MINOR_VERSION < 5 and 1) or 0)" 2>/dev/null \
  || fail "GTK 4.12 and libadwaita 1.5 are needed (Ubuntu 24.04 or newer). Run: sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1"
"$PYTHON" -c "import ensurepip" 2>/dev/null || fail "venv is missing. Run: sudo apt install python3-venv"
{ [ -x /usr/bin/ffprobe ] || [ -x "$HOME/.local/bin/ffprobe" ]; } || fail "ffmpeg is missing. Run: sudo apt install ffmpeg"

mkdir -p "$DATA/bin" "$SHARE/applications" "$SHARE/dbus-1/services" \
  "$SHARE/icons/hicolor/scalable/apps" "$CHROME_HOSTS"

# Replace the program files as a whole, so files deleted upstream do not linger.
rm -rf "${DATA:?}/app.new"
mkdir "${DATA:?}/app.new"
cp -r "$SOURCE/app/zdm" "$DATA/app.new/"
rm -rf "${DATA:?}/app"
mv "${DATA:?}/app.new" "$DATA/app"

if [ ! -x "$DATA/engine/bin/python" ]; then
  echo "Installing the download engine..."
  PYTHONPATH="$DATA/app" "$PYTHON" -m zdm.updater "$DATA" >/dev/null || fail "Could not install yt-dlp"
fi

for name in zdm zdm-bridge; do
  module=$([ "$name" = zdm ] && echo zdm.main || echo zdm.bridge)
  printf '#!/bin/sh\nPYTHONPATH="%s" exec %s -m %s "$@"\n' "$DATA/app" "$PYTHON" "$module" > "$DATA/bin/$name"
  chmod 755 "$DATA/bin/$name"
done

sed "s|@BIN@|$DATA/bin|" "$SOURCE/packaging/$ID.desktop" > "$SHARE/applications/$ID.desktop"
sed "s|@BIN@|$DATA/bin|" "$SOURCE/packaging/$ID.service" > "$SHARE/dbus-1/services/$ID.service"
cp "$SOURCE/packaging/$ID.svg" "$SHARE/icons/hicolor/scalable/apps/"
cat > "$CHROME_HOSTS/$HOST.json" <<JSON
{
  "name": "$HOST",
  "description": "Zetryn Download Manager",
  "path": "$DATA/bin/zdm-bridge",
  "type": "stdio",
  "allowed_origins": ["chrome-extension://$EXTENSION_ID/"]
}
JSON
update-desktop-database -q "$SHARE/applications" 2>/dev/null || true
gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
  --method org.freedesktop.DBus.ReloadConfig >/dev/null 2>&1 || true

if pgrep -u "$(id -u)" -f "[z]dm.main --gapplication-service|[z]dm.main$" >/dev/null; then
  echo "ZDM is still running the previous version. Close its window; the update starts a minute later."
fi
echo "Installed. Load the extension folder at chrome://extensions:"
echo "  $SOURCE/extension"
