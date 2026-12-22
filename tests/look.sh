#!/usr/bin/env bash
# Draw every page of the card offscreen, with made-up devices, into one image.
# Usage: tests/look.sh out.png
set -euo pipefail
plugin=$(realpath "$(dirname "$0")/..")
out=$(realpath -m "${1:?usage: tests/look.sh out.png}")
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
mkdir "$work/config" "$work/config/rexplugin"
for item in "$OMARCHY_PATH"/shell/*; do
  [[ $(basename "$item") == shell.qml ]] || ln -s "$item" "$work/config/"
done
cp -r "$plugin"/{Content,PlainText}.qml "$plugin/i18n" "$work/config/rexplugin/"
rows=$(printf 'https://example.invalid/not-a-real-pairing-code-%040d' 0 | qrencode -t ASCII -m 4 -o - |
  python3 -c 'import sys,json; print(json.dumps(["".join("1" if "#" in l[i:i+2] else "0" for i in range(0,len(l.rstrip("\n")),2)) for l in sys.stdin]))')
cat > "$work/config/shell.qml" <<EOF
import QtQuick
import Quickshell
import qs.Commons
import qs.Commons as Commons
import "rexplugin"

ShellRoot {
  id: shell
  readonly property var base: ({ installed: true, boot: true, running: true, updates: true, menu: true, error: "",
    devices: [{ id: "a", name: "iPad", connected: true, since: "2026-12-22" }, { id: "b", name: "<b>Old</b> <img src=x> phone with a very long name here", connected: false, since: "2026-11-02" }],
    tailnet: [{ name: "my-phone", app: "Chompy" }], pairing: { open: true, request: null }, tailscale: { step: "ready", account: "", error: "" } })
  function w(o, i) { return Object.assign({ page: "home", info: Object.assign({}, base, i || {}), target: base.devices[0], error: "", qrRows: $rows, pairStep: "", request: null,
    needsSetup: false, busy: false, devices: base.devices, tailnet: base.tailnet, tsStep: "ready" }, o) }
  readonly property var pages: [
    w({}), w({ needsSetup: true, devices: [], tailnet: [], tsStep: "off" }, { running: false }), w({ devices: [], tailnet: [], tsStep: "off", error: "Rex did not answer" }, { menu: false, updates: false }),
    w({ tailnet: [] }), w({ page: "choose" }), w({ page: "apple", pairStep: "starting" }), w({ page: "apple", pairStep: "scan" }),
    w({ page: "apple", pairStep: "scan", request: { id: "a", name: "iPhone", code: "493817" } }), w({ page: "apple", pairStep: "done" }), w({ page: "apple", pairStep: "expired" }),
    w({ page: "android", tsStep: "off" }), w({ page: "android", tsStep: "login" }), w({ page: "android", tsStep: "https" }), w({ page: "android", tsStep: "wait" }), w({ page: "android" }),
    w({ page: "remove" }), w({ page: "removeTs", target: base.tailnet[0] })
  ]
  FloatingWindow {
    implicitWidth: 1420; implicitHeight: 1900
    Rectangle {
      id: frame
      width: 1420; height: 1900; color: Commons.Color.background
      Flow {
        anchors.fill: parent; anchors.margins: 20; spacing: 20
        Repeater {
          model: shell.pages
          Rectangle {
            required property var modelData
            width: Style.space(320); height: body.implicitHeight + 32; color: Commons.Color.popups.background
            border.width: 1; border.color: Commons.Color.popups.border
            Content {
              id: body
              x: 16; y: 16; width: parent.width - 32
              widget: modelData
              strings: Translations { directory: Qt.resolvedUrl("rexplugin/i18n") }
            }
          }
        }
      }
    }
  }
  Timer { interval: 2500; running: true; onTriggered: frame.grabToImage(function(r) { r.saveToFile("$out"); console.log("SAVED"); Qt.quit() }) }
}
EOF
QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software QT_QPA_PLATFORMTHEME= QT_STYLE_OVERRIDE= \
  timeout 25 quickshell -p "$work/config" --no-color >"$work/log" 2>&1 </dev/null || true
grep -E 'WARN|ERROR' "$work/log" | sort -u | head -20 || true
grep -q SAVED "$work/log" || { echo "Nothing was drawn"; tail -20 "$work/log"; exit 1; }
