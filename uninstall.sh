#!/bin/bash
# Removes Zetryn Download Manager for the current user. Downloaded videos are kept.
set -euo pipefail

ID=id.zetryn.DownloadManager
DATA="${ZDM_DATA_DIR:-${HOME:?}/.local/share/zdm}"
SHARE="${XDG_DATA_HOME:-${HOME:?}/.local/share}"
CONFIG="${XDG_CONFIG_HOME:-${HOME:?}/.config}/zdm"
CHROME_HOSTS="${ZDM_CHROME_HOSTS:-${HOME:?}/.config/google-chrome/NativeMessagingHosts}"

running=$(gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
  --method org.freedesktop.DBus.NameHasOwner "$ID" 2>/dev/null || true)
if [ "$running" = "(true,)" ]; then
  gapplication action "$ID" quit || true
  sleep 1
fi

rm -f "${CHROME_HOSTS:?}/id.zetryn.download_manager.json" "${SHARE:?}/applications/$ID.desktop" \
  "${SHARE:?}/dbus-1/services/$ID.service" "${SHARE:?}/icons/hicolor/scalable/apps/$ID.svg"
# Listed one by one, so nothing unexpected in these folders is deleted.
rm -rf "${DATA:?}/app" "${DATA:?}/app.new" "${DATA:?}/bin" "${DATA:?}/engine" "${DATA:?}/engine.new" \
  "${DATA:?}/engines" "${DATA:?}/thumbnails"
rm -f "${DATA:?}/zdm.db" "${DATA:?}/zdm.db-wal" "${DATA:?}/zdm.db-shm" "${DATA:?}/app.log" \
  "${DATA:?}/bridge.log" "${CONFIG:?}/settings.json" "${CONFIG:?}/settings.json.bad" "${CONFIG:?}/settings.json.tmp"
if [ -n "${XDG_RUNTIME_DIR:-}" ]; then
  rm -f "${XDG_RUNTIME_DIR:?}"/zdm/*.cookies
fi
rmdir "$DATA" "$CONFIG" 2>/dev/null || true
update-desktop-database -q "$SHARE/applications" 2>/dev/null || true

echo "Removed. Your videos are untouched. Remove the extension at chrome://extensions."
