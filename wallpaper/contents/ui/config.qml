import QtQuick

Item {
    id: root

    property var formLayout: []

    property string cfg_VideoPath: ""
    property int cfg_CharSize: 9
    property real cfg_Density: 1.0
    property real cfg_Contrast: 1.15
    property real cfg_Brightness: 0.0
    property real cfg_Gamma: 1.0
    property real cfg_EdgeBoost: 0.45
    property bool cfg_Scanlines: false
    property real cfg_ScanlineIntensity: 0.25
    property string cfg_RampPreset: "anime"
    property string cfg_CustomChars: " .:-=+*#%@"
    property string cfg_FontFamily: "Hack"
    property int cfg_RenderQuality: 2
    property int cfg_FitMode: 0
    property real cfg_PlaybackRate: 1.0
    property bool cfg_Paused: false
    property bool cfg_Loop: true
    property real cfg_Volume: 0.7
    property bool cfg_Muted: true

    implicitWidth: panel.implicitWidth
    implicitHeight: panel.implicitHeight

    ControlPanel {
        id: panel
        anchors.fill: parent

        videoPath: root.cfg_VideoPath
        charSize: root.cfg_CharSize
        density: root.cfg_Density
        contrast: root.cfg_Contrast
        brightness: root.cfg_Brightness
        gamma: root.cfg_Gamma
        edgeBoost: root.cfg_EdgeBoost
        scanlines: root.cfg_Scanlines
        scanlineIntensity: root.cfg_ScanlineIntensity
        rampPreset: root.cfg_RampPreset
        customChars: root.cfg_CustomChars
        fontFamily: root.cfg_FontFamily
        renderQuality: root.cfg_RenderQuality
        fitMode: root.cfg_FitMode
        playbackRate: root.cfg_PlaybackRate
        paused: root.cfg_Paused
        loopPlayback: root.cfg_Loop
        volume: root.cfg_Volume
        muted: root.cfg_Muted

        onVideoPathChanged: if (root.cfg_VideoPath !== videoPath) root.cfg_VideoPath = videoPath
        onCharSizeChanged: if (root.cfg_CharSize !== charSize) root.cfg_CharSize = charSize
        onDensityChanged: if (root.cfg_Density !== density) root.cfg_Density = density
        onContrastChanged: if (root.cfg_Contrast !== contrast) root.cfg_Contrast = contrast
        onBrightnessChanged: if (root.cfg_Brightness !== brightness) root.cfg_Brightness = brightness
        onGammaChanged: if (root.cfg_Gamma !== gamma) root.cfg_Gamma = gamma
        onEdgeBoostChanged: if (root.cfg_EdgeBoost !== edgeBoost) root.cfg_EdgeBoost = edgeBoost
        onScanlinesChanged: if (root.cfg_Scanlines !== scanlines) root.cfg_Scanlines = scanlines
        onScanlineIntensityChanged: if (root.cfg_ScanlineIntensity !== scanlineIntensity) root.cfg_ScanlineIntensity = scanlineIntensity
        onRampPresetChanged: if (root.cfg_RampPreset !== rampPreset) root.cfg_RampPreset = rampPreset
        onCustomCharsChanged: if (root.cfg_CustomChars !== customChars) root.cfg_CustomChars = customChars
        onFontFamilyChanged: if (root.cfg_FontFamily !== fontFamily) root.cfg_FontFamily = fontFamily
        onRenderQualityChanged: if (root.cfg_RenderQuality !== renderQuality) root.cfg_RenderQuality = renderQuality
        onFitModeChanged: if (root.cfg_FitMode !== fitMode) root.cfg_FitMode = fitMode
        onPlaybackRateChanged: if (root.cfg_PlaybackRate !== playbackRate) root.cfg_PlaybackRate = playbackRate
        onPausedChanged: if (root.cfg_Paused !== paused) root.cfg_Paused = paused
        onLoopPlaybackChanged: if (root.cfg_Loop !== loopPlayback) root.cfg_Loop = loopPlayback
        onVolumeChanged: if (root.cfg_Volume !== volume) root.cfg_Volume = volume
        onMutedChanged: if (root.cfg_Muted !== muted) root.cfg_Muted = muted
    }
}
