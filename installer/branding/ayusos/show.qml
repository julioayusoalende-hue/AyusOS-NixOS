import QtQuick 2.15

Rectangle {
    id: reel
    color: "#081b18"
    property int page: 0
    readonly property var slides: [
        [qsTr("Tu escritorio con KDE Plasma"), "kde.png",
         qsTr("Abre Dolphin y pulsa F3 para ver dos carpetas a la vez. Arrastra los archivos de un lado al otro para copiarlos o moverlos.")],
        [qsTr("Un escritorio ligero con Xfce"), "xfce.png",
         qsTr("En Thunar, pulsa Ctrl + T para abrir otra carpeta en una pestaña. Cambia de pestaña sin llenar el escritorio de ventanas.")],
        [qsTr("De la primera página al PDF"), "libreoffice-writer",
         qsTr("Escribe en LibreOffice Writer y exporta el documento como PDF. Para revisarlo, ábrelo con Okular en KDE Plasma o con Atril en Xfce.")],
        [qsTr("Prepara una foto para enviarla"), "gimp",
         qsTr("En GIMP, recorta la imagen y exporta una copia en JPEG. Abre Thunderbird y arrástrala al mensaje para adjuntarla.")],
        [qsTr("Conoce tu equipo"), "terminal",
         qsTr("Abre la terminal y escribe fastfetch para ver los datos del sistema. Con btop o htop puedes consultar el uso de memoria y procesador.")]
    ]
    readonly property var slide: slides[page]
    function onActivate() { clock.restart() }
    function onLeave() { clock.stop() }
    Timer {
        id: clock
        interval: 9000
        repeat: true
        running: true
        onTriggered: reel.page = (reel.page + 1) % reel.slides.length
    }
    Image { anchors.fill: parent; source: "quietud.png"; fillMode: Image.PreserveAspectCrop }
    Rectangle { anchors.fill: parent; color: "#7805181c" }
    Item {
        id: content
        anchors.centerIn: parent
        width: 760; height: 480
        scale: Math.min(reel.width / width, reel.height / height)
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            y: 12
            text: qsTr("DESCUBRE AYUSOS")
            font { pixelSize: 13; bold: true; letterSpacing: 3 }
            color: "#80f7cc"
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            y: 39
            text: reel.slide[0]
            font { pixelSize: 29; bold: true }
            color: "white"
        }
        Loader {
            anchors.horizontalCenter: parent.horizontalCenter
            y: 92; width: 600; height: 256
            sourceComponent: reel.page < 2 ? desktop : reel.slide[1] === "terminal" ? terminal : apps
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            y: 365; width: 680
            text: reel.slide[2]
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            font.pixelSize: 19
            color: "white"
        }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            y: 442
            Repeater {
                model: reel.slides.length
                delegate: Item {
                    width: 40; height: 36
                    Rectangle {
                        anchors.centerIn: parent
                        width: index === reel.page ? 28 : 9
                        height: 9; radius: 5
                        color: index === reel.page ? "#70efbb" : "#b3c9c4"
                    }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: { reel.page = index; clock.restart() }
                    }
                }
            }
        }
    }
    Component {
        id: desktop
        Image {
            source: reel.page < 2 ? reel.slide[1] : ""
            fillMode: Image.PreserveAspectFit
            mipmap: true
        }
    }
    Component {
        id: apps
        Item {
            Row {
                anchors.centerIn: parent
                spacing: 40
                Repeater {
                    model: reel.page === 2 ? [["libreoffice-writer", "Writer"], ["okular", "Okular"], ["atril", "Atril"]]
                                           : [["gimp", "GIMP"], ["thunderbird", "Thunderbird"]]
                    delegate: Column {
                        spacing: 16
                        Image { source: modelData[0] + ".svg"; sourceSize.width: 144; sourceSize.height: 144 }
                        Text { anchors.horizontalCenter: parent.horizontalCenter; color: "white"; font.pixelSize: 21; text: modelData[1] }
                    }
                }
            }
        }
    }
    Component {
        id: terminal
        Item {
            Rectangle {
                anchors.centerIn: parent
                width: 440; height: 200; radius: 14; color: "#091619"
                Column {
                    anchors.centerIn: parent; spacing: 8
                    Repeater {
                        model: ["fastfetch", "btop", "htop"]
                        Text { text: "$  " + modelData; font.family: "monospace"; font.pixelSize: 30; color: "#80f7cc" }
                    }
                }
            }
        }
    }
}
