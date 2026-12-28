import QtQuick
import QtQuick.Window
import org.kde.plasma.plasmoid
import org.ascii.wallpaper 1.0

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
        transitionsAllowed: true
        transitionsEnabled: root.configuration.TransitionsEnabled !== undefined ? Boolean(root.configuration.TransitionsEnabled) : true
        transitionDurationMs: root.configuration.TransitionDurationMs !== undefined ? Number(root.configuration.TransitionDurationMs) : 1500
        transitionMode: root.configuration.TransitionMode || "shuffle"
        transitionSelectedId: root.configuration.TransitionSelectedId !== undefined ? Number(root.configuration.TransitionSelectedId) : 0
        transitionIntensity: root.configuration.TransitionIntensity !== undefined ? Number(root.configuration.TransitionIntensity) : 1.0
        transitionEasing: root.configuration.TransitionEasing || "InOutCubic"
        transitionQuality: root.configuration.TransitionQuality !== undefined ? Number(root.configuration.TransitionQuality) : 1
        transitionDisabledIds: root.configuration.TransitionDisabledIds || ""
        transitionOnStartup: root.configuration.TransitionOnStartup !== undefined ? Boolean(root.configuration.TransitionOnStartup) : true
        transitionOnManual: root.configuration.TransitionOnManual !== undefined ? Boolean(root.configuration.TransitionOnManual) : true
        transitionRepeatPolicy: root.configuration.TransitionRepeatPolicy || "avoid_previous"
        transitionDirection: root.configuration.TransitionDirection || "forward"
        transitionDelayMs: root.configuration.TransitionDelayMs !== undefined ? Number(root.configuration.TransitionDelayMs) : 0
        transitionSpeed: root.configuration.TransitionSpeed !== undefined ? Number(root.configuration.TransitionSpeed) : 1.0
        transitionStrength: root.configuration.TransitionStrength !== undefined ? Number(root.configuration.TransitionStrength) : 1.0
        transitionBackgroundFade: root.configuration.TransitionBackgroundFade !== undefined ? Number(root.configuration.TransitionBackgroundFade) : 0.0
        transitionEdgeSoftness: root.configuration.TransitionEdgeSoftness !== undefined ? Number(root.configuration.TransitionEdgeSoftness) : 0.5
        transitionNoiseIntensity: root.configuration.TransitionNoiseIntensity !== undefined ? Number(root.configuration.TransitionNoiseIntensity) : 1.0
        transitionDistortion: root.configuration.TransitionDistortion !== undefined ? Number(root.configuration.TransitionDistortion) : 1.0
        transitionZoomIntensity: root.configuration.TransitionZoomIntensity !== undefined ? Number(root.configuration.TransitionZoomIntensity) : 1.0
        transitionMovementIntensity: root.configuration.TransitionMovementIntensity !== undefined ? Number(root.configuration.TransitionMovementIntensity) : 1.0
        transitionColorBlend: root.configuration.TransitionColorBlend !== undefined ? Number(root.configuration.TransitionColorBlend) : 1.0
        transitionParticleDensity: root.configuration.TransitionParticleDensity !== undefined ? Number(root.configuration.TransitionParticleDensity) : 1.0
        transitionWaveFrequency: root.configuration.TransitionWaveFrequency !== undefined ? Number(root.configuration.TransitionWaveFrequency) : 1.0
        transitionQualityMode: root.configuration.TransitionQualityMode || "manual"
        transitionRestrictExpensive: root.configuration.TransitionRestrictExpensive !== undefined ? Boolean(root.configuration.TransitionRestrictExpensive) : false
        applyReason: root.configuration.ApplyReason || ""
        applySeq: root.configuration.ApplySeq !== undefined ? Number(root.configuration.ApplySeq) : 0
        devicePixelRatioOverride: (Screen.devicePixelRatio && Screen.devicePixelRatio > 0) ? Screen.devicePixelRatio : 1.0
    }

    Component.onCompleted: root.loading = false
}
