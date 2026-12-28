import QtQuick
import QtQuick.Window
import org.ascii.wallpaper 1.0

Window {
    id: win

    property var hostOptions: ({
        primarySurface: true,
        clientMode: false,
        requireHostOwnership: false,
        overrideVideoPath: "",
        overrideCharSize: 0,
        quitOnError: false
    })
    property bool primarySurface: Boolean(hostOptions.primarySurface)

    // Visible stays false until C++ sets X11 EWMH desktop atoms and geometry.
    visible: false
    color: "#000000"
    title: "ASCII Live Wallpaper — X11 Desktop Surface"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnBottomHint | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput

    onPrimarySurfaceChanged: {
        if (!win.primarySurface) {
            surface.muted = true
            surface.liveMuted = true
        } else if (!win.hostOptions.clientMode) {
            var cfg = surface.syncBridgeConfig ? AsciiBridge.loadConfig() : null
            var cfgMuted = (cfg && cfg.Muted !== undefined)
                ? (cfg.Muted === true || cfg.Muted === "true")
                : AsciiBridge.muted
            surface.muted = cfgMuted
            surface.liveMuted = cfgMuted
        }
    }

    AsciiSurface {
        id: surface
        anchors.fill: parent
        bridgeHost: !Boolean(win.hostOptions.clientMode)
        syncBridgeConfig: !win.hostOptions.overrideVideoPath || win.hostOptions.overrideVideoPath.length === 0
        transitionsAllowed: !Boolean(win.hostOptions.clientMode)
        devicePixelRatioOverride: (win.screen && win.screen.devicePixelRatio > 0)
            ? win.screen.devicePixelRatio
            : (Screen.devicePixelRatio > 0 ? Screen.devicePixelRatio : 1.0)

        onLiveMutedChanged: {
            if (!win.primarySurface && !surface.liveMuted) {
                surface.liveMuted = true
            }
        }

        onActiveErrorTextChanged: {
            if (surface.activeErrorText.length > 0) {
                console.error("[ascii-wallpaper-host] Video error:", surface.activeErrorText)
                if (win.hostOptions.quitOnError) {
                    Qt.exit(1)
                }
            }
        }
    }

    Component.onCompleted: {
        if (win.hostOptions.overrideVideoPath && win.hostOptions.overrideVideoPath.length > 0) {
            surface.videoPath = win.hostOptions.overrideVideoPath
        }
        if ((win.hostOptions.overrideCharSize || 0) > 0) {
            surface.charSize = win.hostOptions.overrideCharSize
        }
        if (!win.primarySurface) {
            surface.muted = true
            surface.liveMuted = true
        }
        if (win.hostOptions.clientMode) {
            surface.muted = true
            AsciiBridge.registerHost(false)
        } else if (win.hostOptions.requireHostOwnership && win.primarySurface) {
            Qt.callLater(function() {
                if (!AsciiBridge.dbusRegistered) {
                    console.error("[ascii-wallpaper-host] ERROR: Failed to acquire D-Bus host ownership:", AsciiBridge.dbusError)
                    Qt.exit(3)
                }
            })
        }
    }
}
