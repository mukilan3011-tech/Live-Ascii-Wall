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

    // Active generation-scoped pipeline (MediaPlayer + VideoOutput + QVideoSink)
    property var activePipeline: null
    property int pipelineCreatedCount: 0
    property int pipelineDestroyedCount: 0

    // Read-only runtime telemetry (null-safe across pipeline switches)
    readonly property bool playing: activePipeline !== null && activePipeline.player.playbackState === MediaPlayer.PlayingState
    readonly property bool stopped: explicitStopped || activePipeline === null || activePipeline.player.playbackState === MediaPlayer.StoppedState
    readonly property int positionMs: activePipeline !== null ? activePipeline.player.position : 0
    readonly property int durationMs: activePipeline !== null ? activePipeline.player.duration : 0
    readonly property string activeErrorText: internalErrorText
    readonly property string activeVideoPath: activeVideoPathStr
    readonly property int activeVideoWidth: (activePipeline !== null && activePipeline.output.sourceRect.width > 0)
        ? Math.round(activePipeline.output.sourceRect.width)
        : probedVideoW
    readonly property int activeVideoHeight: (activePipeline !== null && activePipeline.output.sourceRect.height > 0)
        ? Math.round(activePipeline.output.sourceRect.height)
        : probedVideoH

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

    property url activeVideoUrl: ""
    property string activeVideoPathStr: ""
    property int probedVideoW: 1920
    property int probedVideoH: 1080
    property string internalErrorText: ""
    property bool hasLoadedMedia: false
    property bool isSwitchingVideo: false
    property int videoSwitchSeq: 0
    property int sourceCommittedSeq: -1
    property bool mediaTransitionReady: false
    property int activeFrameSeq: -1
    property string pendingVideoUrlStr: ""
    property bool hasDecodedFrame: false
    readonly property bool hasValidFrame: activePipeline !== null
        && hasDecodedFrame
        && activeFrameSeq === videoSwitchSeq
        && mediaTransitionReady
        && activePipeline.output.sourceRect.width > 0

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

    function retirePipeline(pipe) {
        if (!pipe || pipe.retired) return
        pipe.retired = true
        if (videoSource.sourceItem === pipe.output) {
            videoSource.sourceItem = null
        }
        try {
            pipe.player.stop()
            pipe.player.videoOutput = null
            pipe.player.audioOutput = null
            pipe.player.source = ""
        } catch (e) {
            // Safe guard during teardown
        }
        pipe.destroy()
        root.pipelineDestroyedCount += 1
    }

    function spawnPipeline(seq, nextUrl) {
        const nextStr = nextUrl.toString()
        if (seq !== root.videoSwitchSeq || root.pendingVideoUrlStr !== nextStr) {
            return
        }
        const oldPipe = root.activePipeline
        root.activePipeline = null
        retirePipeline(oldPipe)

        // Create with empty targetUrl first so root.activePipeline is bound before onSourceChanged fires
        const pipe = mediaPipelineComponent.createObject(pipelineHost, {
            generation: seq,
            targetUrl: ""
        })
        if (!pipe) {
            root.isSwitchingVideo = false
            root.internalErrorText = "Failed to initialize video decoder pipeline."
            root.publishTelemetry()
            return
        }
        root.pipelineCreatedCount += 1
        if (seq !== root.videoSwitchSeq || root.pendingVideoUrlStr !== nextStr) {
            retirePipeline(pipe)
            return
        }

        root.activePipeline = pipe
        root.activeVideoUrl = nextUrl
        pipe.targetUrl = nextUrl
        root.publishTelemetry()
    }

    function invalidateFrameState() {
        videoSwitchSeq += 1
        pendingVideoUrlStr = ""
        sourceCommittedSeq = -1
        mediaTransitionReady = false
        activeFrameSeq = -1
        hasDecodedFrame = false
        decodeRetryCount = 0
        decodeRecoveryTimer.targetSeq = -1
        decodeRecoveryTimer.stop()
        const oldPipe = root.activePipeline
        root.activePipeline = null
        retirePipeline(oldPipe)
        activeVideoUrl = ""
    }

    function beginVideoSwitch(nextUrl) {
        const nextStr = nextUrl.toString()
        videoSwitchSeq += 1
        const seq = videoSwitchSeq
        pendingVideoUrlStr = nextStr
        sourceCommittedSeq = -1
        mediaTransitionReady = false
        activeFrameSeq = -1
        hasDecodedFrame = false
        isSwitchingVideo = true
        decodeRetryCount = 0
        decodeRecoveryTimer.targetSeq = -1
        decodeRecoveryTimer.stop()

        // Immediately retire the previous pipeline so no stale frame can reach the next QVideoSink
        const oldPipe = root.activePipeline
        root.activePipeline = null
        retirePipeline(oldPipe)
        activeVideoUrl = ""

        // Defer creating the new decoder so rapid A -> B -> C switches only allocate C
        Qt.callLater(function() {
            root.spawnPipeline(seq, nextUrl)
        })
    }

    function loadConfiguredVideo() {
        const raw = (videoPath || "").trim()
        if (raw.length === 0) {
            const defUrl = atlas.defaultVideoUrl
            if (defUrl.toString().length > 0) {
                const info = atlas.validateVideo(defUrl.toString())
                if (info.valid) {
                    if (pendingVideoUrlStr !== defUrl.toString() || activePipeline === null || internalErrorText.length > 0) {
                        beginVideoSwitch(defUrl)
                    }
                    activeVideoPathStr = info.path
                    probedVideoW = info.width
                    probedVideoH = info.height
                    internalErrorText = ""
                    publishTelemetry()
                    return
                }
            }
            invalidateFrameState()
            activeVideoPathStr = ""
            isSwitchingVideo = false
            internalErrorText = "Default video asset not found."
            publishTelemetry()
            return
        }

        const check = atlas.validateVideo(raw)
        if (check.valid) {
            if (pendingVideoUrlStr !== check.url.toString() || activePipeline === null) {
                beginVideoSwitch(check.url)
            }
            activeVideoPathStr = check.path
            probedVideoW = check.width
            probedVideoH = check.height
            internalErrorText = ""
            explicitStopped = false
        } else {
            const keepPlaying = activePipeline !== null
                && !activePipeline.retired
                && activeVideoPathStr.length > 0
                && hasValidFrame
            if (!keepPlaying) {
                invalidateFrameState()
                activeVideoPathStr = ""
            }
            isSwitchingVideo = false
            internalErrorText = (check.error || "Unsupported video file.") + " Select another video in Settings."
            console.warn("org.ascii.luffy invalid video:", internalErrorText)
        }
        publishTelemetry()
    }

    function publishTelemetry() {
        if (!bridgeHost) return
        const p = activePipeline ? activePipeline.player : null
        const o = activePipeline ? activePipeline.output : null
        AsciiBridge.reportTelemetry(
            p !== null && p.playbackState === MediaPlayer.PlayingState,
            (p !== null && p.playbackState === MediaPlayer.PausedState) || livePaused,
            explicitStopped || p === null || p.playbackState === MediaPlayer.StoppedState,
            p !== null ? p.position : 0,
            p !== null ? p.duration : 0,
            liveVolume,
            liveMuted,
            liveLoop,
            activeVideoPathStr,
            (o !== null && o.sourceRect.width > 0) ? Math.round(o.sourceRect.width) : probedVideoW,
            (o !== null && o.sourceRect.height > 0) ? Math.round(o.sourceRect.height) : probedVideoH,
            internalErrorText
        )
    }

    onVideoPathChanged: loadConfiguredVideo()

    onLivePausedChanged: {
        if (!activePipeline) {
            publishTelemetry()
            return
        }
        if (livePaused) {
            activePipeline.player.pause()
        } else if (!explicitStopped && activeVideoUrl.toString().length > 0) {
            activePipeline.player.play()
        }
        publishTelemetry()
    }

    // Pure black background base so no frame gap or startup transparency ever flickers
    Rectangle {
        id: blackBackdrop
        objectName: "blackBackdrop"
        anchors.fill: parent
        color: "#000000"
        z: 0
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
        property int targetSeq: -1
        interval: 1500
        repeat: false
        onTriggered: {
            if (targetSeq !== root.videoSwitchSeq || !root.activePipeline || root.activePipeline.retired) {
                return
            }
            if (!root.livePaused && !root.explicitStopped && root.activeVideoUrl.toString().length > 0) {
                root.activePipeline.player.stop()
                root.activePipeline.player.play()
            }
        }
    }

    // Container holding the single live generation-scoped pipeline.
    // Must stay visible: true so Qt Quick syncs and renders pipeVideoOut into ShaderEffectSource;
    // z: -1 keeps it behind blackBackdrop (z: 0) so raw video is never exposed before hideSource applies.
    Item {
        id: pipelineHost
        objectName: "pipelineHost"
        width: root.fboSize.width
        height: root.fboSize.height
        visible: true
        opacity: 1.0
        z: -1
    }

    Component {
        id: mediaPipelineComponent

        Item {
            id: pipe
            width: root.fboSize.width
            height: root.fboSize.height

            property int generation: -1
            property url targetUrl: ""
            property bool retired: false
            property alias player: pipePlayer
            property alias output: pipeVideoOut
            readonly property bool isCurrent: !retired && generation === root.videoSwitchSeq && root.activePipeline === pipe

            MediaPlayer {
                id: pipePlayer
                source: pipe.targetUrl
                loops: root.liveLoop ? MediaPlayer.Infinite : 1
                playbackRate: root.effPlaybackRate
                audioOutput: pipe.retired ? null : audioOut
                videoOutput: pipe.retired ? null : pipeVideoOut

                onSourceChanged: {
                    if (!pipe.isCurrent) return
                    const curSrc = source.toString()
                    if (curSrc.length > 0 && curSrc === pipe.targetUrl.toString()) {
                        root.sourceCommittedSeq = pipe.generation
                        root.mediaTransitionReady = false
                        if (!root.livePaused && !root.explicitStopped) {
                            play()
                        }
                    } else {
                        root.sourceCommittedSeq = -1
                        root.mediaTransitionReady = false
                    }
                    root.publishTelemetry()
                }
                onPlaybackStateChanged: {
                    if (!pipe.isCurrent) return
                    if (playbackState === MediaPlayer.PlayingState) {
                        root.decodeRetryCount = 0
                        root.hasLoadedMedia = true
                        root.internalErrorText = ""
                    }
                    root.publishTelemetry()
                }
                onDurationChanged: {
                    if (!pipe.isCurrent) return
                    root.publishTelemetry()
                }
                onMediaStatusChanged: {
                    if (!pipe.isCurrent) return
                    if (mediaStatus === MediaPlayer.EndOfMedia) {
                        if (root.liveLoop && !root.explicitStopped && !root.livePaused) {
                            position = 0
                            play()
                        }
                    } else if (mediaStatus === MediaPlayer.LoadedMedia || mediaStatus === MediaPlayer.BufferedMedia) {
                        if (root.sourceCommittedSeq === pipe.generation) {
                            root.mediaTransitionReady = true
                        }
                        if (!root.livePaused && !root.explicitStopped && playbackState !== MediaPlayer.PlayingState) {
                            root.hasLoadedMedia = true
                            play()
                        }
                    } else if (mediaStatus === MediaPlayer.NoMedia || mediaStatus === MediaPlayer.InvalidMedia) {
                        root.mediaTransitionReady = false
                        if (mediaStatus === MediaPlayer.InvalidMedia) {
                            root.hasDecodedFrame = false
                            root.activeFrameSeq = -1
                            root.isSwitchingVideo = false
                        }
                    }
                    root.publishTelemetry()
                }
                onErrorOccurred: function(error, errorString) {
                    if (!pipe.isCurrent) return
                    root.isSwitchingVideo = false
                    root.mediaTransitionReady = false
                    root.hasDecodedFrame = false
                    root.activeFrameSeq = -1
                    root.internalErrorText = errorString || ("Media error (" + error + ")")
                    console.warn("org.ascii.luffy MediaPlayer error:", error, errorString)
                    if (!root.livePaused && !root.explicitStopped && root.decodeRetryCount < 3
                        && root.activeVideoUrl.toString().length > 0) {
                        root.decodeRetryCount += 1
                        decodeRecoveryTimer.targetSeq = pipe.generation
                        decodeRecoveryTimer.restart()
                    }
                    root.publishTelemetry()
                }
            }

            VideoOutput {
                id: pipeVideoOut
                width: root.fboSize.width
                height: root.fboSize.height
                fillMode: VideoOutput.Stretch
                onSourceRectChanged: {
                    if (pipe.isCurrent) {
                        root.publishTelemetry()
                    }
                }
                Component.onCompleted: {
                    // KeepLastFrame (1) introduced in Qt 6.8; set dynamically for Qt 6.4+ compatibility
                    if ("endOfStreamPolicy" in pipeVideoOut) {
                        pipeVideoOut["endOfStreamPolicy"] = 1
                    }
                }
            }

            // Physically isolated QVideoSink belonging exclusively to this generation
            Connections {
                target: pipeVideoOut.videoSink
                function onVideoFrameChanged(frame) {
                    if (!pipe.isCurrent) return
                    const sinkSize = pipeVideoOut.videoSink ? pipeVideoOut.videoSink.videoSize : Qt.size(0, 0)
                    if (sinkSize.width <= 0 || sinkSize.height <= 0) {
                        return
                    }
                    if (root.sourceCommittedSeq !== pipe.generation || !root.mediaTransitionReady) {
                        return
                    }
                    if (pipePlayer.mediaStatus !== MediaPlayer.LoadedMedia
                        && pipePlayer.mediaStatus !== MediaPlayer.BufferedMedia) {
                        return
                    }
                    if (videoSource.sourceItem !== pipeVideoOut) {
                        videoSource.sourceItem = pipeVideoOut
                    }
                    root.activeFrameSeq = pipe.generation
                    root.hasDecodedFrame = true
                    root.isSwitchingVideo = false
                }
            }
        }
    }

    Timer {
        interval: 250
        repeat: true
        running: root.bridgeHost && root.playing
        onTriggered: {
            if (root.activePipeline) {
                AsciiBridge.reportPosition(root.activePipeline.player.position, root.activePipeline.player.duration)
            }
        }
    }

    Connections {
        target: AsciiBridge
        enabled: root.bridgeHost
        function onPlayRequested() {
            root.explicitStopped = false
            root.livePaused = false
            if (root.activePipeline) {
                root.activePipeline.player.play()
            }
            root.publishTelemetry()
        }
        function onPauseRequested() {
            root.livePaused = true
            if (root.activePipeline) {
                root.activePipeline.player.pause()
            }
            root.publishTelemetry()
        }
        function onTogglePlayPauseRequested() {
            if (!root.activePipeline) return
            if (root.activePipeline.player.playbackState === MediaPlayer.PlayingState) {
                root.livePaused = true
                root.activePipeline.player.pause()
            } else {
                root.explicitStopped = false
                root.livePaused = false
                root.activePipeline.player.play()
            }
            root.publishTelemetry()
        }
        function onStopRequested() {
            root.explicitStopped = true
            root.livePaused = true
            if (root.activePipeline) {
                root.activePipeline.player.pause()
            }
            root.publishTelemetry()
        }
        function onSeekRequested(posMs) {
            if (!root.activePipeline) return
            const p = root.activePipeline.player
            if (p.seekable) {
                p.position = Math.max(0, Math.min(posMs, p.duration > 0 ? p.duration : posMs))
            }
            AsciiBridge.reportPosition(p.position, p.duration)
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

    ShaderEffectSource {
        id: videoSource
        objectName: "videoSource"
        sourceItem: null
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
        objectName: "asciiShader"
        anchors.fill: parent
        z: 1
        visible: root.hasValidFrame && ((root.livePaused || root.explicitStopped) || atlasImg.status === Image.Ready)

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
            root.activeVideoWidth,
            root.activeVideoHeight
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
        publishTelemetry()
    }

    Component.onDestruction: {
        const oldPipe = root.activePipeline
        root.activePipeline = null
        retirePipeline(oldPipe)
        if (bridgeHost) {
            AsciiBridge.unregisterHost()
        }
    }
}
