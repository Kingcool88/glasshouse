/*
 * One picture of the Picture frame screen saver. There are two, one fading in over the
 * other as the picture changes.
 *
 * The picture drifts slowly over a few dozen pixels, too slowly to be seen
 * moving, so on an OLED no edge stays on the same pixels for its whole time on
 * screen. Filling the screen, it is drawn a little larger than the screen, so
 * the drift never shows an edge.
 *
 * On a mat (main.qml draws the mat itself, so a fade does not dim it), the
 * picture sits in a bevelled window cut in it, a little smaller than on black:
 * a lighter edge round the picture, a thin line where they meet, and a shadow
 * along the top of the picture as from a light above.
 */
import QtQuick 2.5

Item {
    id: frame
    anchors.fill: parent
    opacity: 0
    visible: opacity > 0

    property string fit: "fit"
    // Seconds, from the window's clock.
    property real t: 0
    property real seed: Math.random() * 1000
    property var info: null
    property var pending: null
    property bool waiting: false

    signal ready()
    signal failed()

    property int fadeMs: 3000
    Behavior on opacity { NumberAnimation { duration: frame.fadeMs; easing.type: Easing.InOutQuad } }

    function show(url, details) {
        frame.pending = details || null;
        frame.waiting = true;
        frame.seed = Math.random() * 1000;
        frame.ratio = 0;
        img.source = "";
        img.source = url;
    }

    function clear() {
        frame.waiting = false;
        img.source = "";
    }

    // About ten minutes for one sweep, each frame on its own path.
    property real phase: frame.t * 2 * Math.PI / 600 + frame.seed
    // A picture already about the screen's shape, such as one made for a TV,
    // fills it on "fit" too: drawn smaller, it would only gain a black border.
    // Taken once as it loads: a fill decodes it at another size.
    property real ratio: 0
    property bool screenShaped: ratio > 0 && height > 0 && Math.abs(ratio / (width / height) - 1) < 0.12
    property bool filling: frame.fit === "fill" || (frame.fit === "fit" && frame.screenShaped)
    property bool matted: frame.fit === "mat" || frame.fit === "matdark"
    property bool darkMat: frame.fit === "matdark"
    property int bevel: 12
    property real driftX: (filling ? 0.025 : 0.022) * width
    property real driftY: (filling ? 0.025 : 0.022) * height

    // The bevel of the mat's window.
    Rectangle {
        visible: frame.matted && img.status === Image.Ready
        width: img.paintedWidth + 2 * frame.bevel
        height: img.paintedHeight + 2 * frame.bevel
        x: img.x + (img.width - width) / 2
        y: img.y + (img.height - height) / 2
        color: frame.darkMat ? "#34312d" : "#f3efe7"
        border.width: 1
        border.color: frame.darkMat ? "#141311" : "#cfc8bb"
    }

    Image {
        id: img
        asynchronous: true
        cache: false
        smooth: true
        // A phone's photo, turned as its camera says. Set from script: Qt 5.2
        // (webOS 2) has no autoTransform, and naming it here would fail the load.
        Component.onCompleted: if ("autoTransform" in img) img.autoTransform = true
        fillMode: frame.filling ? Image.PreserveAspectCrop : Image.PreserveAspectFit
        // Decoded at the screen's size: a museum's 3400 pixel print would take
        // a tenfold share of the TV's memory otherwise.
        sourceSize.width: 1920
        sourceSize.height: 1080
        width: frame.width * (frame.filling ? 1.06 : frame.matted ? 0.74 : 0.86)
        height: frame.height * (frame.filling ? 1.06 : frame.matted ? 0.76 : 0.86)
        x: (frame.width - width) / 2 + frame.driftX * Math.sin(frame.phase)
        y: (frame.height - height) / 2 + frame.driftY * Math.sin(frame.phase * 0.73 + 1.7)

        onStatusChanged: {
            if (!frame.waiting) return;
            if (status === Image.Ready) {
                frame.ratio = img.implicitHeight > 0 ? img.implicitWidth / img.implicitHeight : 0;
                frame.waiting = false;
                frame.info = frame.pending;
                frame.ready();
            } else if (status === Image.Error) {
                frame.waiting = false;
                frame.failed();
            }
        }
    }

    // Where the picture meets the bevel, and the shadow the mat casts on its top.
    Rectangle {
        visible: frame.matted && img.status === Image.Ready
        width: img.paintedWidth + 2
        height: img.paintedHeight + 2
        x: img.x + (img.width - width) / 2
        y: img.y + (img.height - height) / 2
        color: "transparent"
        border.width: 1
        border.color: frame.darkMat ? "#0a0a0a" : "#8a8070"
    }
    Rectangle {
        visible: frame.matted && img.status === Image.Ready
        width: img.paintedWidth
        height: 14
        x: img.x + (img.width - width) / 2
        y: img.y + (img.height - img.paintedHeight) / 2
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#59000000" }
            GradientStop { position: 1.0; color: "#00000000" }
        }
    }
}
