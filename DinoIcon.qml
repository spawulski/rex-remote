import QtQuick
import QtQuick.Shapes

// A T. rex head, drawn for this plugin on a grid of 24. It takes the bar's color.
Item {
  id: root
  property color color: "white"
  property real size: 16
  implicitWidth: size
  implicitHeight: size

  Shape {
    width: 24
    height: 24
    scale: root.size / 24
    transformOrigin: Item.TopLeft
    preferredRendererType: Shape.CurveRenderer

    ShapePath {
      fillColor: root.color
      strokeWidth: -1
      fillRule: ShapePath.OddEvenFill
      PathSvg {
        path: "M23 23V9.5C23 5.5 20 2.5 16 2.5H12.5L10.5 4.5H5C2.5 4.5 1 6 1 8.2V13H2.6L4.5 16L6.4 13H7.6L9.5 16L11.4 13H14V17H5.5C4 17 3.3 17.7 3.3 18.8C3.3 20.1 4.2 21 5.6 21H12.5C13.8 21 14.5 21.8 14.5 23Z"
          + "M15 6A1.75 1.75 0 1 0 15 9.5A1.75 1.75 0 1 0 15 6Z"
      }
    }
  }
}
