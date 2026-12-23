import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    visible: true
    width: 900
    height: 700
    title: "Progetto Nux"

    function send() {
        if (backend.busy || !model.currentText || !input.text.trim()) return
        backend.send(model.currentText, input.text)
        input.clear()
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 12

        RowLayout {
            ComboBox {
                id: model
                Layout.fillWidth: true
                model: backend.models
                enabled: !backend.busy
            }
            Button {
                text: "Nuova chat"
                enabled: !backend.busy
                onClicked: { backend.reset(); output.clear() }
            }
            Label { text: backend.status }
        }

        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            TextArea {
                id: output
                readOnly: true
                wrapMode: TextEdit.Wrap
                textFormat: TextEdit.PlainText
            }
        }

        RowLayout {
            TextArea {
                id: input
                Layout.fillWidth: true
                wrapMode: TextEdit.Wrap
                placeholderText: "Scrivi un messaggio (Invio per inviare)"
                Keys.onPressed: (event) => {
                    if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter)
                            && !(event.modifiers & Qt.ShiftModifier)) {
                        event.accepted = true
                        send()
                    }
                }
            }
            Button {
                text: "Invia"
                enabled: !backend.busy
                onClicked: send()
            }
        }
    }

    Connections {
        target: backend
        function onPiece(text) {
            output.insert(output.length, text)
            output.cursorPosition = output.length
        }
    }
}
