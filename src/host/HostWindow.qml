import QtQuick
import QtQuick.Window
import org.ascii.wallpaper 1.0

Window {
    id: win

    property var hostOptions: ({
        width: 1280,
        height: 720,
        fullscreen: false,
        frameless: false,
        clientMode: false,
        requireHostOwnership: false,
        overrideVideoPath: "",
        overrideCharSize: 0,
        quitAfterMs: 0,
        quitOnError: false
    })

    width: (win.hostOptions.width || 0) > 0 ? win.hostOptions.width : 1280
    height: (win.hostOptions.height || 0) > 0 ? win.hostOptions.height : 720
    minimumWidth: 320
    minimumHeight: 180
    visible: true
    color: "#000000"
    title: win.hostOptions.clientMode
        ? "ASCII Live Wallpaper — Standalone Client"
        : "ASCII Live Wallpaper — Standalone Host"
    flags: win.hostOptions.frameless ? (Qt.Window | Qt.FramelessWindowHint) : Qt.Window
    visibility: win.hostOptions.fullscreen ? Window.FullScreen : Window.Windowed

    AsciiSurface {
        id: surface
        anchors.fill: parent
        bridgeHost: !Boolean(win.hostOptions.clientMode)
        syncBridgeConfig: !win.hostOptions.overrideVideoPath || win.hostOptions.overrideVideoPath.length === 0
        transitionsAllowed: !Boolean(win.hostOptions.clientMode)
        devicePixelRatioOverride: Screen.devicePixelRatio > 0 ? Screen.devicePixelRatio : 1.0

        onActiveErrorTextChanged: {
            if (surface.activeErrorText.length > 0) {
                console.error("[ascii-wallpaper-host] Video error:", surface.activeErrorText)
                if (win.hostOptions.quitOnError && !surface.hasLoadedMedia) {
                    Qt.exit(1)
                }
            }
        }
    }

    // Window-mode convenience shortcuts for clean interaction and exit
    Item {
        anchors.fill: parent
        focus: true
        Keys.onEscapePressed: Qt.quit()
        Keys.onPressed: function(event) {
            if (event.key === Qt.Key_Q && (event.modifiers === Qt.NoModifier || (event.modifiers & Qt.ControlModifier))) {
                Qt.quit()
                event.accepted = true
            } else if (event.key === Qt.Key_Space) {
                AsciiBridge.togglePlayPause()
                event.accepted = true
            } else if (event.key === Qt.Key_M) {
                AsciiBridge.setMuted(!AsciiBridge.muted)
                event.accepted = true
            } else if (event.key === Qt.Key_F) {
                win.visibility = (win.visibility === Window.FullScreen) ? Window.Windowed : Window.FullScreen
                event.accepted = true
            }
        }
    }

    Timer {
        id: quitTimer
        interval: (win.hostOptions.quitAfterMs || 0) > 0 ? win.hostOptions.quitAfterMs : 1000
        running: (win.hostOptions.quitAfterMs || 0) > 0
        repeat: false
        onTriggered: Qt.quit()
    }

    Component.onCompleted: {
        if (win.hostOptions.overrideVideoPath && win.hostOptions.overrideVideoPath.length > 0) {
            surface.videoPath = win.hostOptions.overrideVideoPath
        }
        if ((win.hostOptions.overrideCharSize || 0) > 0) {
            surface.charSize = win.hostOptions.overrideCharSize
        }
        if (win.hostOptions.clientMode) {
            surface.muted = true
            AsciiBridge.registerHost(false)
        } else if (win.hostOptions.requireHostOwnership) {
            Qt.callLater(function() {
                if (!AsciiBridge.dbusRegistered) {
                    console.error("[ascii-wallpaper-host] ERROR: Failed to acquire D-Bus host ownership:", AsciiBridge.dbusError)
                    Qt.exit(3)
                }
            })
        }
    }
}
