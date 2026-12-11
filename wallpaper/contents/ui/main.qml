import QtQuick
import QtQuick.Window
import org.kde.plasma.plasmoid
import org.ascii.luffy 1.0

WallpaperItem {
    id: root

    accentColor: "#000000"

    AsciiSurface {
        id: surface
        anchors.fill: parent

        videoPath: root.configuration.VideoPath || ""
        charSize: Number(root.configuration.CharSize || 9)
        density: root.configuration.Density !== undefined ? Number(root.configuration.Density) : 1.0
        contrast: root.configuration.Contrast !== undefined ? Number(root.configuration.Contrast) : 1.15
        brightness: root.configuration.Brightness !== undefined ? Number(root.configuration.Brightness) : 0.0
        gamma: root.configuration.Gamma !== undefined ? Number(root.configuration.Gamma) : 1.0
        edgeBoost: root.configuration.EdgeBoost !== undefined ? Number(root.configuration.EdgeBoost) : 0.45
        scanlines: Boolean(root.configuration.Scanlines)
        scanlineIntensity: root.configuration.ScanlineIntensity !== undefined ? Number(root.configuration.ScanlineIntensity) : 0.25
        rampPreset: root.configuration.RampPreset || "anime"
        customChars: root.configuration.CustomChars || " .:-=+*#%@"
        fontFamily: root.configuration.FontFamily || "Hack"
        renderQuality: root.configuration.RenderQuality !== undefined ? Number(root.configuration.RenderQuality) : 2
        fitMode: root.configuration.FitMode !== undefined ? Number(root.configuration.FitMode) : 0
        playbackRate: root.configuration.PlaybackRate !== undefined ? Number(root.configuration.PlaybackRate) : 1.0
        paused: Boolean(root.configuration.Paused)
        loopPlayback: root.configuration.Loop !== undefined ? Boolean(root.configuration.Loop) : true
        volume: root.configuration.Volume !== undefined ? Number(root.configuration.Volume) : 0.7
        muted: root.configuration.Muted !== undefined ? Boolean(root.configuration.Muted) : true

        bridgeHost: true
        syncBridgeConfig: false
        devicePixelRatioOverride: (Screen.devicePixelRatio && Screen.devicePixelRatio > 0) ? Screen.devicePixelRatio : 1.0
    }

    Component.onCompleted: root.loading = false
}
