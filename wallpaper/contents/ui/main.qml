import QtQuick
import QtQuick.Window
import QtMultimedia
import org.kde.plasma.plasmoid
import org.ascii.luffy 1.0

WallpaperItem {
    id: root

    accentColor: "#000000"

    readonly property string configuredVideoPath: root.configuration.VideoPath || ""
    readonly property int charSize: Math.max(5, Math.min(28, Number(root.configuration.CharSize || 9)))
    readonly property real density: Math.max(0.3, Math.min(2.2, Number(root.configuration.Density !== undefined ? root.configuration.Density : 1.0)))
    readonly property real contrast: Math.max(0.4, Math.min(3.0, Number(root.configuration.Contrast !== undefined ? root.configuration.Contrast : 1.15)))
    readonly property real brightness: Math.max(-0.6, Math.min(0.6, Number(root.configuration.Brightness !== undefined ? root.configuration.Brightness : 0.0)))
    readonly property real gamma: Math.max(0.35, Math.min(2.5, Number(root.configuration.Gamma !== undefined ? root.configuration.Gamma : 1.0)))
    readonly property real edgeBoost: Math.max(0.0, Math.min(1.0, Number(root.configuration.EdgeBoost !== undefined ? root.configuration.EdgeBoost : 0.45)))
    readonly property bool scanlines: Boolean(root.configuration.Scanlines)
    readonly property real scanlineIntensity: Math.max(0.0, Math.min(0.85, Number(root.configuration.ScanlineIntensity !== undefined ? root.configuration.ScanlineIntensity : 0.25)))
    readonly property int renderQuality: Math.max(0, Math.min(3, Number(root.configuration.RenderQuality !== undefined ? root.configuration.RenderQuality : 2)))
    readonly property int fitMode: Math.max(0, Math.min(1, Number(root.configuration.FitMode !== undefined ? root.configuration.FitMode : 0)))
    readonly property real playbackRate: Math.max(0.25, Math.min(2.0, Number(root.configuration.PlaybackRate !== undefined ? root.configuration.PlaybackRate : 1.0)))

    // Live runtime playback state (synced with config + live AsciiBridge commands)
    readonly property bool cfgPaused: Boolean(root.configuration.Paused)
    readonly property bool cfgLoop: root.configuration.Loop !== undefined ? Boolean(root.configuration.Loop) : true
    readonly property real cfgVolume: Math.max(0.0, Math.min(1.0, Number(root.configuration.Volume !== undefined ? root.configuration.Volume : 0.7)))
    readonly property bool cfgMuted: root.configuration.Muted !== undefined ? Boolean(root.configuration.Muted) : true

    property bool livePaused: cfgPaused
    property bool explicitStopped: false
    property bool liveLoop: cfgLoop
    property real liveVolume: cfgVolume
    property bool liveMuted: cfgMuted

    onCfgPausedChanged: livePaused = cfgPaused
    onCfgLoopChanged: liveLoop = cfgLoop
    onCfgVolumeChanged: liveVolume = cfgVolume
    onCfgMutedChanged: liveMuted = cfgMuted

    property url activeVideoUrl: atlas.defaultVideoUrl
    property string activeVideoPathStr: ""
    property int probedVideoW: 1920
    property int probedVideoH: 1080
    property string activeErrorText: ""

    readonly property size fboSize: {
        switch (renderQuality) {
        case 0: return Qt.size(640, 360)
        case 1: return Qt.size(960, 540)
        case 3: return Qt.size(1920, 1080)
        default: return Qt.size(1280, 720)
        }
    }

    function loadConfiguredVideo() {
        const raw = configuredVideoPath.trim()
        if (raw.length === 0) {
            const defUrl = atlas.defaultVideoUrl
            if (defUrl.toString().length > 0) {
                const info = atlas.validateVideo(defUrl.toString())
                if (info.valid) {
                    activeVideoUrl = defUrl
                    activeVideoPathStr = info.path
                    probedVideoW = info.width
                    probedVideoH = info.height
                    activeErrorText = ""
                    return
                }
            }
            activeErrorText = "Default video asset not found."
            return
        }

        const check = atlas.validateVideo(raw)
        if (check.valid) {
            activeVideoUrl = check.url
            activeVideoPathStr = check.path
            probedVideoW = check.width
            probedVideoH = check.height
            activeErrorText = ""
            explicitStopped = false
        } else {
            activeErrorText = check.error || "Unsupported video file."
            console.warn("org.ascii.luffy invalid video:", activeErrorText)
        }
        publishTelemetry()
    }

    function publishTelemetry() {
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
            activeErrorText
        )
    }

    onConfiguredVideoPathChanged: loadConfiguredVideo()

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
        fontFamily: root.configuration.FontFamily || "Hack"
        rampPreset: root.configuration.RampPreset || "anime"
        customChars: root.configuration.CustomChars || " .:-=+*#%@"
    }

    AudioOutput {
        id: audioOut
        volume: root.liveVolume
        muted: root.liveMuted
    }

    MediaPlayer {
        id: mediaPlayer
        source: root.activeVideoUrl
        loops: root.liveLoop ? MediaPlayer.Infinite : 1
        playbackRate: root.playbackRate
        audioOutput: audioOut
        videoOutput: videoOut

        onSourceChanged: {
            if (!root.livePaused && !root.explicitStopped && source.toString().length > 0) {
                play()
            }
            root.publishTelemetry()
        }
        onPlaybackStateChanged: root.publishTelemetry()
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
            root.activeErrorText = errorString || ("Media error (" + error + ")")
            console.warn("org.ascii.luffy MediaPlayer error:", error, errorString)
            root.publishTelemetry()
        }
    }

    Timer {
        interval: 250
        repeat: true
        running: mediaPlayer.playbackState === MediaPlayer.PlayingState
        onTriggered: AsciiBridge.reportPosition(mediaPlayer.position, mediaPlayer.duration)
    }

    Connections {
        target: AsciiBridge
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
    }

    // Decoded video surface rendered offscreen into FBO (resolution driven by RenderQuality)
    VideoOutput {
        id: videoOut
        width: root.fboSize.width
        height: root.fboSize.height
        fillMode: VideoOutput.Stretch
        endOfStreamPolicy: VideoOutput.KeepLastFrame
        onSourceRectChanged: root.publishTelemetry()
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

        readonly property real dpr: (Screen.devicePixelRatio && Screen.devicePixelRatio > 0) ? Screen.devicePixelRatio : 1.0
        readonly property real physW: Math.max(1, Math.round(width * dpr))
        readonly property real physH: Math.max(1, Math.round(height * dpr))
        readonly property real cellW: Math.max(4, root.charSize * dpr)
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
            root.edgeBoost
        )
        property vector4d uToneAndCrt: Qt.vector4d(
            root.density,
            root.contrast,
            root.brightness,
            root.scanlines ? root.scanlineIntensity : 0.0
        )
        property vector4d uColorAndQuality: Qt.vector4d(
            root.gamma,
            root.fitMode,
            root.renderQuality,
            (root.livePaused || root.explicitStopped) ? 1.0 : 0.0
        )

        fragmentShader: Qt.resolvedUrl("../shaders/ascii.frag.qsb")
    }

    Component.onCompleted: {
        root.loading = false
        AsciiBridge.registerHost(true)
        loadConfiguredVideo()
        if (!root.livePaused && root.activeVideoUrl.toString().length > 0) {
            mediaPlayer.play()
        }
        publishTelemetry()
    }
}
