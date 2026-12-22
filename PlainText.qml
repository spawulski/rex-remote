import QtQuick
import qs.Commons
import qs.Commons as Commons

// Text that never turns into rich text: device names and errors come from outside.
Text {
  textFormat: Text.PlainText
  width: parent ? parent.width : implicitWidth
  wrapMode: Text.Wrap
  color: Commons.Color.popups.text
  font.family: Style.font.family
  font.pixelSize: Style.font.body
}
