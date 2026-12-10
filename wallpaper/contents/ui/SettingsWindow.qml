import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Window
import org.ascii.luffy 1.0

Window {
    id: win
    width: 740
    height: 820
    minimumWidth: 640
    minimumHeight: 620
    visible: true
    title: "ASCII Live Wallpaper 2.0 — Studio Controls"
    color: "#07090F"

    property bool initialized: false

    Timer {
        id: applyDebounce
        interval: 60
        repeat: false
        onTriggered: {
            if (!win.initialized) return
            AsciiBridge.applyPlasmaConfig({
                VideoPath: panel.videoPath,
                CharSize: panel.charSize,
                Density: panel.density,
                Contrast: panel.contrast,
                Brightness: panel.brightness,
                Gamma: panel.gamma,
                EdgeBoost: panel.edgeBoost,
                Scanlines: panel.scanlines,
                ScanlineIntensity: panel.scanlineIntensity,
                RampPreset: panel.rampPreset,
                CustomChars: panel.customChars,
                FontFamily: panel.fontFamily,
                RenderQuality: panel.renderQuality,
                FitMode: panel.fitMode,
                PlaybackRate: panel.playbackRate,
                Paused: panel.paused,
                Loop: panel.loopPlayback,
                Volume: panel.volume,
                Muted: panel.muted
            })
        }
    }

    QQC2.ScrollView {
        anchors.fill: parent
        contentWidth: availableWidth
        clip: true

        ControlPanel {
            id: panel
            width: win.width - 20
            x: 10
            y: 10
            liveApply: true

            onSettingsEdited: applyDebounce.restart()
        }
    }

    Component.onCompleted: {
        AsciiBridge.registerHost(false)
        const cfg = AsciiBridge.readPlasmaConfig()
        if (cfg.VideoPath !== undefined) panel.videoPath = String(cfg.VideoPath)
        if (cfg.CharSize !== undefined) panel.charSize = Number(cfg.CharSize)
        if (cfg.Density !== undefined) panel.density = Number(cfg.Density)
        if (cfg.Contrast !== undefined) panel.contrast = Number(cfg.Contrast)
        if (cfg.Brightness !== undefined) panel.brightness = Number(cfg.Brightness)
        if (cfg.Gamma !== undefined) panel.gamma = Number(cfg.Gamma)
        if (cfg.EdgeBoost !== undefined) panel.edgeBoost = Number(cfg.EdgeBoost)
        if (cfg.Scanlines !== undefined) panel.scanlines = (cfg.Scanlines === true || cfg.Scanlines === "true")
        if (cfg.ScanlineIntensity !== undefined) panel.scanlineIntensity = Number(cfg.ScanlineIntensity)
        if (cfg.RampPreset !== undefined && String(cfg.RampPreset).length > 0) panel.rampPreset = String(cfg.RampPreset)
        if (cfg.CustomChars !== undefined && String(cfg.CustomChars).length > 0) panel.customChars = String(cfg.CustomChars)
        if (cfg.FontFamily !== undefined && String(cfg.FontFamily).length > 0) panel.fontFamily = String(cfg.FontFamily)
        if (cfg.RenderQuality !== undefined) panel.renderQuality = Number(cfg.RenderQuality)
        if (cfg.FitMode !== undefined) panel.fitMode = Number(cfg.FitMode)
        if (cfg.PlaybackRate !== undefined) panel.playbackRate = Number(cfg.PlaybackRate)
        if (cfg.Paused !== undefined) panel.paused = (cfg.Paused === true || cfg.Paused === "true")
        if (cfg.Loop !== undefined) panel.loopPlayback = (cfg.Loop === true || cfg.Loop === "true")
        if (cfg.Volume !== undefined) panel.volume = Number(cfg.Volume)
        if (cfg.Muted !== undefined) panel.muted = (cfg.Muted === true || cfg.Muted === "true")
        win.initialized = true
    }
}
