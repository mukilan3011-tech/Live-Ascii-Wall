import QtQuick
import QtQuick.Window
import QtMultimedia
import org.ascii.wallpaper 1.0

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
    property bool transitionsAllowed: false
    property bool transitionsEnabled: true
    property int transitionDurationMs: 1500
    property string transitionMode: "shuffle"
    property int transitionSelectedId: 0
    property real transitionIntensity: 1.0
    property string transitionEasing: "InOutCubic"
    property int transitionQuality: 1
    property string transitionDisabledIds: ""
    property bool transitionOnStartup: true
    property bool transitionOnManual: true
    property string transitionRepeatPolicy: "avoid_previous"
    property string transitionDirection: "forward"
    property int transitionDelayMs: 0
    property real transitionSpeed: 1.0
    property real transitionStrength: 1.0
    property real transitionBackgroundFade: 0.0
    property real transitionEdgeSoftness: 0.5
    property real transitionNoiseIntensity: 1.0
    property real transitionDistortion: 1.0
    property real transitionZoomIntensity: 1.0
    property real transitionMovementIntensity: 1.0
    property real transitionColorBlend: 1.0
    property real transitionParticleDensity: 1.0
    property real transitionWaveFrequency: 1.0
    property string transitionQualityMode: "manual"
    property bool transitionRestrictExpensive: false
    property string applyReason: ""
    property int applySeq: 0

    // Transition runtime state (active only on desktop surfaces when manually applied)
    property bool startupComplete: false
    property int lastHandledApplySeq: 0
    property string transitionPhase: "idle" // "idle" | "capturing_old" | "preparing_new" | "capturing_new" | "animating"
    property int activeTransitionId: -1
    property bool activeTransitionReverse: false
    property string lastTransitionName: ""
    property real transitionProgress: 0.0
    property real transitionSeed: 0.0
    property int transitionCount: 0
    property string committedVideoPath: ""
    property var committedPlaybackSnapshot: ({})
    property url pendingTransitionUrl: ""
    property bool oldCaptureReady: false
    property bool newCaptureReady: false
    // Test-only opt-in for headless software backends where ShaderEffectSource never renders RHI textures
    property bool allowSoftwareCaptureFallbackForTesting: false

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
    property bool surfaceDestroyed: false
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
        if (cfg.TransitionsEnabled !== undefined) transitionsEnabled = (cfg.TransitionsEnabled === true || cfg.TransitionsEnabled === "true")
        if (cfg.TransitionDurationMs !== undefined) transitionDurationMs = Number(cfg.TransitionDurationMs)
        if (cfg.TransitionMode !== undefined && String(cfg.TransitionMode).length > 0) transitionMode = String(cfg.TransitionMode)
        if (cfg.TransitionSelectedId !== undefined) transitionSelectedId = Number(cfg.TransitionSelectedId)
        if (cfg.TransitionIntensity !== undefined) transitionIntensity = Number(cfg.TransitionIntensity)
        if (cfg.TransitionEasing !== undefined && String(cfg.TransitionEasing).length > 0) transitionEasing = String(cfg.TransitionEasing)
        if (cfg.TransitionQuality !== undefined) transitionQuality = Number(cfg.TransitionQuality)
        if (cfg.TransitionDisabledIds !== undefined) transitionDisabledIds = String(cfg.TransitionDisabledIds)
        if (cfg.TransitionOnStartup !== undefined) transitionOnStartup = (cfg.TransitionOnStartup === true || cfg.TransitionOnStartup === "true")
        if (cfg.TransitionOnManual !== undefined) transitionOnManual = (cfg.TransitionOnManual === true || cfg.TransitionOnManual === "true")
        if (cfg.TransitionRepeatPolicy !== undefined && String(cfg.TransitionRepeatPolicy).length > 0) transitionRepeatPolicy = String(cfg.TransitionRepeatPolicy)
        if (cfg.TransitionDirection !== undefined && String(cfg.TransitionDirection).length > 0) transitionDirection = String(cfg.TransitionDirection)
        if (cfg.TransitionDelayMs !== undefined) transitionDelayMs = Number(cfg.TransitionDelayMs)
        if (cfg.TransitionSpeed !== undefined) transitionSpeed = Number(cfg.TransitionSpeed)
        if (cfg.TransitionStrength !== undefined) transitionStrength = Number(cfg.TransitionStrength)
        if (cfg.TransitionBackgroundFade !== undefined) transitionBackgroundFade = Number(cfg.TransitionBackgroundFade)
        if (cfg.TransitionEdgeSoftness !== undefined) transitionEdgeSoftness = Number(cfg.TransitionEdgeSoftness)
        if (cfg.TransitionNoiseIntensity !== undefined) transitionNoiseIntensity = Number(cfg.TransitionNoiseIntensity)
        if (cfg.TransitionDistortion !== undefined) transitionDistortion = Number(cfg.TransitionDistortion)
        if (cfg.TransitionZoomIntensity !== undefined) transitionZoomIntensity = Number(cfg.TransitionZoomIntensity)
        if (cfg.TransitionMovementIntensity !== undefined) transitionMovementIntensity = Number(cfg.TransitionMovementIntensity)
        if (cfg.TransitionColorBlend !== undefined) transitionColorBlend = Number(cfg.TransitionColorBlend)
        if (cfg.TransitionParticleDensity !== undefined) transitionParticleDensity = Number(cfg.TransitionParticleDensity)
        if (cfg.TransitionWaveFrequency !== undefined) transitionWaveFrequency = Number(cfg.TransitionWaveFrequency)
        if (cfg.TransitionQualityMode !== undefined && String(cfg.TransitionQualityMode).length > 0) transitionQualityMode = String(cfg.TransitionQualityMode)
        if (cfg.TransitionRestrictExpensive !== undefined) transitionRestrictExpensive = (cfg.TransitionRestrictExpensive === true || cfg.TransitionRestrictExpensive === "true")
        if (cfg.ApplyReason !== undefined) applyReason = String(cfg.ApplyReason)
        if (cfg.ApplySeq !== undefined) applySeq = Number(cfg.ApplySeq)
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
        if (root.surfaceDestroyed || !pipelineHost) {
            return
        }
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
        console.info("org.ascii.wallpaper spawnPipeline: gen=" + seq + " url=" + nextStr)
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
        if (surfaceDestroyed) {
            return
        }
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
        const surface = root
        Qt.callLater(function() {
            if (!surface || surface.surfaceDestroyed || seq !== surface.videoSwitchSeq) {
                return
            }
            surface.spawnPipeline(seq, nextUrl)
        })
    }

    function capturePlaybackSnapshot() {
        return {
            playbackRate: root.playbackRate,
            paused: root.paused,
            livePaused: root.livePaused,
            loopPlayback: root.loopPlayback,
            liveLoop: root.liveLoop,
            volume: root.volume,
            liveVolume: root.liveVolume,
            muted: root.muted,
            liveMuted: root.liveMuted,
            explicitStopped: root.explicitStopped
        }
    }

    function restorePlaybackSnapshot(snap) {
        if (!snap) return
        if (snap.playbackRate !== undefined) root.playbackRate = Number(snap.playbackRate)
        if (snap.paused !== undefined) root.paused = Boolean(snap.paused)
        if (snap.livePaused !== undefined) root.livePaused = Boolean(snap.livePaused)
        if (snap.loopPlayback !== undefined) root.loopPlayback = Boolean(snap.loopPlayback)
        if (snap.liveLoop !== undefined) root.liveLoop = Boolean(snap.liveLoop)
        if (snap.volume !== undefined) root.volume = Number(snap.volume)
        if (snap.liveVolume !== undefined) root.liveVolume = Number(snap.liveVolume)
        if (snap.muted !== undefined) root.muted = Boolean(snap.muted)
        if (snap.liveMuted !== undefined) root.liveMuted = Boolean(snap.liveMuted)
        if (snap.explicitStopped !== undefined) root.explicitStopped = Boolean(snap.explicitStopped)
    }

    function completeTransition() {
        transitionAnim.stop()
        transitionDelayTimer.stop()
        transitionSafetyTimer.stop()
        oldCaptureTimeoutTimer.stop()
        newCaptureTimeoutTimer.stop()
        testCaptureFallbackTimer.stop()
        transitionPhase = "idle"
        transitionProgress = 0.0
        activeTransitionReverse = false
        oldCaptureReady = false
        newCaptureReady = false
        pendingTransitionUrl = ""
        oldAsciiCapture.sourceItem = null
        newAsciiCapture.sourceItem = null
        newAsciiCapture.live = false
    }

    function startTransitionAnimation() {
        const delay = Math.max(0, Math.min(1500, Math.round(Number(root.transitionDelayMs || 0))))
        if (delay > 0) {
            transitionDelayTimer.interval = delay
            transitionDelayTimer.restart()
        } else {
            transitionAnim.restart()
        }
    }

    function finishOldCaptureAndSwitch() {
        oldCaptureTimeoutTimer.stop()
        testCaptureFallbackTimer.stop()
        if (surfaceDestroyed) return
        if (transitionPhase === "capturing_preview") {
            oldCaptureReady = true
            newCaptureReady = true
            newAsciiCapture.sourceItem = asciiShader
            newAsciiCapture.live = true
            transitionPhase = "animating_preview"
            transitionCount += 1
            transitionSafetyTimer.restart()
            startTransitionAnimation()
            return
        }
        if (transitionPhase !== "capturing_old") return
        oldCaptureReady = true
        const nextUrl = pendingTransitionUrl
        if (nextUrl.toString().length === 0) {
            completeTransition()
            return
        }
        console.info("org.ascii.wallpaper finishOldCaptureAndSwitch: phase=preparing_new url=" + nextUrl.toString())
        transitionPhase = "preparing_new"
        beginVideoSwitch(nextUrl)
    }

    function finishNewCaptureAndAnimate() {
        newCaptureTimeoutTimer.stop()
        testCaptureFallbackTimer.stop()
        if (surfaceDestroyed || transitionPhase !== "capturing_new") return
        newCaptureReady = true
        newAsciiCapture.live = true
        transitionPhase = "animating"
        transitionCount += 1
        console.info("org.ascii.wallpaper finishNewCaptureAndAnimate: effect=" + lastTransitionName + " id=" + activeTransitionId)
        transitionSafetyTimer.restart()
        startTransitionAnimation()
    }

    function handleCaptureTimeout(stage) {
        if (surfaceDestroyed || transitionPhase === "idle") return
        if (stage === "capturing_old" && transitionPhase === "capturing_old") {
            // Old capture timed out before tearing down the old pipeline:
            // fall back to instant switch so the user's Applied wallpaper still takes effect.
            const nextUrl = pendingTransitionUrl
            console.warn("org.ascii.wallpaper capturing_old timed out; falling back to instant switch url=" + nextUrl.toString())
            completeTransition()
            if (nextUrl.toString().length > 0) {
                beginVideoSwitch(nextUrl)
            }
            publishTelemetry()
            return
        }
        if (stage === "capturing_new" && transitionPhase === "capturing_new") {
            // New video already has a valid decoded frame, so fall back to instant reveal and commit it.
            if (hasValidFrame) {
                completeTransition()
                if (activeVideoPathStr.length > 0) {
                    committedVideoPath = activeVideoPathStr
                    committedPlaybackSnapshot = capturePlaybackSnapshot()
                }
                publishTelemetry()
                return
            }
        }
        handleTransitionTimeout()
    }

    function handleTransitionTimeout() {
        if (surfaceDestroyed || transitionPhase === "idle") return
        const wasCapturingOld = (transitionPhase === "capturing_old")
        const wasPreparingNew = (transitionPhase === "preparing_new")
        const fallbackPath = committedVideoPath
        const fallbackSnap = committedPlaybackSnapshot
        const newReady = !wasCapturingOld && !wasPreparingNew && hasValidFrame && activeVideoPathStr.length > 0
        completeTransition()
        if (wasCapturingOld && fallbackPath.length > 0) {
            restorePlaybackSnapshot(fallbackSnap)
            const checkOld = atlas.validateVideo(fallbackPath)
            if (checkOld.valid) {
                activeVideoPathStr = checkOld.path
                probedVideoW = checkOld.width
                probedVideoH = checkOld.height
            }
        } else if (newReady) {
            // Instant reveal of already-valid new wallpaper: commit its path and playback snapshot.
            committedVideoPath = activeVideoPathStr
            committedPlaybackSnapshot = capturePlaybackSnapshot()
        } else if (fallbackPath.length > 0) {
            restorePlaybackSnapshot(fallbackSnap)
            const check = atlas.validateVideo(fallbackPath)
            if (check.valid) {
                activeVideoPathStr = check.path
                probedVideoW = check.width
                probedVideoH = check.height
                beginVideoSwitch(check.url)
            }
        }
        publishTelemetry()
    }

    function previewTransition(effectId) {
        if (!hasValidFrame || !asciiShader.visible || root.width <= 0 || root.height <= 0) {
            return false
        }
        if (!transitionEngine.hasEffect(effectId)) {
            return false
        }
        if (transitionPhase !== "idle") {
            completeTransition()
        }
        const info = transitionEngine.effectInfo(effectId)
        activeTransitionId = effectId
        activeTransitionReverse = transitionEngine.resolveReverseForEffect(effectId)
        lastTransitionName = info.name || ""
        transitionSeed = Math.random() * 100.0
        transitionProgress = 0.0
        oldCaptureReady = false
        newCaptureReady = false
        transitionPhase = "capturing_preview"
        transitionSafetyTimer.restart()

        oldAsciiCapture.sourceItem = asciiShader
        oldAsciiCapture.scheduleUpdate()
        oldCaptureTimeoutTimer.restart()
        if (allowSoftwareCaptureFallbackForTesting) {
            testCaptureFallbackTimer.restart()
        }
        return true
    }

    function beginManualTransition(nextUrl, nextPath, probedW, probedH) {
        const effId = transitionEngine.nextTransition()
        if (effId < 0 || root.width <= 0 || root.height <= 0) {
            completeTransition()
            beginVideoSwitch(nextUrl)
            activeVideoPathStr = nextPath
            probedVideoW = probedW
            probedVideoH = probedH
            internalErrorText = ""
            explicitStopped = false
            return
        }

        // If already capturing_old, keep existing oldAsciiCapture & old pipeline alive and retarget latest Apply
        if (transitionPhase === "capturing_old" && oldAsciiCapture.sourceItem === asciiShader) {
            pendingTransitionUrl = nextUrl
            activeVideoPathStr = nextPath
            probedVideoW = probedW
            probedVideoH = probedH
            internalErrorText = ""
            explicitStopped = false
            transitionSafetyTimer.restart()
            return
        }

        // If mid-prepare, capturing_new, or animating, clean up cleanly before starting new capture.
        // Do NOT overwrite committedVideoPath or committedPlaybackSnapshot here; only valid rendered frames update them.
        if (transitionPhase !== "idle") {
            completeTransition()
        } else if (hasValidFrame && activeVideoPathStr.length > 0) {
            committedVideoPath = activeVideoPathStr
            committedPlaybackSnapshot = capturePlaybackSnapshot()
        }

        activeTransitionId = effId
        activeTransitionReverse = transitionEngine.resolveReverseForEffect(effId)
        lastTransitionName = transitionEngine.lastEffectName
        transitionSeed = Math.random() * 100.0
        transitionProgress = 0.0
        oldCaptureReady = false
        newCaptureReady = false
        pendingTransitionUrl = nextUrl
        transitionPhase = "capturing_old"
        transitionSafetyTimer.restart()

        activeVideoPathStr = nextPath
        probedVideoW = probedW
        probedVideoH = probedH
        internalErrorText = ""
        explicitStopped = false

        // Keep old pipeline alive until oldAsciiCapture.scheduledUpdateCompleted fires
        console.info("org.ascii.wallpaper beginManualTransition: effect=" + lastTransitionName + " next=" + nextPath + " seq=" + videoSwitchSeq)
        oldAsciiCapture.sourceItem = asciiShader
        oldAsciiCapture.scheduleUpdate()
        oldCaptureTimeoutTimer.restart()
        if (allowSoftwareCaptureFallbackForTesting) {
            testCaptureFallbackTimer.restart()
        }
    }

    function loadConfiguredVideo() {
        const raw = (videoPath || "").trim()
        if (raw.length === 0) {
            const defUrl = atlas.defaultVideoUrl
            if (defUrl.toString().length > 0) {
                const info = atlas.validateVideo(defUrl.toString())
                if (info.valid) {
                    const isSameTarget = pendingVideoUrlStr === defUrl.toString() && activePipeline !== null
                    if (!isSameTarget) {
                        const shouldTransition = root.transitionsAllowed
                            && root.transitionsEnabled
                            && root.transitionOnManual
                            && root.startupComplete
                            && root.applyReason === "manual"
                            && root.applySeq > root.lastHandledApplySeq
                            && root.hasValidFrame
                            && asciiShader.visible
                        if (shouldTransition) {
                            root.lastHandledApplySeq = root.applySeq
                            beginManualTransition(defUrl, info.path, info.width, info.height)
                            publishTelemetry()
                            return
                        }
                        if (root.applySeq > root.lastHandledApplySeq) {
                            root.lastHandledApplySeq = root.applySeq
                        }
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
            completeTransition()
            invalidateFrameState()
            activeVideoPathStr = ""
            isSwitchingVideo = false
            internalErrorText = "No video selected. Open Settings Studio (ascii-wallpaper settings) to choose a video."
            publishTelemetry()
            return
        }

        const check = atlas.validateVideo(raw)
        if (check.valid) {
            const isSameTarget = (pendingVideoUrlStr === check.url.toString() && activePipeline !== null)
                || (transitionPhase === "capturing_old" && pendingTransitionUrl.toString() === check.url.toString())
            if (!isSameTarget) {
                const shouldTransition = root.transitionsAllowed
                    && root.transitionsEnabled
                    && root.transitionOnManual
                    && root.startupComplete
                    && root.applyReason === "manual"
                    && root.applySeq > root.lastHandledApplySeq
                    && root.hasValidFrame
                    && asciiShader.visible
                if (shouldTransition) {
                    root.lastHandledApplySeq = root.applySeq
                    beginManualTransition(check.url, check.path, check.width, check.height)
                    publishTelemetry()
                    return
                }
                if (root.applySeq > root.lastHandledApplySeq) {
                    root.lastHandledApplySeq = root.applySeq
                }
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
                completeTransition()
                invalidateFrameState()
                activeVideoPathStr = ""
            }
            isSwitchingVideo = false
            internalErrorText = (check.error || "Unsupported video file.") + " Select another video in Settings."
            console.warn("org.ascii.wallpaper invalid video:", internalErrorText)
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

    Timer {
        id: pendingReloadTimer
        interval: 20
        repeat: false
        onTriggered: root.loadConfiguredVideo()
    }

    onVideoPathChanged: {
        if (!startupComplete) {
            loadConfiguredVideo()
        } else {
            pendingReloadTimer.restart()
        }
    }

    onApplySeqChanged: {
        if (startupComplete && applySeq > lastHandledApplySeq) {
            pendingReloadTimer.restart()
        }
    }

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

    TransitionEngine {
        id: transitionEngine
        selectionMode: root.transitionMode || "shuffle"
        selectedEffectId: root.transitionSelectedId
        disabledEffectsCsv: root.transitionDisabledIds || ""
        repeatPolicy: root.transitionRepeatPolicy || "avoid_previous"
        directionMode: root.transitionDirection || "forward"
        restrictExpensive: root.transitionRestrictExpensive
    }

    Timer {
        id: transitionDelayTimer
        interval: 0
        repeat: false
        onTriggered: {
            if (root.surfaceDestroyed) return
            if (root.transitionPhase === "animating" || root.transitionPhase === "animating_preview") {
                transitionAnim.restart()
            }
        }
    }

    NumberAnimation {
        id: transitionAnim
        target: root
        property: "transitionProgress"
        from: 0.0
        to: 1.0
        duration: Math.max(150, Math.min(4000, Math.round(
            Math.max(300, Math.min(3000, Number(root.transitionDurationMs || 1500)))
            / Math.max(0.5, Math.min(2.0, Number(root.transitionSpeed || 1.0)))
        )))
        easing.type: {
            switch (root.transitionEasing) {
            case "Linear": return Easing.Linear
            case "InCubic": return Easing.InCubic
            case "OutCubic": return Easing.OutCubic
            case "InOutSine": return Easing.InOutSine
            case "OutBack": return Easing.OutBack
            default: return Easing.InOutCubic
            }
        }
        onFinished: {
            const wasPreview = (root.transitionPhase === "animating_preview")
            root.completeTransition()
            if (!wasPreview && root.hasValidFrame && root.activeVideoPathStr.length > 0) {
                root.committedVideoPath = root.activeVideoPathStr
                root.committedPlaybackSnapshot = root.capturePlaybackSnapshot()
            }
        }
    }

    Timer {
        id: transitionSafetyTimer
        interval: transitionAnim.duration + Math.max(0, Math.min(1500, Number(root.transitionDelayMs || 0))) + 3500
        repeat: false
        onTriggered: root.handleTransitionTimeout()
    }

    Timer {
        id: oldCaptureTimeoutTimer
        interval: 1000
        repeat: false
        onTriggered: root.handleCaptureTimeout("capturing_old")
    }

    Timer {
        id: newCaptureTimeoutTimer
        interval: 1000
        repeat: false
        onTriggered: root.handleCaptureTimeout("capturing_new")
    }

    // Isolated test-only fallback when running on headless software backends without RHI scheduledUpdateCompleted
    Timer {
        id: testCaptureFallbackTimer
        interval: 120
        repeat: false
        onTriggered: {
            if (!root.allowSoftwareCaptureFallbackForTesting) return
            if (root.transitionPhase === "capturing_old" || root.transitionPhase === "capturing_preview") {
                root.finishOldCaptureAndSwitch()
            } else if (root.transitionPhase === "capturing_new") {
                root.finishNewCaptureAndAnimate()
            }
        }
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
                            if (root.internalErrorText.length === 0) {
                                root.internalErrorText = "Selected video format or codec could not be decoded by Qt Multimedia."
                            }
                            if (root.transitionPhase !== "idle") {
                                root.handleTransitionTimeout()
                            }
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
                    console.warn("org.ascii.wallpaper MediaPlayer error:", error, errorString)
                    if (!root.livePaused && !root.explicitStopped && root.decodeRetryCount < 3
                        && root.activeVideoUrl.toString().length > 0) {
                        root.decodeRetryCount += 1
                        decodeRecoveryTimer.targetSeq = pipe.generation
                        decodeRecoveryTimer.restart()
                    } else if (root.transitionPhase !== "idle") {
                        root.handleTransitionTimeout()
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
                    if (!root.startupComplete) {
                        root.startupComplete = true
                    }
                    if (root.transitionPhase === "preparing_new") {
                        root.newCaptureReady = false
                        newAsciiCapture.live = false
                        newAsciiCapture.sourceItem = asciiShader
                        root.transitionPhase = "capturing_new"
                        newAsciiCapture.scheduleUpdate()
                        newCaptureTimeoutTimer.restart()
                        if (root.allowSoftwareCaptureFallbackForTesting) {
                            testCaptureFallbackTimer.restart()
                        }
                    } else if (root.transitionPhase === "idle" && root.activeVideoPathStr.length > 0) {
                        root.committedVideoPath = root.activeVideoPathStr
                        root.committedPlaybackSnapshot = root.capturePlaybackSnapshot()
                    }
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
        function onApplyWallpaperConfigRequested(cfg) {
            console.info("org.ascii.wallpaper AsciiSurface received applyWallpaperConfigRequested: bridgeHost=" + root.bridgeHost
                + " transitionsAllowed=" + root.transitionsAllowed
                + " VideoPath=" + (cfg ? cfg.VideoPath : "")
                + " ApplyReason=" + (cfg ? cfg.ApplyReason : "")
                + " ApplySeq=" + (cfg ? cfg.ApplySeq : ""))
            root.applyConfigMap(cfg)
            pendingReloadTimer.stop()
            root.loadConfiguredVideo()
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

    ShaderEffectSource {
        id: oldAsciiCapture
        objectName: "oldAsciiCapture"
        anchors.fill: parent
        z: -2
        sourceItem: null
        live: false
        hideSource: false
        smooth: true
        textureSize: Qt.size(Math.max(1, Math.round(root.width)), Math.max(1, Math.round(root.height)))
        onScheduledUpdateCompleted: root.finishOldCaptureAndSwitch()
    }

    ShaderEffectSource {
        id: newAsciiCapture
        objectName: "newAsciiCapture"
        anchors.fill: parent
        z: -2
        sourceItem: null
        live: false
        hideSource: false
        smooth: true
        textureSize: Qt.size(Math.max(1, Math.round(root.width)), Math.max(1, Math.round(root.height)))
        onScheduledUpdateCompleted: root.finishNewCaptureAndAnimate()
    }

    ShaderEffect {
        id: transitionOverlay
        objectName: "transitionOverlay"
        anchors.fill: parent
        z: 2
        visible: (root.transitionPhase === "preparing_new"
            || root.transitionPhase === "capturing_new"
            || root.transitionPhase === "animating"
            || root.transitionPhase === "animating_preview")
            && root.oldCaptureReady
            && oldAsciiCapture.sourceItem !== null

        property var uOldAscii: oldAsciiCapture
        property var uNewAscii: newAsciiCapture
        property var uAtlas: atlasImg

        readonly property real dpr: asciiShader.dpr
        property vector4d uParams: Qt.vector4d(
            (root.transitionPhase === "animating" || root.transitionPhase === "animating_preview") ? root.transitionProgress : 0.0,
            Math.max(0, root.activeTransitionId),
            root.transitionSeed,
            Math.max(2, atlas.glyphCount)
        )
        property vector4d uScreenAndCell: Qt.vector4d(
            asciiShader.physW,
            asciiShader.physH,
            asciiShader.cellW,
            asciiShader.cellH
        )
        readonly property int effTransitionQuality: {
            if (root.transitionQualityMode === "auto") {
                return (root.effRenderQuality === 0 || (root.width * root.height) > (2560 * 1440)) ? 0 : 1
            }
            return Math.max(0, Math.min(2, Number(root.transitionQuality)))
        }
        property vector4d uStyle: Qt.vector4d(
            Math.max(0.25, Math.min(2.0, Number(root.transitionIntensity || 1.0))),
            effTransitionQuality,
            root.activeTransitionReverse ? 1.0 : 0.0,
            Math.max(0.0, Math.min(1.0, Number(root.transitionBackgroundFade)))
        )
        property vector4d uVisualA: Qt.vector4d(
            Math.max(0.25, Math.min(2.0, Number(root.transitionStrength || 1.0))),
            Math.max(0.0, Math.min(1.0, Number(root.transitionEdgeSoftness))),
            Math.max(0.0, Math.min(2.0, Number(root.transitionNoiseIntensity))),
            Math.max(0.0, Math.min(2.0, Number(root.transitionDistortion)))
        )
        property vector4d uVisualB: Qt.vector4d(
            Math.max(0.0, Math.min(2.0, Number(root.transitionZoomIntensity))),
            Math.max(0.0, Math.min(2.0, Number(root.transitionMovementIntensity))),
            Math.max(0.0, Math.min(1.0, Number(root.transitionColorBlend))),
            Math.max(0.25, Math.min(2.0, Number(root.transitionParticleDensity || 1.0)))
        )
        property vector4d uVisualC: Qt.vector4d(
            Math.max(0.25, Math.min(2.0, Number(root.transitionWaveFrequency || 1.0))),
            0.0,
            0.0,
            0.0
        )

        fragmentShader: Qt.resolvedUrl("../shaders/ascii_transition.frag.qsb")
    }

    Component.onCompleted: {
        if (bridgeHost) {
            if (!AsciiBridge.registerHost(true) && AsciiBridge.dbusError.length > 0) {
                console.warn("org.ascii.wallpaper D-Bus host registration failed:", AsciiBridge.dbusError)
            }
        }
        if (syncBridgeConfig) {
            applyConfigMap(AsciiBridge.loadConfig())
        }
        pendingReloadTimer.stop()
        loadConfiguredVideo()
        publishTelemetry()
    }

    Component.onDestruction: {
        surfaceDestroyed = true
        videoSwitchSeq += 1
        pendingVideoUrlStr = ""
        pendingReloadTimer.stop()
        decodeRecoveryTimer.targetSeq = -1
        decodeRecoveryTimer.stop()
        completeTransition()
        const oldPipe = root.activePipeline
        root.activePipeline = null
        retirePipeline(oldPipe)
        if (bridgeHost) {
            AsciiBridge.unregisterHost()
        }
    }
}
