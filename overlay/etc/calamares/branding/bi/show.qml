import QtQuick 2.15

Rectangle {
    SystemPalette { id: colours }
    color: colours.window
    function onActivate() {}
    function onLeave() {}
    Image {
        id: logo
        anchors.centerIn: parent
        anchors.verticalCenterOffset: -30
        source: "logo.png"
        sourceSize.width: 160
    }
    Text {
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: logo.bottom
        anchors.topMargin: 28
        color: colours.windowText
        font.pixelSize: 17
        text: "Copying bi-os to the disk. This takes a few minutes."
    }
}
