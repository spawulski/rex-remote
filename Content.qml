import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// What the card shows. BarWidget holds the state and does the work.
Column {
  id: root
  required property var widget
  required property var strings
  readonly property var info: widget.info
  spacing: Style.space(10)

  component Action: Button {
    bordered: true
    enabled: !root.widget.busy
    opacity: enabled ? 1 : 0.5
    foreground: Commons.Color.popups.text
  }

  component DeviceRow: Item {
    id: row
    property string name: ""
    property string detail: ""
    property bool online: false
    signal removed()
    width: parent ? parent.width : 0
    height: Math.max(labels.implicitHeight, remove.implicitHeight)

    Column {
      id: labels
      anchors.left: parent.left
      anchors.right: remove.left
      anchors.rightMargin: Style.space(8)
      anchors.verticalCenter: parent.verticalCenter
      PlainText { text: row.name; elide: Text.ElideRight; wrapMode: Text.NoWrap }
      PlainText {
        text: row.detail
        font.pixelSize: Style.font.caption
        color: row.online ? Commons.Color.accent : Commons.Color.popups.text
        opacity: row.online ? 1 : 0.7
      }
    }
    PanelActionButton {
      id: remove
      anchors.right: parent.right
      anchors.verticalCenter: parent.verticalCenter
      iconText: "󰩺"
      foreground: Commons.Color.popups.text
      hoverColor: Commons.Color.urgent
      tooltipText: root.strings.t("devices.remove")
      onClicked: row.removed()
    }
  }

  PlainText {
    readonly property var titles: ({ choose: "choose.title", apple: "choose.apple", android: "choose.android" })
    text: root.widget.page === "remove" && root.widget.target
        ? root.strings.t("remove.title").arg(root.widget.target.name || root.strings.t("unnamed"))
      : root.widget.page === "removeTs" && root.widget.target
        ? root.strings.t("remove.title").arg(root.widget.target.name)
      : root.strings.t(titles[root.widget.page] || (root.widget.needsSetup ? "setup.title" : "title"))
    font.pixelSize: Style.font.subtitle
    font.bold: true
  }

  // --- Home ---
  Column {
    visible: root.widget.page === "home"
    width: parent.width
    spacing: Style.space(10)

    PlainText { visible: !root.info; text: root.strings.t("busy") }
    PlainText {
      visible: root.widget.needsSetup || (root.info !== null && !root.info.updates)
      text: root.strings.t(root.widget.needsSetup ? "setup.body" : "updates.body")
    }
    Action {
      visible: root.widget.needsSetup || (root.info !== null && !root.info.updates)
      text: root.strings.t("setup.button")
      onClicked: root.widget.terminal(root.widget.shellQuote(root.widget.helper) + " setup")
    }

    Repeater {
      model: root.widget.devices
      DeviceRow {
        required property var modelData
        name: modelData.name || root.strings.t("unnamed")
        online: modelData.connected
        detail: modelData.connected ? root.strings.t("devices.connected") : root.strings.t("devices.since").arg(modelData.since)
        onRemoved: { root.widget.target = modelData; root.widget.show("remove") }
      }
    }
    Repeater {
      model: root.widget.tailnet
      DeviceRow {
        required property var modelData
        name: modelData.name
        online: true
        detail: root.strings.t("devices.tailscale").arg(modelData.app)
        onRemoved: { root.widget.target = modelData; root.widget.show("removeTs") }
      }
    }
    // A lost phone is offline more often than not, so this row stays without one.
    DeviceRow {
      visible: root.widget.tsStep !== "off" && root.widget.tailnet.length === 0
      name: root.strings.t("tailscale.name")
      detail: root.strings.t("tailscale.on")
      onRemoved: { root.widget.target = { name: name }; root.widget.show("removeTs") }
    }
    PlainText {
      visible: root.info !== null && root.info.running && root.widget.devices.length === 0 && root.widget.tsStep === "off"
      text: root.strings.t("devices.none")
      opacity: 0.7
    }

    Column {
      visible: root.info !== null && root.info.running
      width: parent.width
      spacing: Style.space(6)
      Action {
        width: parent.width
        text: root.strings.t("devices.add")
        onClicked: root.widget.show("choose")
      }
      Action {
        visible: root.info !== null && !root.info.menu
        width: parent.width
        text: root.strings.t("menu.start")
        onClicked: root.widget.act(["menu-ensure"])
      }
      Action {
        width: parent.width
        text: root.strings.t("menu.edit")
        onClicked: root.widget.act(["menu-edit"], root.widget.close)
      }
    }
  }

  // --- Choose ---
  Column {
    visible: root.widget.page === "choose"
    width: parent.width
    spacing: Style.space(6)
    PlainText { text: root.strings.t("choose.warning"); bottomPadding: Style.space(4) }
    Action { width: parent.width; text: root.strings.t("choose.apple"); onClicked: root.widget.startPairing() }
    Action { width: parent.width; text: root.strings.t("choose.android"); onClicked: root.widget.show("android") }
  }

  // --- iPhone or iPad ---
  Column {
    visible: root.widget.page === "apple"
    width: parent.width
    spacing: Style.space(10)

    PlainText { visible: root.widget.pairStep === "starting"; text: root.strings.t("apple.wait") }

    Rectangle {
      id: qr
      readonly property int count: root.widget.qrRows.length
      readonly property int cell: count > 0 ? Math.max(3, Math.floor(Style.space(260) / count)) : 0
      visible: root.widget.pairStep === "scan" && !root.widget.request && count > 0
      anchors.horizontalCenter: parent.horizontalCenter
      width: count * cell
      height: width
      color: "white"
      Grid {
        columns: qr.count
        LayoutMirroring.enabled: false
        Repeater {
          model: qr.visible ? qr.count * qr.count : 0
          Rectangle {
            required property int index
            width: qr.cell
            height: qr.cell
            color: (root.widget.qrRows[Math.floor(index / qr.count)] || "").charAt(index % qr.count) === "1" ? "#111111" : "transparent"
          }
        }
      }
    }
    PlainText { visible: qr.visible; text: root.strings.t("apple.scan") }

    PlainText {
      visible: root.widget.request !== null
      text: root.widget.request ? root.strings.t("apple.check").arg(root.widget.request.name || root.strings.t("unnamed")) : ""
    }
    PlainText {
      visible: root.widget.request !== null
      text: root.widget.request ? root.widget.request.code : ""
      horizontalAlignment: Text.AlignHCenter
      font.pixelSize: Style.font.subtitle * 2
      font.bold: true
      font.letterSpacing: Style.space(4)
    }
    PlainText { visible: root.widget.request !== null; text: root.strings.t("apple.codeBody") }
    Row {
      visible: root.widget.request !== null
      spacing: Style.space(6)
      Action {
        text: root.strings.t("apple.allow")
        onClicked: root.widget.act(["pair-confirm", root.widget.request.id], function() { root.widget.pairStep = "done" })
      }
      Action {
        text: root.strings.t("apple.reject")
        onClicked: root.widget.act(["pair-reject", root.widget.request.id], function() { root.widget.show("home") })
      }
    }

    PlainText { visible: root.widget.pairStep === "done"; text: root.strings.t("apple.done") }
    PlainText { visible: root.widget.pairStep === "expired" && root.widget.error === ""; text: root.strings.t("apple.expired") }
    Action {
      visible: root.widget.pairStep === "expired"
      text: root.strings.t("apple.again")
      onClicked: root.widget.startPairing()
    }
  }

  // --- Android ---
  Column {
    id: android
    visible: root.widget.page === "android"
    width: parent.width
    spacing: Style.space(10)
    readonly property string step: root.widget.tsStep
    // What each step says, and what its button says and does.
    readonly property var steps: ({
      off: ["android.offBody", "android.on", ["tailscale-on"]],
      login: ["android.loginBody", "android.login", ["tailscale-login"]],
      approve: ["android.approveBody", "android.approve", ["tailscale-machines"]],
      https: ["android.httpsBody", "android.https", ["tailscale-dns"]],
      wait: ["android.waitBody", "", null],
      ready: ["android.readyBody", "android.show", null],
      members: ["android.members", "removeTs.off", ["tailscale-off"]],
      error: ["android.error", "android.retry", ["tailscale-on"]]
    })
    readonly property var now: steps[step] || steps.wait

    PlainText {
      text: android.step === "error" ? root.strings.t("android.error").arg(root.info.tailscale.error) : root.strings.t(android.now[0])
    }
    Row {
      spacing: Style.space(6)
      Action {
        visible: android.now[1] !== ""
        text: android.now[1] ? root.strings.t(android.now[1]) : ""
        onClicked: android.step === "ready" ? root.widget.terminal("rex server tailscale pair") : root.widget.act(android.now[2])
      }
      Action {
        visible: android.step === "https"
        text: root.strings.t("android.retry")
        onClicked: root.widget.act(["tailscale-on"])
      }
    }
  }

  // --- Remove ---
  Column {
    visible: root.widget.page === "remove"
    width: parent.width
    spacing: Style.space(10)
    PlainText { text: root.strings.t("remove.body") }
    Action {
      text: root.strings.t("remove.button")
      foreground: Commons.Color.urgent
      onClicked: root.widget.act(["device-remove", root.widget.target.id], function() { root.widget.show("home") })
    }
  }
  Column {
    visible: root.widget.page === "removeTs"
    width: parent.width
    spacing: Style.space(10)
    PlainText { text: root.strings.t("removeTs.body") }
    Row {
      spacing: Style.space(6)
      Action { text: root.strings.t("removeTs.machines"); onClicked: root.widget.act(["tailscale-machines"]) }
      Action {
        text: root.strings.t("removeTs.off")
        foreground: Commons.Color.urgent
        onClicked: root.widget.act(["tailscale-off"], function() { root.widget.show("home") })
      }
    }
  }

  PlainText {
    readonly property string problem: root.widget.error || (root.info ? root.info.error || "" : "")
    visible: problem !== ""
    text: problem
    color: Commons.Color.urgent
  }
  Action {
    visible: root.widget.page !== "home"
    bordered: false
    text: root.strings.t(root.widget.page === "apple" && root.widget.pairStep !== "done" ? "cancel" : "back")
    onClicked: root.widget.show("home")
  }
}
