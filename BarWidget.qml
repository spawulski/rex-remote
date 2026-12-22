import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

BarWidget {
  id: root
  moduleName: "io.github.spawulski.rex-remote"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  readonly property string helper: decodeURIComponent(String(Qt.resolvedUrl("bin/omarchy-rex")).replace(/^file:\/\//, ""))

  property bool popupOpen: false
  // home, choose, apple, android, remove or removeTs
  property string page: "home"
  property var info: null
  property var target: null
  property string error: ""
  property var qrRows: []
  // Pairing an iPhone or iPad: "" (not pairing), starting, scan, done or expired.
  property string pairStep: ""
  // Set when a status that began before the pairing window opened is still coming.
  property bool skipStatus: false

  readonly property var devices: info ? info.devices : []
  readonly property var tailnet: info ? info.tailnet : []
  readonly property string tsStep: info ? info.tailscale.step : "off"
  readonly property var request: pairStep === "scan" && info ? info.pairing.request : null
  readonly property bool needsSetup: info !== null && (!info.installed || !info.boot)
  readonly property bool busy: action.running

  function close() { popupOpen = false }

  function show(name) {
    if (page === "apple" && name !== "apple") stopPairing()
    page = name
    error = ""
    refresh()
  }

  function refresh() {
    if (!statusProc.running) statusProc.running = true
  }

  // Runs one helper command at a time. `then` runs only if it worked.
  property var afterAction: null
  function act(args, then) {
    if (action.running) return
    error = ""
    afterAction = then || null
    action.command = [helper].concat(args)
    action.running = true
  }

  function parse(text) {
    try { return JSON.parse(text) } catch (e) { return { error: "The Rex helper gave no answer." } }
  }

  function startPairing() {
    page = "apple"
    error = ""
    qrRows = []
    pairStep = "starting"
    if (!pairProc.running) pairProc.running = true
  }

  // Closes the pairing window, so a code nobody scanned can't be used later.
  function stopPairing() {
    if (pairStep === "starting" || pairStep === "scan") Quickshell.execDetached([helper, "pair-close"])
    pairStep = ""
    qrRows = []
  }

  function terminal(command) {
    close()
    Quickshell.execDetached(["omarchy-launch-floating-terminal-with-presentation", command])
  }

  function shellQuote(text) { return "'" + text.replace(/'/g, "'\\''") + "'" }

  onPopupOpenChanged: {
    if (popupOpen) { page = "home"; error = ""; refresh() }
    else stopPairing()
  }
  Component.onDestruction: stopPairing()

  Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  // Nothing runs while the card is closed.
  Timer {
    interval: root.page === "apple" || root.page === "android" ? 1500 : 5000
    repeat: true
    running: root.popupOpen
    onTriggered: root.refresh()
  }

  Process {
    id: statusProc
    command: [root.helper, "status"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var next = root.parse(text)
        if (next.devices === undefined) { root.error = String(next.error || ""); return }
        if (root.skipStatus) { root.skipStatus = false; return }
        root.info = next
        if (root.pairStep === "scan" && !root.busy && !next.pairing.open) root.pairStep = "expired"
      }
    }
  }

  Process {
    id: pairProc
    command: [root.helper, "pair-start"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var result = root.parse(text)
        if (root.pairStep !== "starting") {
          // The card closed while the code was on its way.
          Quickshell.execDetached([root.helper, "pair-close"])
          return
        }
        if (result.error) { root.error = String(result.error); root.pairStep = "expired"; return }
        root.qrRows = result.rows
        // The status in memory is older than the window that just opened.
        root.info = Object.assign({}, root.info, { pairing: { open: true, request: null } })
        root.skipStatus = statusProc.running
        root.pairStep = "scan"
      }
    }
  }

  Process {
    id: action
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var result = root.parse(text)
        if (result.error) root.error = String(result.error)
        else if (root.afterAction) root.afterAction()
        root.afterAction = null
        root.refresh()
      }
    }
  }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    // The icon is a drawing, so the button gets the size it would give a glyph.
    labelVisible: false
    hasVisualContent: true
    fixedWidth: vertical ? -1 : Style.bar.iconSlot
    fixedHeight: vertical ? Style.bar.iconSlot : -1
    tooltipText: strings.t("tooltip")
    onPressed: root.popupOpen = !root.popupOpen

    DinoIcon {
      anchors.centerIn: parent
      size: Math.min(Style.bar.iconCanvas, Style.bar.iconSize * 1.2)
      color: button.foreground
      scale: button.pressScale
    }
  }

  PopupCard {
    id: popup
    anchorItem: root
    bar: root.bar
    owner: root
    open: root.popupOpen
    contentWidth: popup.fittedContentWidth(Style.space(320))
    contentHeight: popup.fittedContentHeight(content.implicitHeight)

    Content {
      id: content
      width: parent.width
      widget: root
      strings: strings
    }
  }
}
