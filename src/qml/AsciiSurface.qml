import QtQuick
import QtQuick.Window
import QtMultimedia
import org.ascii.luffy 1.0

Item {
    id: root

    // Configurable visual and playback properties
    property string videoPath: ""
    property int charSize: 9
    property real density: 1.0
    property real contrast: 1.15
    property real brightness: 0.0
    property real gamma: 1.0
    property real edgeBoost: 0.45
    property bool scanlines: false
    property real scanlineIntensity: 0.25
    property string rampPreset: "anime"
    property string customChars: " .:-=+*#%@"
    property string fontFamily: "Hack"
    property int renderQuality: 2
    property int fitMode: 0
    property real playbackRate: 1.0
    property bool paused: false
    property bool loopPlayback: true
    property real volume: 0.7
    property bool muted: true

    // Host integration options
    property bool bridgeHost: true
    property bool syncBridgeConfig: false
    property real devicePixelRatioOverride: 0.0

    // Read-only runtime telemetry
    readonly property bool playing: mediaPlayer.playbackState === MediaPlayer.PlayingState
    readonly property bool stopped: explicitStopped || mediaPlayer.playbackState === MediaPlayer.StoppedState
    readonly property int positionMs: mediaPlayer.position
    readonly property int durationMs: mediaPlayer.duration
    readonly property string activeErrorText: internalErrorText
    readonly property string activeVideoPath: activeVideoPathStr
    readonly property int activeVideoWidth: videoOut.sourceRect.width > 0 ? Math.round(videoOut.sourceRect.width) : probedVideoW
    readonly property int activeVideoHeight: videoOut.sourceRect.height > 0 ? Math.round(videoOut.sourceRect.height) : probedVideoH

    // Clamped internal values
    readonly property int effCharSize: Math.max(5, Math.min(28, Number(charSize || 9)))
    readonly property real effDensity: Math.max(0.3, Math.min(2.2, Number(density)))
    readonly property real effContrast: Math.max(0.4, Math.min(3.0, Number(contrast)))
    readonly property real effBrightness: Math.max(-0.6, Math.min(0.6, Number(brightness)))
    readonly property real effGamma: Math.max(0.35, Math.min(2.5, Number(gamma)))
    readonly property real effEdgeBoost: Math.max(0.0, Math.min(1.0, Number(edgeBoost)))
    readonly property real effScanlineIntensity: Math.max(0.0, Math.min(0.85, Number(scanlineIntensity)))
    readonly property int effRenderQuality: Math.max(0, Math.min(3, Number(renderQuality)))
    readonly property int effFitMode: Math.max(0, Math.min(1, Number(fitMode)))
    readonly property real effPlaybackRate: Math.max(0.25, Math.min(2.0, Number(playbackRate)))

    // Live runtime playback state (synced with config + AsciiBridge commands)
    property bool livePaused: Boolean(paused)
    property bool explicitStopped: false
    property bool liveLoop: Boolean(loopPlayback)
    property real liveVolume: Math.max(0.0, Math.min(1.0, Number(volume)))
    property bool liveMuted: Boolean(muted)

    property url activeVideoUrl: atlas.defaultVideoUrl
    property string activeVideoPathStr: ""
    property int probedVideoW: 1920
    property int probedVideoH: 1080
    property string internalErrorText: ""

    onPausedChanged: livePaused = Boolean(paused)
    onLoopPlaybackChanged: liveLoop = Boolean(loopPlayback)
    onVolumeChanged: liveVolume = Math.max(0.0, Math.min(1.0, Number(volume)))
    onMutedChanged: liveMuted = Boolean(muted)

    readonly property size fboSize: {
        switch (effRenderQuality) {
        case 0: return Qt.size(640, 360)
        case 1: return Qt.size(960, 540)
        case 3: return Qt.size(1920, 1080)
        default: return Qt.size(1280, 720)
        }
    }

    function applyConfigMap(cfg) {
        if (!cfg) return
        if (cfg.VideoPath !== undefined) videoPath = String(cfg.VideoPath)
        if (cfg.CharSize !== undefined) charSize = Number(cfg.CharSize)
        if (cfg.Density !== undefined) density = Number(cfg.Density)
        if (cfg.Contrast !== undefined) contrast = Number(cfg.Contrast)
        if (cfg.Brightness !== undefined) brightness = Number(cfg.Brightness)
        if (cfg.Gamma !== undefined) gamma = Number(cfg.Gamma)
        if (cfg.EdgeBoost !== undefined) edgeBoost = Number(cfg.EdgeBoost)
        if (cfg.Scanlines !== undefined) scanlines = (cfg.Scanlines === true || cfg.Scanlines === "true")
        if (cfg.ScanlineIntensity !== undefined) scanlineIntensity = Number(cfg.ScanlineIntensity)
        if (cfg.RampPreset !== undefined && String(cfg.RampPreset).length > 0) rampPreset = String(cfg.RampPreset)
        if (cfg.CustomChars !== undefined && String(cfg.CustomChars).length > 0) customChars = String(cfg.CustomChars)
        if (cfg.FontFamily !== undefined && String(cfg.FontFamily).length > 0) fontFamily = String(cfg.FontFamily)
        if (cfg.RenderQuality !== undefined) renderQuality = Number(cfg.RenderQuality)
        if (cfg.FitMode !== undefined) fitMode = Number(cfg.FitMode)
        if (cfg.PlaybackRate !== undefined) playbackRate = Number(cfg.PlaybackRate)
        if (cfg.Paused !== undefined) paused = (cfg.Paused === true || cfg.Paused === "true")
        if (cfg.Loop !== undefined) loopPlayback = (cfg.Loop === true || cfg.Loop === "true")
        if (cfg.Volume !== undefined) volume = Number(cfg.Volume)
        if (cfg.Muted !== undefined) muted = (cfg.Muted === true || cfg.Muted === "true")
    }

    function loadConfiguredVideo() {
        const raw = (videoPath || "").trim()
        if (raw.length === 0) {
            const defUrl = atlas.defaultVideoUrl
            if (defUrl.toString().length > 0) {
                const info = atlas.validateVideo(defUrl.toString())
                if (info.valid) {
                    activeVideoUrl = defUrl
                    activeVideoPathStr = info.path
                    probedVideoW = info.width
                    probedVideoH = info.height
                    internalErrorText = ""
                    publishTelemetry()
                    return
                }
            }
            internalErrorText = "Default video asset not found."
            publishTelemetry()
            return
        }

        const check = atlas.validateVideo(raw)
        if (check.valid) {
            activeVideoUrl = check.url
            activeVideoPathStr = check.path
            probedVideoW = check.width
            probedVideoH = check.height
            internalErrorText = ""
            explicitStopped = false
        } else {
            internalErrorText = check.error || "Unsupported video file."
            console.warn("org.ascii.luffy invalid video:", internalErrorText)
        }
        publishTelemetry()
    }

    function publishTelemetry() {
        if (!bridgeHost) return
        AsciiBridge.reportTelemetry(
            mediaPlayer.playbackState === MediaPlayer.PlayingState,
            mediaPlayer.playbackState === MediaPlayer.PausedState || livePaused,
            explicitStopped || mediaPlayer.playbackState === MediaPlayer.StoppedState,
            mediaPlayer.position,
            mediaPlayer.duration,
            liveVolume,
            liveMuted,
            liveLoop,
            activeVideoPathStr,
            videoOut.sourceRect.width > 0 ? Math.round(videoOut.sourceRect.width) : probedVideoW,
            videoOut.sourceRect.height > 0 ? Math.round(videoOut.sourceRect.height) : probedVideoH,
            internalErrorText
        )
    }

    onVideoPathChanged: loadConfiguredVideo()

    onLivePausedChanged: {
        if (livePaused) {
            mediaPlayer.pause()
        } else if (!explicitStopped && activeVideoUrl.toString().length > 0) {
            mediaPlayer.play()
        }
        publishTelemetry()
    }

    // Pure black background base so no frame gap or startup transparency ever flickers
    Rectangle {
        anchors.fill: parent
        color: "#000000"
    }

    AsciiAtlas {
        id: atlas
        fontFamily: root.fontFamily || "Hack"
        rampPreset: root.rampPreset || "anime"
        customChars: root.customChars || " .:-=+*#%@"
    }

    AudioOutput {
        id: audioOut
        volume: root.liveVolume
        muted: root.liveMuted
    }

    property int decodeRetryCount: 0

    Timer {
        id: decodeRecoveryTimer
        interval: 1500
        repeat: false
        onTriggered: {
            if (!root.livePaused && !root.explicitStopped && root.activeVideoUrl.toString().length > 0) {
                mediaPlayer.stop()
                mediaPlayer.play()
            }
        }
    }

    MediaPlayer {
        id: mediaPlayer
        source: root.activeVideoUrl
        loops: root.liveLoop ? MediaPlayer.Infinite : 1
        playbackRate: root.effPlaybackRate
        audioOutput: audioOut
        videoOutput: videoOut

        onSourceChanged: {
            root.decodeRetryCount = 0
            decodeRecoveryTimer.stop()
            if (!root.livePaused && !root.explicitStopped && source.toString().length > 0) {
                play()
            }
            root.publishTelemetry()
        }
        onPlaybackStateChanged: {
            if (playbackState === MediaPlayer.PlayingState) {
                root.decodeRetryCount = 0
                root.internalErrorText = ""
            }
            root.publishTelemetry()
        }
        onDurationChanged: root.publishTelemetry()
        onMediaStatusChanged: {
            if (mediaStatus === MediaPlayer.EndOfMedia) {
                if (root.liveLoop && !root.explicitStopped && !root.livePaused) {
                    position = 0
                    play()
                }
            } else if ((mediaStatus === MediaPlayer.LoadedMedia || mediaStatus === MediaPlayer.BufferedMedia)
                && !root.livePaused && !root.explicitStopped
                && playbackState !== MediaPlayer.PlayingState) {
                play()
            }
            root.publishTelemetry()
        }
        onErrorOccurred: function(error, errorString) {
            root.internalErrorText = errorString || ("Media error (" + error + ")")
            console.warn("org.ascii.luffy MediaPlayer error:", error, errorString)
            if (!root.livePaused && !root.explicitStopped && root.decodeRetryCount < 3
                && root.activeVideoUrl.toString().length > 0) {
                root.decodeRetryCount += 1
                decodeRecoveryTimer.restart()
            }
            root.publishTelemetry()
        }
    }

    Timer {
        interval: 250
        repeat: true
        running: root.bridgeHost && mediaPlayer.playbackState === MediaPlayer.PlayingState
        onTriggered: AsciiBridge.reportPosition(mediaPlayer.position, mediaPlayer.duration)
    }

    Connections {
        target: AsciiBridge
        enabled: root.bridgeHost
        function onPlayRequested() {
            root.explicitStopped = false
            root.livePaused = false
            if (mediaPlayer.source.toString().length > 0) {
                mediaPlayer.play()
            }
            root.publishTelemetry()
        }
        function onPauseRequested() {
            root.livePaused = true
            mediaPlayer.pause()
            root.publishTelemetry()
        }
        function onTogglePlayPauseRequested() {
            if (mediaPlayer.playbackState === MediaPlayer.PlayingState) {
                root.livePaused = true
                mediaPlayer.pause()
            } else {
                root.explicitStopped = false
                root.livePaused = false
                mediaPlayer.play()
            }
            root.publishTelemetry()
        }
        function onStopRequested() {
            root.explicitStopped = true
            root.livePaused = true
            mediaPlayer.pause()
            root.publishTelemetry()
        }
        function onSeekRequested(posMs) {
            if (mediaPlayer.seekable) {
                mediaPlayer.position = Math.max(0, Math.min(posMs, mediaPlayer.duration > 0 ? mediaPlayer.duration : posMs))
            }
            AsciiBridge.reportPosition(mediaPlayer.position, mediaPlayer.duration)
        }
        function onVolumeRequested(vol) {
            root.liveVolume = Math.max(0.0, Math.min(1.0, vol))
            root.publishTelemetry()
        }
        function onMutedRequested(m) {
            root.liveMuted = Boolean(m)
            root.publishTelemetry()
        }
        function onLoopRequested(l) {
            root.liveLoop = Boolean(l)
            root.publishTelemetry()
        }
        function onConfigChanged() {
            if (root.syncBridgeConfig) {
                root.applyConfigMap(AsciiBridge.loadConfig())
            }
        }
    }

    // Decoded video surface rendered offscreen into FBO (resolution driven by RenderQuality)
    VideoOutput {
        id: videoOut
        width: root.fboSize.width
        height: root.fboSize.height
        fillMode: VideoOutput.Stretch
        onSourceRectChanged: root.publishTelemetry()
        Component.onCompleted: {
            // KeepLastFrame (1) introduced in Qt 6.8; set dynamically for Qt 6.4+ compatibility
            if ("endOfStreamPolicy" in videoOut) {
                videoOut["endOfStreamPolicy"] = 1
            }
        }
    }

    ShaderEffectSource {
        id: videoSource
        sourceItem: videoOut
        live: true
        hideSource: true
        smooth: true
        textureSize: root.fboSize
    }

    Image {
        id: atlasImg
        source: atlas.atlasUrl
        visible: false
        smooth: true
        mipmap: false
        cache: false
    }

    ShaderEffect {
        id: asciiShader
        anchors.fill: parent
        visible: videoOut.sourceRect.width > 0 && ((root.livePaused || root.explicitStopped) || atlasImg.status === Image.Ready)

        property var uVideo: videoSource
        property var uAtlas: atlasImg

        readonly property real dpr: root.devicePixelRatioOverride > 0
            ? root.devicePixelRatioOverride
            : ((Screen.devicePixelRatio && Screen.devicePixelRatio > 0) ? Screen.devicePixelRatio : 1.0)
        readonly property real physW: Math.max(1, Math.round(width * dpr))
        readonly property real physH: Math.max(1, Math.round(height * dpr))
        readonly property real cellW: Math.max(4, root.effCharSize * dpr)
        readonly property real cellH: Math.max(6, Math.round(cellW * atlas.cellAspect))

        property vector4d uScreenAndVideo: Qt.vector4d(
            physW,
            physH,
            videoOut.sourceRect.width > 0 ? videoOut.sourceRect.width : root.probedVideoW,
            videoOut.sourceRect.height > 0 ? videoOut.sourceRect.height : root.probedVideoH
        )
        property vector4d uCellAndAtlas: Qt.vector4d(
            cellW,
            cellH,
            Math.max(2, atlas.glyphCount),
            root.effEdgeBoost
        )
        property vector4d uToneAndCrt: Qt.vector4d(
            root.effDensity,
            root.effContrast,
            root.effBrightness,
            root.scanlines ? root.effScanlineIntensity : 0.0
        )
        property vector4d uColorAndQuality: Qt.vector4d(
            root.effGamma,
            root.effFitMode,
            root.effRenderQuality,
            (root.livePaused || root.explicitStopped) ? 1.0 : 0.0
        )

        fragmentShader: Qt.resolvedUrl("../shaders/ascii.frag.qsb")
    }

    Component.onCompleted: {
        if (bridgeHost) {
            if (!AsciiBridge.registerHost(true) && AsciiBridge.dbusError.length > 0) {
                console.warn("org.ascii.luffy D-Bus host registration failed:", AsciiBridge.dbusError)
            }
        }
        if (syncBridgeConfig) {
            applyConfigMap(AsciiBridge.loadConfig())
        }
        loadConfiguredVideo()
        if (!livePaused && activeVideoUrl.toString().length > 0) {
            mediaPlayer.play()
        }
        publishTelemetry()
    }

    Component.onDestruction: {
        if (bridgeHost) {
            AsciiBridge.unregisterHost()
        }
    }
}
