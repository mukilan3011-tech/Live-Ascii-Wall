import QtQuick
import QtCore
import QtQuick.Controls as QQC2
import QtQuick.Dialogs
import QtQuick.Layouts
import QtQuick.Window
import org.ascii.wallpaper 1.0

Window {
    id: win
    visibility: Window.FullScreen
    width: 1280
    height: 720
    minimumWidth: 640
    minimumHeight: 420
    visible: true
    title: "ASCII Wallpaper Studio"
    color: "#080B10"

    // Live wallpaper & rendering settings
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

    // Five-Tab Dock & Studio State
    property bool initialized: false
    property bool suppressExternalSync: false
    property bool panelVisible: true
    property bool dockExpanded: true
    property string activeTab: "general" // "general" | "wallpaper" | "transitions" | "advanced" | "apply"
    property bool advancedTransitionsOpen: false

    property string appliedVideoPath: ""
    property var appliedConfig: ({})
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
    property string transitionActivePreset: "Cinematic"
    property string transitionCustomPresetsJson: "{}"
    property bool advBehaviorOpen: false
    property bool advTimingOpen: false
    property bool advVisualOpen: false
    property bool advQualityOpen: false
    property bool advPresetsOpen: false
    property string renamePresetTarget: ""
    property bool applyingWallpaper: false
    readonly property bool hasPendingWallpaper: initialized
        && win.videoPath.trim().length > 0
        && win.videoPath.trim() !== win.appliedVideoPath.trim()

    property string profileMode: "auto"       // "auto" | "custom"
    property bool profileDirty: false
    property string activeVideoHash: ""
    property var autoProfileCache: ({})
    property bool applyingProfile: false
    property int profileRequestSeq: 0
    property string statusNote: ""
    property string validationError: ""
    property var selectedVideoMeta: ({})
    property string selectedVideoMetaTarget: ""

    function refreshVideoMetadata(cachedCheck) {
        const target = win.videoPath.trim().length > 0 ? win.videoPath.trim() : atlas.defaultVideoUrl.toString()
        if (cachedCheck && cachedCheck.valid && (cachedCheck.path === target || cachedCheck.url === target)) {
            win.selectedVideoMetaTarget = target
            win.selectedVideoMeta = cachedCheck
            return
        }
        if (win.selectedVideoMetaTarget === target && win.selectedVideoMeta && win.selectedVideoMeta.valid !== undefined) {
            return
        }
        win.selectedVideoMetaTarget = target
        win.selectedVideoMeta = target.length > 0 ? atlas.validateVideo(target) : ({})
    }

    onVideoPathChanged: Qt.callLater(function() { win.refreshVideoMetadata(null) })

    // Design System Tokens
    readonly property color bgBase: "#080B10"
    readonly property color bgDock: "#F210151E"
    readonly property color bgSecondary: "#151C27"
    readonly property color bgCard: "#111925"
    readonly property color bgHover: "#1A2434"
    readonly property color pillBg: "#EB10151E"
    readonly property color hairline: "#263344"
    readonly property color btnFill: "#151C27"
    readonly property color btnHover: "#1E293B"
    readonly property color accent: "#19B9F5"
    readonly property color accentSoft: "#2219B9F5"
    readonly property color accentBorder: "#8019B9F5"
    readonly property color successColor: "#36D399"
    readonly property color textPrimary: "#EAF2FA"
    readonly property color textSecondary: "#8997A8"
    readonly property color textMuted: "#607082"
    readonly property color textDisabled: "#475569"
    readonly property int panelRadius: 12
    readonly property int controlRadius: 8
    readonly property bool compactMode: win.width < 1040

    function currentVisualSettings() {
        return {
            CharSize: win.charSize,
            Density: Number(win.density.toFixed(3)),
            Contrast: Number(win.contrast.toFixed(3)),
            Brightness: Number(win.brightness.toFixed(3)),
            Gamma: Number(win.gamma.toFixed(3)),
            EdgeBoost: Number(win.edgeBoost.toFixed(3)),
            Scanlines: win.scanlines,
            ScanlineIntensity: Number(win.scanlineIntensity.toFixed(3)),
            RenderQuality: win.renderQuality
        }
    }

    function applyVisualProfileMap(prof) {
        if (!prof) return
        win.applyingProfile = true
        if (prof.CharSize !== undefined) win.charSize = Number(prof.CharSize)
        if (prof.Density !== undefined) win.density = Number(prof.Density)
        if (prof.Contrast !== undefined) win.contrast = Number(prof.Contrast)
        if (prof.Brightness !== undefined) win.brightness = Number(prof.Brightness)
        if (prof.Gamma !== undefined) win.gamma = Number(prof.Gamma)
        if (prof.EdgeBoost !== undefined) win.edgeBoost = Number(prof.EdgeBoost)
        if (prof.Scanlines !== undefined) win.scanlines = Boolean(prof.Scanlines)
        if (prof.ScanlineIntensity !== undefined) win.scanlineIntensity = Number(prof.ScanlineIntensity)
        if (prof.RenderQuality !== undefined) win.renderQuality = Number(prof.RenderQuality)
        win.applyingProfile = false
    }

    function applyConfigSnapshot(cfg) {
        if (!cfg) return
        win.applyingProfile = true
        if (cfg.VideoPath !== undefined) win.videoPath = String(cfg.VideoPath)
        if (cfg.CharSize !== undefined) win.charSize = Number(cfg.CharSize)
        if (cfg.Density !== undefined) win.density = Number(cfg.Density)
        if (cfg.Contrast !== undefined) win.contrast = Number(cfg.Contrast)
        if (cfg.Brightness !== undefined) win.brightness = Number(cfg.Brightness)
        if (cfg.Gamma !== undefined) win.gamma = Number(cfg.Gamma)
        if (cfg.EdgeBoost !== undefined) win.edgeBoost = Number(cfg.EdgeBoost)
        if (cfg.Scanlines !== undefined) win.scanlines = (cfg.Scanlines === true || cfg.Scanlines === "true")
        if (cfg.ScanlineIntensity !== undefined) win.scanlineIntensity = Number(cfg.ScanlineIntensity)
        if (cfg.RampPreset !== undefined && String(cfg.RampPreset).length > 0) win.rampPreset = String(cfg.RampPreset)
        if (cfg.CustomChars !== undefined && String(cfg.CustomChars).length > 0) win.customChars = String(cfg.CustomChars)
        if (cfg.FontFamily !== undefined && String(cfg.FontFamily).length > 0) win.fontFamily = String(cfg.FontFamily)
        if (cfg.RenderQuality !== undefined) win.renderQuality = Number(cfg.RenderQuality)
        if (cfg.FitMode !== undefined) win.fitMode = Number(cfg.FitMode)
        if (cfg.PlaybackRate !== undefined) win.playbackRate = Number(cfg.PlaybackRate)
        if (cfg.Paused !== undefined) win.paused = (cfg.Paused === true || cfg.Paused === "true")
        if (cfg.Loop !== undefined) win.loopPlayback = (cfg.Loop === true || cfg.Loop === "true")
        if (cfg.Volume !== undefined) win.volume = Number(cfg.Volume)
        if (cfg.Muted !== undefined) win.muted = (cfg.Muted === true || cfg.Muted === "true")
        if (cfg.TransitionsEnabled !== undefined) win.transitionsEnabled = (cfg.TransitionsEnabled === true || cfg.TransitionsEnabled === "true")
        if (cfg.TransitionDurationMs !== undefined) win.transitionDurationMs = Number(cfg.TransitionDurationMs)
        if (cfg.TransitionMode !== undefined && String(cfg.TransitionMode).length > 0) win.transitionMode = String(cfg.TransitionMode)
        if (cfg.TransitionSelectedId !== undefined) win.transitionSelectedId = Number(cfg.TransitionSelectedId)
        if (cfg.TransitionIntensity !== undefined) win.transitionIntensity = Number(cfg.TransitionIntensity)
        if (cfg.TransitionEasing !== undefined && String(cfg.TransitionEasing).length > 0) win.transitionEasing = String(cfg.TransitionEasing)
        if (cfg.TransitionQuality !== undefined) win.transitionQuality = Number(cfg.TransitionQuality)
        if (cfg.TransitionDisabledIds !== undefined) win.transitionDisabledIds = String(cfg.TransitionDisabledIds)
        if (cfg.TransitionOnStartup !== undefined) win.transitionOnStartup = (cfg.TransitionOnStartup === true || cfg.TransitionOnStartup === "true")
        if (cfg.TransitionOnManual !== undefined) win.transitionOnManual = (cfg.TransitionOnManual === true || cfg.TransitionOnManual === "true")
        if (cfg.TransitionRepeatPolicy !== undefined && String(cfg.TransitionRepeatPolicy).length > 0) win.transitionRepeatPolicy = String(cfg.TransitionRepeatPolicy)
        if (cfg.TransitionDirection !== undefined && String(cfg.TransitionDirection).length > 0) win.transitionDirection = String(cfg.TransitionDirection)
        if (cfg.TransitionDelayMs !== undefined) win.transitionDelayMs = Number(cfg.TransitionDelayMs)
        if (cfg.TransitionSpeed !== undefined) win.transitionSpeed = Number(cfg.TransitionSpeed)
        if (cfg.TransitionStrength !== undefined) win.transitionStrength = Number(cfg.TransitionStrength)
        if (cfg.TransitionBackgroundFade !== undefined) win.transitionBackgroundFade = Number(cfg.TransitionBackgroundFade)
        if (cfg.TransitionEdgeSoftness !== undefined) win.transitionEdgeSoftness = Number(cfg.TransitionEdgeSoftness)
        if (cfg.TransitionNoiseIntensity !== undefined) win.transitionNoiseIntensity = Number(cfg.TransitionNoiseIntensity)
        if (cfg.TransitionDistortion !== undefined) win.transitionDistortion = Number(cfg.TransitionDistortion)
        if (cfg.TransitionZoomIntensity !== undefined) win.transitionZoomIntensity = Number(cfg.TransitionZoomIntensity)
        if (cfg.TransitionMovementIntensity !== undefined) win.transitionMovementIntensity = Number(cfg.TransitionMovementIntensity)
        if (cfg.TransitionColorBlend !== undefined) win.transitionColorBlend = Number(cfg.TransitionColorBlend)
        if (cfg.TransitionParticleDensity !== undefined) win.transitionParticleDensity = Number(cfg.TransitionParticleDensity)
        if (cfg.TransitionWaveFrequency !== undefined) win.transitionWaveFrequency = Number(cfg.TransitionWaveFrequency)
        if (cfg.TransitionQualityMode !== undefined && String(cfg.TransitionQualityMode).length > 0) win.transitionQualityMode = String(cfg.TransitionQualityMode)
        if (cfg.TransitionRestrictExpensive !== undefined) win.transitionRestrictExpensive = (cfg.TransitionRestrictExpensive === true || cfg.TransitionRestrictExpensive === "true")
        if (cfg.TransitionActivePreset !== undefined) win.transitionActivePreset = String(cfg.TransitionActivePreset)
        if (cfg.TransitionCustomPresetsJson !== undefined && String(cfg.TransitionCustomPresetsJson).length > 0) win.transitionCustomPresetsJson = String(cfg.TransitionCustomPresetsJson)
        win.applyingProfile = false
    }

    function currentTransitionSettingsMap() {
        return {
            TransitionsEnabled: win.transitionsEnabled,
            TransitionDurationMs: win.transitionDurationMs,
            TransitionMode: win.transitionMode,
            TransitionSelectedId: win.transitionSelectedId,
            TransitionIntensity: Number(win.transitionIntensity.toFixed(2)),
            TransitionEasing: win.transitionEasing,
            TransitionQuality: win.transitionQuality,
            TransitionDisabledIds: win.transitionDisabledIds,
            TransitionOnStartup: win.transitionOnStartup,
            TransitionOnManual: win.transitionOnManual,
            TransitionRepeatPolicy: win.transitionRepeatPolicy,
            TransitionDirection: win.transitionDirection,
            TransitionDelayMs: win.transitionDelayMs,
            TransitionSpeed: Number(win.transitionSpeed.toFixed(2)),
            TransitionStrength: Number(win.transitionStrength.toFixed(2)),
            TransitionBackgroundFade: Number(win.transitionBackgroundFade.toFixed(2)),
            TransitionEdgeSoftness: Number(win.transitionEdgeSoftness.toFixed(2)),
            TransitionNoiseIntensity: Number(win.transitionNoiseIntensity.toFixed(2)),
            TransitionDistortion: Number(win.transitionDistortion.toFixed(2)),
            TransitionZoomIntensity: Number(win.transitionZoomIntensity.toFixed(2)),
            TransitionMovementIntensity: Number(win.transitionMovementIntensity.toFixed(2)),
            TransitionColorBlend: Number(win.transitionColorBlend.toFixed(2)),
            TransitionParticleDensity: Number(win.transitionParticleDensity.toFixed(2)),
            TransitionWaveFrequency: Number(win.transitionWaveFrequency.toFixed(2)),
            TransitionQualityMode: win.transitionQualityMode,
            TransitionRestrictExpensive: win.transitionRestrictExpensive,
            TransitionActivePreset: win.transitionActivePreset
        }
    }

    function applyTransitionSettingsMap(m) {
        if (!m) return
        win.applyConfigSnapshot(m)
        applyDebounce.restart()
    }

    function resetTransitionSection(section) {
        const defs = previewEngine.defaultTransitionSettings()
        if (section === "behavior") {
            win.transitionOnStartup = defs.TransitionOnStartup
            win.transitionOnManual = defs.TransitionOnManual
            win.transitionRepeatPolicy = defs.TransitionRepeatPolicy
            win.transitionDirection = defs.TransitionDirection
        } else if (section === "timing") {
            win.transitionDurationMs = defs.TransitionDurationMs
            win.transitionDelayMs = defs.TransitionDelayMs
            win.transitionSpeed = defs.TransitionSpeed
            win.transitionEasing = defs.TransitionEasing
            win.transitionIntensity = defs.TransitionIntensity
        } else if (section === "visual") {
            win.transitionStrength = defs.TransitionStrength
            win.transitionBackgroundFade = defs.TransitionBackgroundFade
            win.transitionEdgeSoftness = defs.TransitionEdgeSoftness
            win.transitionNoiseIntensity = defs.TransitionNoiseIntensity
            win.transitionDistortion = defs.TransitionDistortion
            win.transitionZoomIntensity = defs.TransitionZoomIntensity
            win.transitionMovementIntensity = defs.TransitionMovementIntensity
            win.transitionColorBlend = defs.TransitionColorBlend
            win.transitionParticleDensity = defs.TransitionParticleDensity
            win.transitionWaveFrequency = defs.TransitionWaveFrequency
        } else if (section === "quality") {
            win.transitionQualityMode = defs.TransitionQualityMode
            win.transitionQuality = defs.TransitionQuality
            win.transitionRestrictExpensive = defs.TransitionRestrictExpensive
        }
        applyDebounce.restart()
        win.showNote("Reset " + section + " transition settings")
    }

    function resetAllTransitionSettings() {
        const defs = previewEngine.defaultTransitionSettings()
        win.applyConfigSnapshot(defs)
        applyDebounce.restart()
        win.showNote("All transition settings reset to defaults")
    }

    function beginRenameCustomPreset(name) {
        const trimmed = String(name || "").trim()
        if (!trimmed.length || previewEngine.isBuiltInPreset(trimmed)) {
            win.showNote("Built-in presets cannot be renamed")
            return false
        }
        win.renamePresetTarget = trimmed
        renamePresetInput.text = trimmed
        return true
    }

    function confirmRenameCustomPreset(newName) {
        const oldName = win.renamePresetTarget.trim()
        const nextName = String(newName || "").trim()
        if (!oldName.length || !nextName.length) {
            win.showNote("Enter a valid preset name")
            return false
        }
        if (previewEngine.isBuiltInPreset(nextName)) {
            win.showNote("Cannot overwrite a built-in preset name")
            return false
        }
        if (!previewEngine.renameCustomPreset(oldName, nextName)) {
            win.showNote("Preset name already exists or is invalid")
            return false
        }
        win.transitionCustomPresetsJson = previewEngine.customPresetsJson
        if (win.transitionActivePreset === oldName) {
            win.transitionActivePreset = nextName
        }
        win.renamePresetTarget = ""
        renamePresetInput.text = ""
        applyDebounce.restart()
        win.showNote("Renamed preset to: " + nextName)
        return true
    }

    function cancelRenameCustomPreset() {
        win.renamePresetTarget = ""
        renamePresetInput.text = ""
    }

    function currentFullConfig(reason, seq) {
        var out = {
            VideoPath: win.videoPath,
            CharSize: win.charSize,
            Density: win.density,
            Contrast: win.contrast,
            Brightness: win.brightness,
            Gamma: win.gamma,
            EdgeBoost: win.edgeBoost,
            Scanlines: win.scanlines,
            ScanlineIntensity: win.scanlineIntensity,
            RampPreset: win.rampPreset,
            CustomChars: win.customChars,
            FontFamily: win.fontFamily,
            RenderQuality: win.renderQuality,
            FitMode: win.fitMode,
            PlaybackRate: win.playbackRate,
            Paused: win.paused,
            Loop: win.loopPlayback,
            Volume: win.volume,
            Muted: win.muted,
            TransitionsEnabled: win.transitionsEnabled,
            TransitionDurationMs: win.transitionDurationMs,
            TransitionMode: win.transitionMode,
            TransitionSelectedId: win.transitionSelectedId,
            TransitionIntensity: Number(win.transitionIntensity.toFixed(2)),
            TransitionEasing: win.transitionEasing,
            TransitionQuality: win.transitionQuality,
            TransitionDisabledIds: win.transitionDisabledIds,
            TransitionOnStartup: win.transitionOnStartup,
            TransitionOnManual: win.transitionOnManual,
            TransitionRepeatPolicy: win.transitionRepeatPolicy,
            TransitionDirection: win.transitionDirection,
            TransitionDelayMs: win.transitionDelayMs,
            TransitionSpeed: Number(win.transitionSpeed.toFixed(2)),
            TransitionStrength: Number(win.transitionStrength.toFixed(2)),
            TransitionBackgroundFade: Number(win.transitionBackgroundFade.toFixed(2)),
            TransitionEdgeSoftness: Number(win.transitionEdgeSoftness.toFixed(2)),
            TransitionNoiseIntensity: Number(win.transitionNoiseIntensity.toFixed(2)),
            TransitionDistortion: Number(win.transitionDistortion.toFixed(2)),
            TransitionZoomIntensity: Number(win.transitionZoomIntensity.toFixed(2)),
            TransitionMovementIntensity: Number(win.transitionMovementIntensity.toFixed(2)),
            TransitionColorBlend: Number(win.transitionColorBlend.toFixed(2)),
            TransitionParticleDensity: Number(win.transitionParticleDensity.toFixed(2)),
            TransitionWaveFrequency: Number(win.transitionWaveFrequency.toFixed(2)),
            TransitionQualityMode: win.transitionQualityMode,
            TransitionRestrictExpensive: win.transitionRestrictExpensive,
            TransitionActivePreset: win.transitionActivePreset,
            TransitionCustomPresetsJson: win.transitionCustomPresetsJson
        }
        if (reason !== undefined) {
            out.ApplyReason = String(reason)
        }
        if (seq !== undefined) {
            out.ApplySeq = Number(seq)
        }
        return out
    }

    function markUserEdit() {
        if (win.applyingProfile) return
        win.profileDirty = true
        win.statusNote = ""
        applyDebounce.restart()
    }

    function showNote(msg) {
        win.statusNote = msg
        noteTimer.restart()
    }

    function previewSelectedTransition(effectId) {
        const eid = (effectId !== undefined) ? Number(effectId) : win.transitionSelectedId
        if (!livePreview.previewTransition(eid)) {
            win.showNote("Wait for preview frame before testing transition")
        } else {
            const info = previewEngine.effectInfo(eid)
            win.showNote("Previewing: " + (info.name || ("Effect #" + eid)))
        }
    }

    function toggleTransitionEffectEnabled(effectId) {
        previewEngine.setEffectEnabled(effectId, !previewEngine.isEffectEnabled(effectId))
        win.transitionDisabledIds = previewEngine.disabledEffectsCsv
        applyDebounce.restart()
    }

    function loadProfileForVideo(pathStr, applyValues) {
        const seq = ++win.profileRequestSeq
        const target = (pathStr && pathStr.trim().length > 0)
            ? pathStr.trim()
            : atlas.defaultVideoUrl.toString()
        if (target.length === 0) return

        const res = atlas.loadVideoProfile(target)
        if (seq !== win.profileRequestSeq) return

        if (res && res.valid) {
            win.activeVideoHash = res.hash || ""
            win.autoProfileCache = res.autoProfile || ({})
            win.profileMode = (res.mode === "custom") ? "custom" : "auto"
            win.profileDirty = false
            if (applyValues && res.activeProfile) {
                win.applyVisualProfileMap(res.activeProfile)
            }
            if (res.error) {
                win.showNote("Using safe defaults: " + res.error)
            }
        } else {
            win.profileMode = "auto"
            win.profileDirty = false
            if (res && res.error) {
                win.showNote(res.error)
            }
        }
    }

    function handleBrowseAccepted(fileUrlStr) {
        const check = atlas.validateVideo(fileUrlStr)
        if (!check.valid) {
            win.validationError = check.error || "Unsupported video file."
            return
        }
        win.validationError = ""
        win.videoPath = check.path
        win.refreshVideoMetadata(check)
        win.loadProfileForVideo(check.path, true)
        win.showNote("Pending selection — open Apply tab to commit")
    }

    function applyWallpaper() {
        if (win.applyingWallpaper || !win.hasPendingWallpaper) {
            return
        }
        win.applyingWallpaper = true
        const target = win.videoPath.trim()
        const check = atlas.validateVideo(target)
        if (!check.valid) {
            win.validationError = check.error || "Unsupported video file."
            win.applyingWallpaper = false
            return
        }
        win.refreshVideoMetadata(check)
        win.validationError = ""
        applyDebounce.stop()
        win.suppressExternalSync = true

        const seq = AsciiBridge.nextApplySeq()
        const payload = win.currentFullConfig("manual", seq)
        const ok = AsciiBridge.applyConfig(payload)
        if (ok) {
            win.appliedVideoPath = check.path
            win.appliedConfig = win.currentFullConfig("", 0)
            win.applyingWallpaper = false
            syncReleaseTimer.restart()
            win.close()
            return
        }
        win.validationError = AsciiBridge.dbusError.length > 0
            ? AsciiBridge.dbusError
            : "Failed to apply wallpaper to desktop."
        win.applyingWallpaper = false
        syncReleaseTimer.restart()
    }

    function cancelPendingWallpaper() {
        if (win.applyingWallpaper || !win.hasPendingWallpaper) {
            return
        }
        applyDebounce.stop()
        win.validationError = ""
        win.applyConfigSnapshot(win.appliedConfig)
        win.videoPath = win.appliedVideoPath
        win.loadProfileForVideo(win.appliedVideoPath, false)
        win.showNote("Pending changes discarded")
    }

    function handleApplyAuto() {
        if (!win.autoProfileCache || Object.keys(win.autoProfileCache).length === 0) {
            win.loadProfileForVideo(win.videoPath, true)
        } else {
            win.applyVisualProfileMap(win.autoProfileCache)
            win.profileDirty = (win.profileMode === "custom")
        }
        win.showNote("Automatic profile applied")
        applyDebounce.restart()
    }

    function handleSaveManual() {
        const target = (win.videoPath && win.videoPath.trim().length > 0)
            ? win.videoPath.trim()
            : atlas.defaultVideoUrl.toString()
        const res = atlas.saveVideoManualProfile(target, win.currentVisualSettings())
        if (res && res.valid) {
            win.activeVideoHash = res.hash || win.activeVideoHash
            win.autoProfileCache = res.autoProfile || win.autoProfileCache
            win.profileMode = "custom"
            win.profileDirty = false
            win.showNote("Saved for this video")
            applyDebounce.restart()
        } else {
            win.showNote((res && res.error) ? res.error : "Could not save profile")
        }
    }

    function handleResetProfile() {
        const target = (win.videoPath && win.videoPath.trim().length > 0)
            ? win.videoPath.trim()
            : atlas.defaultVideoUrl.toString()
        const res = atlas.resetVideoProfileToAuto(target)
        if (res && res.valid) {
            win.activeVideoHash = res.hash || win.activeVideoHash
            win.autoProfileCache = res.autoProfile || ({})
            win.profileMode = "auto"
            win.profileDirty = false
            win.applyVisualProfileMap(res.autoProfile)
            win.showNote("Reset to automatic profile")
            applyDebounce.restart()
        } else {
            win.showNote((res && res.error) ? res.error : "Could not reset profile")
        }
    }

    Timer {
        id: applyDebounce
        interval: 60
        repeat: false
        onTriggered: {
            if (!win.initialized || win.hasPendingWallpaper) return
            win.suppressExternalSync = true
            const payload = win.currentFullConfig("", 0)
            if (AsciiBridge.applyConfig(payload)) {
                win.appliedConfig = win.currentFullConfig("", 0)
            }
            syncReleaseTimer.restart()
        }
    }

    Timer {
        id: syncReleaseTimer
        interval: 350
        repeat: false
        onTriggered: win.suppressExternalSync = false
    }

    Timer {
        id: noteTimer
        interval: 2600
        repeat: false
        onTriggered: win.statusNote = ""
    }

    AsciiAtlas {
        id: atlas
        fontFamily: win.fontFamily || "Hack"
        rampPreset: win.rampPreset || "anime"
        customChars: win.customChars || " .:-=+*#%@"
    }

    FileDialog {
        id: fileDialog
        title: "Select Video File"
        currentFolder: {
            const p = (win.videoPath || "").trim()
            if (p.length > 0) {
                const slash = p.lastIndexOf("/")
                if (slash >= 0) {
                    return atlas.localFileUrl(slash === 0 ? "/" : p.slice(0, slash))
                }
            }
            return StandardPaths.writableLocation(StandardPaths.HomeLocation)
        }
        nameFilters: [
            "Video files (*.mp4 *.mkv *.webm *.mov *.m4v *.avi *.mpeg *.mpg *.wmv *.flv *.ts *.mts *.m2ts *.3gp *.ogv)",
            "All files (*)"
        ]
        onAccepted: win.handleBrowseAccepted(selectedFile.toString())
    }

    Connections {
        target: AsciiBridge
        function onConfigChanged(cfg) {
            if (!win.initialized || win.suppressExternalSync || win.hasPendingWallpaper) return
            const prevVideo = win.videoPath
            win.applyConfigSnapshot(cfg)
            win.appliedVideoPath = win.videoPath
            win.appliedConfig = win.currentFullConfig("", 0)
            if (win.videoPath !== prevVideo) {
                win.loadProfileForVideo(win.videoPath, false)
            }
        }
    }

    // --- Reusable Minimal Design System Components ---

    component StudioBtn: Rectangle {
        id: sBtn
        property string label: ""
        property string iconText: ""
        property string tooltipText: ""
        property bool active: false
        property bool primary: false
        property bool opaqueBlack: false
        property bool enabledState: true
        signal clicked()

        implicitWidth: Math.max(30, sRow.implicitWidth + (label.length > 0 ? 22 : 14))
        implicitHeight: 30
        radius: win.controlRadius
        opacity: enabledState ? 1.0 : 0.40
        color: opaqueBlack
            ? "#080B10"
            : (!enabledState
                ? win.btnFill
                : (sArea.pressed
                    ? (primary ? "#0E8EC2" : "#243244")
                    : (sArea.containsMouse
                        ? (primary ? "#26C3FA" : (active ? "#2D19B9F5" : win.btnHover))
                        : (primary ? win.accent : (active ? win.accentSoft : win.btnFill)))))
        border.width: 1
        border.color: opaqueBlack
            ? (sArea.pressed && enabledState ? win.accent : ((sArea.containsMouse || sBtn.activeFocus) && enabledState ? "#3B4D63" : win.hairline))
            : ((primary || active) && enabledState ? win.accentBorder : win.hairline)
        Behavior on color { ColorAnimation { duration: 120 } }
        Behavior on border.color { ColorAnimation { duration: 120 } }

        RowLayout {
            id: sRow
            anchors.centerIn: parent
            spacing: 6
            QQC2.Label {
                visible: sBtn.iconText.length > 0
                text: sBtn.iconText
                color: (sBtn.primary && sBtn.enabledState)
                    ? "#061018"
                    : ((sBtn.active && sBtn.enabledState) ? win.accent : win.textSecondary)
                font.pixelSize: 11
            }
            QQC2.Label {
                visible: sBtn.label.length > 0
                text: sBtn.label
                color: (sBtn.primary && sBtn.enabledState)
                    ? "#061018"
                    : ((sBtn.active && sBtn.enabledState) ? win.accent : win.textPrimary)
                font.pixelSize: 11
                font.weight: sBtn.primary ? Font.DemiBold : Font.Medium
            }
        }

        QQC2.ToolTip.visible: sBtn.tooltipText.length > 0 && sArea.containsMouse
        QQC2.ToolTip.text: sBtn.tooltipText
        QQC2.ToolTip.delay: 450

        MouseArea {
            id: sArea
            anchors.fill: parent
            enabled: sBtn.enabledState
            hoverEnabled: true
            cursorShape: sBtn.enabledState ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: sBtn.clicked()
        }
    }

    component StudioToggle: Item {
        id: stgl
        property bool checked: false
        property bool enabledState: true
        signal toggled(bool nextValue)

        implicitWidth: 38
        implicitHeight: 20
        opacity: enabledState ? 1.0 : 0.45

        Rectangle {
            anchors.fill: parent
            radius: 10
            color: stgl.checked ? win.accent : "#182230"
            border.width: 1
            border.color: stgl.checked ? win.accent : win.hairline
            Behavior on color { ColorAnimation { duration: 140 } }

            Rectangle {
                width: 14
                height: 14
                radius: 7
                y: 3
                x: stgl.checked ? (parent.width - width - 3) : 3
                color: stgl.checked ? "#061018" : win.textSecondary
                Behavior on x { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
                Behavior on color { ColorAnimation { duration: 140 } }
            }
        }

        MouseArea {
            anchors.fill: parent
            enabled: stgl.enabledState
            cursorShape: stgl.enabledState ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: stgl.toggled(!stgl.checked)
        }
    }

    component StudioSegmented: Rectangle {
        id: sseg
        property var options: [] // [{ key, label }]
        property string currentKey: ""
        signal selected(string key)

        implicitHeight: 30
        implicitWidth: segRow.implicitWidth + 6
        radius: win.controlRadius
        color: win.bgSecondary
        border.width: 1
        border.color: win.hairline

        RowLayout {
            id: segRow
            anchors.fill: parent
            anchors.margins: 3
            spacing: 2

            Repeater {
                model: sseg.options
                Rectangle {
                    required property var modelData
                    readonly property bool isActive: sseg.currentKey === modelData.key
                    Layout.fillHeight: true
                    implicitWidth: segLbl.implicitWidth + 18
                    radius: 6
                    color: isActive ? win.accent : (segMouse.containsMouse ? win.bgHover : "transparent")
                    Behavior on color { ColorAnimation { duration: 110 } }

                    QQC2.Label {
                        id: segLbl
                        anchors.centerIn: parent
                        text: modelData.label
                        color: isActive ? "#061018" : win.textSecondary
                        font.pixelSize: 11
                        font.weight: isActive ? Font.DemiBold : Font.Medium
                    }

                    MouseArea {
                        id: segMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: sseg.selected(modelData.key)
                    }
                }
            }
        }
    }

    component StudioSlider: ColumnLayout {
        id: sSl
        property string label: ""
        property real value: 0
        property real from: 0
        property real to: 1
        property real stepSize: 0.01
        property string valueText: ""
        signal movedValue(real v)

        Layout.fillWidth: true
        Layout.minimumWidth: 110
        spacing: 4

        RowLayout {
            Layout.fillWidth: true
            QQC2.Label {
                text: sSl.label
                color: win.textSecondary
                font.pixelSize: 10
                font.weight: Font.Medium
                Layout.fillWidth: true
            }
            QQC2.Label {
                text: sSl.valueText
                color: win.textPrimary
                font.pixelSize: 10
                font.family: "monospace"
            }
        }

        QQC2.Slider {
            id: slCtrl
            Layout.fillWidth: true
            from: sSl.from
            to: sSl.to
            stepSize: sSl.stepSize
            value: sSl.value
            onMoved: sSl.movedValue(value)

            background: Rectangle {
                x: slCtrl.leftPadding
                y: slCtrl.topPadding + slCtrl.availableHeight / 2 - height / 2
                width: slCtrl.availableWidth
                height: 2
                radius: 1
                color: win.hairline

                Rectangle {
                    width: slCtrl.visualPosition * parent.width
                    height: parent.height
                    radius: 1
                    color: win.accent
                }
            }

            handle: Rectangle {
                x: slCtrl.leftPadding + slCtrl.visualPosition * (slCtrl.availableWidth - width)
                y: slCtrl.topPadding + slCtrl.availableHeight / 2 - height / 2
                width: slCtrl.hovered || slCtrl.pressed ? 12 : 10
                height: width
                radius: width / 2
                color: slCtrl.pressed ? win.accent : "#EAF2FA"
                border.width: 1
                border.color: win.accent
                Behavior on width { NumberAnimation { duration: 80 } }
            }
        }
    }

    component EffectCard: Rectangle {
        id: eCard
        property int effectId: 0
        property string effectName: ""
        property bool isSelected: false
        property bool isEnabled: true
        signal selectEffect()
        signal previewEffect()
        signal toggleEnabled()

        Layout.fillWidth: true
        implicitHeight: 96
        radius: 10
        opacity: isEnabled ? 1.0 : 0.45
        color: isSelected ? "#162436" : (cardArea.containsMouse ? win.bgHover : win.bgCard)
        border.width: 1
        border.color: isSelected ? win.accent : win.hairline
        Behavior on color { ColorAnimation { duration: 120 } }
        Behavior on border.color { ColorAnimation { duration: 120 } }

        MouseArea {
            id: cardArea
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: eCard.selectEffect()
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 8
            spacing: 6

            // Compact top visual thumbnail strip
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 38
                radius: 6
                clip: true
                color: "#090D14"
                border.width: 1
                border.color: eCard.isSelected ? win.accentBorder : win.hairline

                Canvas {
                    anchors.fill: parent
                    onPaint: {
                        var ctx = getContext("2d")
                        var w = width
                        var h = height
                        ctx.clearRect(0, 0, w, h)
                        var id = eCard.effectId
                        ctx.lineWidth = 1.4
                        if (id === 0) {
                            for (var c = 6; c < w; c += 9) {
                                ctx.strokeStyle = (c % 18 === 6) ? "#36D399" : "#1B6B4E"
                                ctx.beginPath(); ctx.moveTo(c, 4 + (c % 5)); ctx.lineTo(c, h - 4 - (c % 6)); ctx.stroke()
                            }
                        } else if (id === 1) {
                            var cols = ["#19B9F5", "#A855F7", "#38BDF8"]
                            for (var r = 6; r < h - 4; r += 7) {
                                ctx.fillStyle = cols[(r / 7) % 3]
                                ctx.fillRect(10 + (r % 14), r, w - 28, 2.5)
                            }
                        } else if (id === 2 || id === 9 || id === 23) {
                            for (var y = 6; y < h - 4; y += 7) {
                                for (var x = 8; x < w - 6; x += 10) {
                                    ctx.fillStyle = ((x + y) % 20 === 0) ? "#19B9F5" : "#4A607A"
                                    ctx.fillRect(x, y, id === 23 ? 4.5 : 2.5, id === 23 ? 3.5 : 2.5)
                                }
                            }
                        } else if (id === 3 || id === 20 || id === 21) {
                            for (var y2 = 6; y2 < h - 4; y2 += 6) {
                                ctx.strokeStyle = (y2 === 18) ? "#19B9F5" : "#2A435E"
                                ctx.beginPath(); ctx.moveTo(6, y2); ctx.lineTo(w - 6, y2); ctx.stroke()
                            }
                        } else if (id === 4 || id === 18 || id === 19) {
                            for (var x2 = 8; x2 < w - 6; x2 += 9) {
                                ctx.strokeStyle = (x2 === 35 || x2 === 44) ? "#19B9F5" : "#2A435E"
                                ctx.beginPath(); ctx.moveTo(x2, 4); ctx.lineTo(x2, h - 4); ctx.stroke()
                            }
                        } else if (id === 5 || id === 13 || id === 14) {
                            ctx.strokeStyle = "#19B9F5"
                            for (var wy = 10; wy <= 28; wy += 9) {
                                ctx.beginPath()
                                for (var wx = 6; wx <= w - 6; wx += 4) {
                                    var yy = wy + Math.sin(wx * 0.22 + wy) * 3.5
                                    if (wx === 6) ctx.moveTo(wx, yy); else ctx.lineTo(wx, yy)
                                }
                                ctx.stroke()
                            }
                        } else if (id === 6 || id === 15 || id === 16) {
                            ctx.strokeStyle = "#19B9F5"
                            for (var a = 0; a < 8; a++) {
                                var ang = a * Math.PI / 4
                                ctx.beginPath()
                                ctx.moveTo(w / 2, h / 2)
                                ctx.lineTo(w / 2 + Math.cos(ang) * 20, h / 2 + Math.sin(ang) * 14)
                                ctx.stroke()
                            }
                        } else if (id === 8) {
                            for (var my = 5; my < h - 5; my += 9) {
                                for (var mx = 8; mx < w - 8; mx += 14) {
                                    ctx.fillStyle = ((mx + my) % 2 === 0) ? "#19B9F5" : "#263344"
                                    ctx.fillRect(mx, my, 10, 6)
                                }
                            }
                        } else if (id === 10 || id === 11 || id === 22) {
                            ctx.strokeStyle = "#19B9F5"
                            ctx.strokeRect(w / 2 - 18, h / 2 - 10, 36, 20)
                            ctx.strokeStyle = "#4A607A"
                            ctx.strokeRect(w / 2 - 9, h / 2 - 5, 18, 10)
                        } else if (id === 17) {
                            ctx.strokeStyle = "#19B9F5"
                            ctx.beginPath(); ctx.moveTo(10, h - 5); ctx.lineTo(w - 10, 5); ctx.stroke()
                            ctx.strokeStyle = "#2A435E"
                            ctx.beginPath(); ctx.moveTo(22, h - 5); ctx.lineTo(w - 6, 11); ctx.stroke()
                        } else {
                            ctx.fillStyle = "#19B9F5"
                            ctx.font = "bold 12px monospace"
                            ctx.fillText(id === 12 ? "◐  Fade" : "# @ * %", w / 2 - 22, h / 2 + 4)
                        }
                    }
                }

                // Hover preview badge inside thumbnail
                Rectangle {
                    visible: cardArea.containsMouse || prevBtnArea.containsMouse
                    anchors { right: parent.right; bottom: parent.bottom; margins: 4 }
                    width: 22
                    height: 20
                    radius: 5
                    color: prevBtnArea.containsMouse ? win.accent : "#CC0A0E14"
                    border.width: 1
                    border.color: prevBtnArea.containsMouse ? win.accent : win.hairline

                    QQC2.Label {
                        anchors.centerIn: parent
                        text: "▶"
                        color: prevBtnArea.containsMouse ? "#061018" : win.textPrimary
                        font.pixelSize: 8
                    }
                    MouseArea {
                        id: prevBtnArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: eCard.previewEffect()
                    }
                }
            }

            // Full non-truncated effect name + status & checkmark/enable control
            RowLayout {
                Layout.fillWidth: true
                spacing: 6

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    QQC2.Label {
                        text: eCard.effectName
                        color: win.textPrimary
                        font.pixelSize: 11
                        font.weight: eCard.isSelected ? Font.DemiBold : Font.Medium
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }
                    QQC2.Label {
                        text: eCard.isSelected ? "Selected" : (eCard.isEnabled ? "Enabled" : "Disabled")
                        color: eCard.isSelected ? win.accent : win.textMuted
                        font.pixelSize: 9
                    }
                }

                Rectangle {
                    width: 18
                    height: 18
                    radius: 9
                    color: eCard.isSelected ? win.accent : (eCard.isEnabled ? "#1A19B9F5" : "transparent")
                    border.width: 1
                    border.color: eCard.isSelected ? win.accent : (eCard.isEnabled ? win.accentBorder : win.hairline)

                    QQC2.Label {
                        visible: eCard.isSelected
                        anchors.centerIn: parent
                        text: "✓"
                        color: "#061018"
                        font.pixelSize: 10
                        font.weight: Font.Bold
                    }
                    Rectangle {
                        visible: !eCard.isSelected
                        anchors.centerIn: parent
                        width: 6
                        height: 6
                        radius: 3
                        color: eCard.isEnabled ? win.accent : win.textDisabled
                    }
                    QQC2.ToolTip.visible: enArea.containsMouse
                    QQC2.ToolTip.text: eCard.isEnabled ? "Exclude from Random/Shuffle" : "Include in Random/Shuffle"
                    QQC2.ToolTip.delay: 250

                    MouseArea {
                        id: enArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: eCard.toggleEnabled()
                    }
                }
            }
        }
    }

    TransitionEngine {
        id: previewEngine
        selectionMode: win.transitionMode
        selectedEffectId: win.transitionSelectedId
        disabledEffectsCsv: win.transitionDisabledIds
        repeatPolicy: win.transitionRepeatPolicy
        directionMode: win.transitionDirection
        restrictExpensive: win.transitionRestrictExpensive
        customPresetsJson: win.transitionCustomPresetsJson
    }

    // 1. FULL-SCREEN LIVE ASCII PREVIEW (never runs desktop transitions)
    AsciiSurface {
        id: livePreview
        anchors.fill: parent
        bridgeHost: false
        syncBridgeConfig: false
        transitionsAllowed: false
        transitionsEnabled: win.transitionsEnabled
        transitionDurationMs: win.transitionDurationMs
        transitionMode: win.transitionMode
        transitionSelectedId: win.transitionSelectedId
        transitionIntensity: win.transitionIntensity
        transitionEasing: win.transitionEasing
        transitionQuality: win.transitionQuality
        transitionDisabledIds: win.transitionDisabledIds
        transitionOnStartup: win.transitionOnStartup
        transitionOnManual: win.transitionOnManual
        transitionRepeatPolicy: win.transitionRepeatPolicy
        transitionDirection: win.transitionDirection
        transitionDelayMs: win.transitionDelayMs
        transitionSpeed: win.transitionSpeed
        transitionStrength: win.transitionStrength
        transitionBackgroundFade: win.transitionBackgroundFade
        transitionEdgeSoftness: win.transitionEdgeSoftness
        transitionNoiseIntensity: win.transitionNoiseIntensity
        transitionDistortion: win.transitionDistortion
        transitionZoomIntensity: win.transitionZoomIntensity
        transitionMovementIntensity: win.transitionMovementIntensity
        transitionColorBlend: win.transitionColorBlend
        transitionParticleDensity: win.transitionParticleDensity
        transitionWaveFrequency: win.transitionWaveFrequency
        transitionQualityMode: win.transitionQualityMode
        transitionRestrictExpensive: win.transitionRestrictExpensive
        videoPath: win.videoPath
        charSize: win.charSize
        density: win.density
        contrast: win.contrast
        brightness: win.brightness
        gamma: win.gamma
        edgeBoost: win.edgeBoost
        scanlines: win.scanlines
        scanlineIntensity: win.scanlineIntensity
        rampPreset: win.rampPreset
        customChars: win.customChars
        fontFamily: win.fontFamily
        renderQuality: win.renderQuality
        fitMode: win.fitMode
        playbackRate: win.playbackRate
        paused: win.paused
        loopPlayback: win.loopPlayback
        volume: win.volume
        muted: win.muted
    }

    // Subtle loading overlay during preview video switch
    Rectangle {
        anchors.centerIn: parent
        visible: livePreview.isSwitchingVideo && livePreview.activeErrorText.length === 0
        implicitWidth: loadRow.implicitWidth + 24
        implicitHeight: 34
        radius: win.controlRadius
        color: win.pillBg
        border.width: 1
        border.color: win.hairline

        RowLayout {
            id: loadRow
            anchors.centerIn: parent
            spacing: 8
            Rectangle { width: 6; height: 6; radius: 3; color: win.accent }
            QQC2.Label { text: "Loading preview…"; color: win.textPrimary; font.pixelSize: 11 }
        }
    }

    // Error overlay
    Rectangle {
        anchors.centerIn: parent
        z: 10
        visible: win.validationError.length > 0 || livePreview.activeErrorText.length > 0
        width: Math.min(parent.width - 64, 460)
        implicitHeight: errCol.implicitHeight + 28
        radius: win.panelRadius
        color: "#EB12080A"
        border.width: 1
        border.color: "#66EF4444"

        ColumnLayout {
            id: errCol
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 16 }
            spacing: 10
            QQC2.Label {
                text: win.validationError.length > 0 ? win.validationError : livePreview.activeErrorText
                color: "#FCA5A5"
                font.pixelSize: 12
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
            }
            RowLayout {
                spacing: 8
                StudioBtn { label: "Browse Video"; primary: true; onClicked: fileDialog.open() }
                StudioBtn { label: "Dismiss"; onClicked: win.validationError = "" }
            }
        }
    }

    // 2. TOP-LEFT COMPACT FLOATING IDENTITY
    Rectangle {
        anchors { left: parent.left; top: parent.top; margins: 18 }
        implicitWidth: idRow.implicitWidth + 20
        implicitHeight: 30
        radius: win.controlRadius
        color: win.pillBg
        border.width: 1
        border.color: win.hairline

        RowLayout {
            id: idRow
            anchors.centerIn: parent
            spacing: 8

            Rectangle {
                width: 6
                height: 6
                radius: 3
                color: livePreview.playing ? win.successColor : win.textMuted
            }

            QQC2.Label {
                text: win.hasPendingWallpaper
                    ? ("Pending: " + atlas.videoDisplayName(win.videoPath))
                    : atlas.videoDisplayName(win.videoPath)
                color: win.hasPendingWallpaper ? "#FBBF24" : win.textPrimary
                font.pixelSize: 11
                font.weight: Font.Medium
                elide: Text.ElideMiddle
                Layout.maximumWidth: Math.min(340, win.width * 0.35)
            }

            Rectangle { width: 1; height: 10; color: win.hairline }

            QQC2.Label {
                text: win.profileDirty
                    ? "Modified"
                    : (win.profileMode === "custom" ? "Custom" : "Auto")
                color: win.profileDirty
                    ? "#FBBF24"
                    : (win.profileMode === "custom" ? win.successColor : win.accent)
                font.pixelSize: 10
                font.weight: Font.Medium
            }
        }
    }

    // 3. TOP-RIGHT MINIMAL ICON ACTIONS (Hide Controls & Exit)
    RowLayout {
        anchors { right: parent.right; top: parent.top; margins: 18 }
        spacing: 6

        StudioBtn {
            iconText: win.panelVisible ? "◫" : "◉"
            label: win.compactMode ? "" : (win.panelVisible ? "Hide Controls" : "Controls")
            tooltipText: win.panelVisible ? "Hide Controls (H)" : "Show Controls (H)"
            opaqueBlack: true
            onClicked: win.panelVisible = !win.panelVisible
        }
        StudioBtn {
            iconText: "✕"
            label: win.compactMode ? "" : "Exit"
            tooltipText: "Exit Settings Studio (Esc)"
            opaqueBlack: true
            onClicked: win.close()
        }
    }

    // 4. UNIFIED FIVE-TAB FLOATING CONTROL DOCK
    Rectangle {
        id: bottomDock
        objectName: "bottomDock"
        visible: win.panelVisible
        opacity: win.panelVisible ? 1.0 : 0.0
        Behavior on opacity { NumberAnimation { duration: 160 } }
        Behavior on height { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
        anchors {
            horizontalCenter: parent.horizontalCenter
            bottom: parent.bottom
            bottomMargin: 20
        }
        width: Math.min(parent.width - 32, 1120)
        height: {
            if (!win.dockExpanded) return 48
            if (win.activeTab === "transitions") return Math.min(parent.height - 92, 540)
            return Math.min(parent.height - 92, Math.max(190, tabStack.implicitHeight + 76))
        }
        clip: true
        radius: win.panelRadius
        color: win.bgDock
        border.width: 1
        border.color: win.hairline

        MouseArea { anchors.fill: parent }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            // DOCK NAVIGATION HEADER (Always visible: General | Wallpaper | Transitions | Advanced | Apply)
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 48
                color: win.bgSecondary
                radius: win.panelRadius

                Rectangle {
                    visible: win.dockExpanded
                    anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                    height: win.panelRadius
                    color: parent.color
                }
                Rectangle {
                    visible: win.dockExpanded
                    anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                    height: 1
                    color: win.hairline
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 12
                    anchors.rightMargin: 12
                    spacing: 4

                    Repeater {
                        model: [
                            { key: "general", label: "General", icon: "◐" },
                            { key: "wallpaper", label: "Wallpaper", icon: "▣" },
                            { key: "transitions", label: "Transitions", icon: "✦" },
                            { key: "advanced", label: "Advanced", icon: "⚙" },
                            { key: "apply", label: "Apply", icon: "✓" }
                        ]
                        Rectangle {
                            required property var modelData
                            readonly property bool isTabActive: win.activeTab === modelData.key
                            readonly property bool showPendingDot: modelData.key === "apply" && win.hasPendingWallpaper
                            Layout.preferredHeight: 32
                            implicitWidth: tabRow.implicitWidth + 24
                            radius: win.controlRadius
                            color: isTabActive ? win.accentSoft : (tabMouse.containsMouse ? win.bgHover : "transparent")
                            border.width: isTabActive ? 1 : 0
                            border.color: isTabActive ? win.accentBorder : "transparent"
                            Behavior on color { ColorAnimation { duration: 130 } }

                            RowLayout {
                                id: tabRow
                                anchors.centerIn: parent
                                spacing: 6

                                QQC2.Label {
                                    text: modelData.icon
                                    color: isTabActive ? win.accent : win.textSecondary
                                    font.pixelSize: 11
                                }
                                QQC2.Label {
                                    text: modelData.label
                                    color: isTabActive ? win.textPrimary : win.textSecondary
                                    font.pixelSize: 11
                                    font.weight: isTabActive ? Font.DemiBold : Font.Medium
                                }
                                Rectangle {
                                    visible: showPendingDot
                                    width: 6
                                    height: 6
                                    radius: 3
                                    color: "#FBBF24"
                                }
                            }

                            MouseArea {
                                id: tabMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    win.activeTab = modelData.key
                                    if (!win.dockExpanded) win.dockExpanded = true
                                }
                            }
                        }
                    }

                    Item { Layout.fillWidth: true }

                    QQC2.Label {
                        visible: win.statusNote.length > 0 && !win.compactMode
                        text: win.statusNote
                        color: win.textSecondary
                        font.pixelSize: 10
                        Layout.rightMargin: 6
                    }

                    StudioBtn {
                        iconText: win.dockExpanded ? "▾" : "▴"
                        tooltipText: win.dockExpanded ? "Collapse Dock" : "Expand Dock"
                        onClicked: win.dockExpanded = !win.dockExpanded
                    }
                }
            }

            // SELECTED TAB CONTENT
            Item {
                id: tabStack
                visible: win.dockExpanded
                Layout.fillWidth: true
                Layout.fillHeight: true
                implicitHeight: {
                    if (win.activeTab === "general") return generalTab.implicitHeight + 28
                    if (win.activeTab === "wallpaper") return wallpaperTab.implicitHeight + 28
                    if (win.activeTab === "advanced") return advancedTab.implicitHeight + 28
                    if (win.activeTab === "apply") return applyTab.implicitHeight + 28
                    return 420
                }

                // TAB 1: GENERAL (Brightness, Contrast, Gamma, Density, Edge, Character Size + Ramp & Font)
                ColumnLayout {
                    id: generalTab
                    objectName: "generalTabPanel"
                    visible: win.activeTab === "general"
                    opacity: visible ? 1.0 : 0.0
                    Behavior on opacity { NumberAnimation { duration: 170 } }
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 16 }
                    spacing: 14

                    GridLayout {
                        Layout.fillWidth: true
                        columns: win.width >= 1400 ? 6 : (win.width >= 860 ? 3 : 2)
                        columnSpacing: 16
                        rowSpacing: 12

                        StudioSlider {
                            label: "Brightness"
                            from: -0.6; to: 0.6; stepSize: 0.02
                            value: win.brightness
                            valueText: (win.brightness >= 0 ? "+" : "") + win.brightness.toFixed(2)
                            onMovedValue: function(v) { win.brightness = v; win.markUserEdit() }
                        }
                        StudioSlider {
                            label: "Contrast"
                            from: 0.4; to: 3.0; stepSize: 0.05
                            value: win.contrast
                            valueText: win.contrast.toFixed(2)
                            onMovedValue: function(v) { win.contrast = v; win.markUserEdit() }
                        }
                        StudioSlider {
                            label: "Gamma"
                            from: 0.35; to: 2.5; stepSize: 0.05
                            value: win.gamma
                            valueText: win.gamma.toFixed(2)
                            onMovedValue: function(v) { win.gamma = v; win.markUserEdit() }
                        }
                        StudioSlider {
                            label: "Density"
                            from: 0.3; to: 2.2; stepSize: 0.05
                            value: win.density
                            valueText: win.density.toFixed(2)
                            onMovedValue: function(v) { win.density = v; win.markUserEdit() }
                        }
                        StudioSlider {
                            label: "Edge Boost"
                            from: 0.0; to: 1.0; stepSize: 0.02
                            value: win.edgeBoost
                            valueText: Math.round(win.edgeBoost * 100) + "%"
                            onMovedValue: function(v) { win.edgeBoost = v; win.markUserEdit() }
                        }
                        StudioSlider {
                            label: "Character Size"
                            from: 5; to: 28; stepSize: 1
                            value: win.charSize
                            valueText: win.charSize + "px"
                            onMovedValue: function(v) { win.charSize = Math.round(v); win.markUserEdit() }
                        }
                    }

                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: win.hairline }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 12

                        QQC2.Label { text: "Ramp"; color: win.textSecondary; font.pixelSize: 11 }
                        QQC2.ComboBox {
                            model: ["anime", "compact", "dense", "minimal", "symbols", "custom"]
                            currentIndex: Math.max(0, model.indexOf(win.rampPreset))
                            Layout.preferredWidth: 120
                            onActivated: { win.rampPreset = currentText; win.markUserEdit() }
                        }

                        QQC2.Label { text: "Font"; color: win.textSecondary; font.pixelSize: 11 }
                        QQC2.ComboBox {
                            model: atlas.monospaceFonts
                            currentIndex: Math.max(0, model.indexOf(win.fontFamily))
                            Layout.preferredWidth: 180
                            onActivated: { win.fontFamily = currentText; win.markUserEdit() }
                        }

                        QQC2.TextField {
                            visible: win.rampPreset === "custom"
                            Layout.fillWidth: true
                            text: win.customChars
                            placeholderText: "Custom ASCII ramp characters (dark → light)"
                            color: win.textPrimary
                            onTextEdited: { win.customChars = text; win.markUserEdit() }
                        }

                        Item { visible: win.rampPreset !== "custom"; Layout.fillWidth: true }
                    }
                }

                // TAB 2: WALLPAPER (Browse, Selected Info, Per-Video Profile Auto / Save / Reset)
                ColumnLayout {
                    id: wallpaperTab
                    objectName: "wallpaperTabPanel"
                    visible: win.activeTab === "wallpaper"
                    opacity: visible ? 1.0 : 0.0
                    Behavior on opacity { NumberAnimation { duration: 170 } }
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 16 }
                    spacing: 14

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 14

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            QQC2.Label {
                                text: win.hasPendingWallpaper ? "Pending Wallpaper Selection" : "Current Active Wallpaper"
                                color: win.hasPendingWallpaper ? "#FBBF24" : win.textSecondary
                                font.pixelSize: 10
                                font.weight: Font.Medium
                            }
                            QQC2.Label {
                                text: atlas.videoDisplayName(win.videoPath)
                                color: win.textPrimary
                                font.pixelSize: 14
                                font.weight: Font.DemiBold
                                elide: Text.ElideMiddle
                                Layout.fillWidth: true
                            }
                            QQC2.Label {
                                text: win.videoPath.length > 0 ? win.videoPath : "Samurai (Default)"
                                color: win.textMuted
                                font.pixelSize: 10
                                elide: Text.ElideMiddle
                                Layout.fillWidth: true
                            }
                            QQC2.Label {
                                readonly property var meta: win.selectedVideoMeta
                                visible: meta && meta.valid === true
                                text: {
                                    if (!meta || !meta.valid) return ""
                                    const container = (meta.container || "").split(",")[0].toUpperCase()
                                    const codec = (meta.codec || "").toUpperCase()
                                    const res = meta.width + "×" + meta.height
                                    const fps = meta.fps > 0 ? (Math.round(meta.fps * 10) / 10 + " fps") : "VFR"
                                    const dur = meta.durationMs > 0 ? ((meta.durationMs / 1000.0).toFixed(1) + "s") : "Live"
                                    const audio = meta.hasAudio ? "Audio" : "No Audio"
                                    return [container, codec, res, fps, dur, audio].filter(function(s) { return s.length > 0 }).join(" • ")
                                }
                                color: win.textSecondary
                                font.pixelSize: 10
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }
                        }

                        StudioBtn {
                            iconText: "⌕"
                            label: "Browse Video"
                            primary: true
                            onClicked: fileDialog.open()
                        }
                    }

                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: win.hairline }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            QQC2.Label {
                                text: "Per-Video Profile • " + (win.profileDirty ? "Modified" : (win.profileMode === "custom" ? "Custom" : "Automatic"))
                                color: win.textPrimary
                                font.pixelSize: 11
                                font.weight: Font.Medium
                            }
                            QQC2.Label {
                                text: "Each video stores its own tuned brightness, contrast, gamma, and density."
                                color: win.textSecondary
                                font.pixelSize: 10
                            }
                        }

                        StudioBtn { label: "Auto"; onClicked: win.handleApplyAuto() }
                        StudioBtn { label: "Save"; active: win.profileDirty; onClicked: win.handleSaveManual() }
                        StudioBtn { label: "Reset"; onClicked: win.handleResetProfile() }
                    }
                }

                // TAB 3: TRANSITIONS (Header, Mode/Duration/Intensity, 24-Effect Gallery, 5 Collapsible Advanced Sections)
                ColumnLayout {
                    id: transitionsTab
                    objectName: "transitionsTabPanel"
                    visible: win.activeTab === "transitions"
                    opacity: visible ? 1.0 : 0.0
                    Behavior on opacity { NumberAnimation { duration: 170 } }
                    anchors.fill: parent
                    anchors.margins: 16
                    spacing: 10

                    // Header
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 12

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            QQC2.Label { text: "Transitions"; color: win.textPrimary; font.pixelSize: 14; font.weight: Font.DemiBold }
                            QQC2.Label { text: "Customize how your desktop transforms between wallpapers."; color: win.textSecondary; font.pixelSize: 10; elide: Text.ElideRight; Layout.fillWidth: true }
                        }

                        StudioBtn {
                            iconText: "▶"
                            label: "Preview"
                            primary: true
                            onClicked: win.previewSelectedTransition(win.transitionSelectedId)
                        }

                        StudioToggle {
                            checked: win.transitionsEnabled
                            onToggled: function(v) {
                                win.transitionsEnabled = v
                                applyDebounce.restart()
                            }
                        }
                    }

                    // Mode + Duration / Intensity
                    GridLayout {
                        Layout.fillWidth: true
                        columns: win.width < 920 ? 1 : 2
                        columnSpacing: 18
                        rowSpacing: 8

                        StudioSegmented {
                            currentKey: win.transitionMode
                            options: [
                                { key: "shuffle", label: "Shuffle" },
                                { key: "random", label: "Random" },
                                { key: "selected", label: "Selected Effect" }
                            ]
                            onSelected: function(k) {
                                win.transitionMode = k
                                applyDebounce.restart()
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 14
                            StudioSlider {
                                label: "Duration"
                                from: 300; to: 3000; stepSize: 50
                                value: win.transitionDurationMs
                                valueText: Math.round(win.transitionDurationMs) + " ms"
                                onMovedValue: function(v) {
                                    win.transitionDurationMs = Math.round(v)
                                    applyDebounce.restart()
                                }
                            }
                            StudioSlider {
                                label: "Intensity"
                                from: 0.25; to: 2.0; stepSize: 0.05
                                value: win.transitionIntensity
                                valueText: Math.round(win.transitionIntensity * 100) + "%"
                                onMovedValue: function(v) {
                                    win.transitionIntensity = v
                                    applyDebounce.restart()
                                }
                            }
                        }
                    }

                    // Wide Responsive 24-Effect Gallery (4-5 cols @1920, 3 cols @1366, 2 cols <1000)
                    QQC2.ScrollView {
                        id: galleryScroll
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.minimumHeight: 110
                        clip: true
                        contentWidth: availableWidth
                        QQC2.ScrollBar.horizontal.policy: QQC2.ScrollBar.AlwaysOff

                        GridLayout {
                            id: galleryGrid
                            objectName: "transitionGalleryGrid"
                            width: Math.max(320, galleryScroll.availableWidth > 0 ? galleryScroll.availableWidth : (transitionsTab.width - 14))
                            columns: win.width >= 1500 ? 5 : (win.width >= 1120 ? 4 : (win.width >= 820 ? 3 : 2))
                            columnSpacing: 10
                            rowSpacing: 10

                            Repeater {
                                model: previewEngine.availableEffects()
                                EffectCard {
                                    required property var modelData
                                    effectId: modelData.id
                                    effectName: modelData.name
                                    isSelected: win.transitionSelectedId === modelData.id
                                    isEnabled: previewEngine.isEffectEnabled(modelData.id)
                                    onSelectEffect: {
                                        win.transitionSelectedId = modelData.id
                                        applyDebounce.restart()
                                    }
                                    onPreviewEffect: {
                                        win.transitionSelectedId = modelData.id
                                        win.previewSelectedTransition(modelData.id)
                                    }
                                    onToggleEnabled: win.toggleTransitionEffectEnabled(modelData.id)
                                }
                            }
                        }
                    }

                    // 5 Collapsible Advanced Sections (all collapsed by default)
                    Flow {
                        Layout.fillWidth: true
                        spacing: 6

                        StudioBtn {
                            iconText: win.advBehaviorOpen ? "▾" : "▸"
                            label: "Behavior"
                            active: win.advBehaviorOpen
                            onClicked: {
                                var next = !win.advBehaviorOpen
                                win.advBehaviorOpen = next; win.advTimingOpen = false; win.advVisualOpen = false; win.advQualityOpen = false; win.advPresetsOpen = false
                            }
                        }
                        StudioBtn {
                            iconText: win.advTimingOpen ? "▾" : "▸"
                            label: "Timing & Motion"
                            active: win.advTimingOpen
                            onClicked: {
                                var next = !win.advTimingOpen
                                win.advTimingOpen = next; win.advBehaviorOpen = false; win.advVisualOpen = false; win.advQualityOpen = false; win.advPresetsOpen = false
                            }
                        }
                        StudioBtn {
                            iconText: win.advVisualOpen ? "▾" : "▸"
                            label: "Visual Effects"
                            active: win.advVisualOpen
                            onClicked: {
                                var next = !win.advVisualOpen
                                win.advVisualOpen = next; win.advBehaviorOpen = false; win.advTimingOpen = false; win.advQualityOpen = false; win.advPresetsOpen = false
                            }
                        }
                        StudioBtn {
                            iconText: win.advQualityOpen ? "▾" : "▸"
                            label: "Performance & Quality"
                            active: win.advQualityOpen
                            onClicked: {
                                var next = !win.advQualityOpen
                                win.advQualityOpen = next; win.advBehaviorOpen = false; win.advTimingOpen = false; win.advVisualOpen = false; win.advPresetsOpen = false
                            }
                        }
                        StudioBtn {
                            iconText: win.advPresetsOpen ? "▾" : "▸"
                            label: "Presets"
                            active: win.advPresetsOpen
                            onClicked: {
                                var next = !win.advPresetsOpen
                                win.advPresetsOpen = next; win.advBehaviorOpen = false; win.advTimingOpen = false; win.advVisualOpen = false; win.advQualityOpen = false
                            }
                        }
                        StudioBtn {
                            label: "Reset All"
                            onClicked: win.resetAllTransitionSettings()
                        }
                    }

                    // Expandable Advanced Drawer
                    Rectangle {
                        visible: win.advBehaviorOpen || win.advTimingOpen || win.advVisualOpen || win.advQualityOpen || win.advPresetsOpen
                        Layout.fillWidth: true
                        Layout.preferredHeight: visible ? Math.min(185, Math.max(115, transitionsTab.height * 0.42)) : 0
                        radius: 10
                        color: win.bgCard
                        border.width: 1
                        border.color: win.hairline

                        QQC2.ScrollView {
                            anchors.fill: parent
                            anchors.margins: 10
                            clip: true
                            contentWidth: availableWidth
                            QQC2.ScrollBar.horizontal.policy: QQC2.ScrollBar.AlwaysOff

                            ColumnLayout {
                                width: Math.max(280, parent.width)
                                spacing: 10

                                // 1. Behavior
                                ColumnLayout {
                                    visible: win.advBehaviorOpen
                                    Layout.fillWidth: true
                                    spacing: 8
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 12
                                        QQC2.Label { text: "Startup Transitions"; color: win.textSecondary; font.pixelSize: 10 }
                                        StudioToggle {
                                            checked: win.transitionOnStartup
                                            onToggled: function(v) { win.transitionOnStartup = v; applyDebounce.restart() }
                                        }
                                        QQC2.Label { text: "Manual Apply Transitions"; color: win.textSecondary; font.pixelSize: 10 }
                                        StudioToggle {
                                            checked: win.transitionOnManual
                                            onToggled: function(v) { win.transitionOnManual = v; applyDebounce.restart() }
                                        }
                                        Item { Layout.fillWidth: true }
                                        StudioBtn { label: "Reset Section"; onClicked: win.resetTransitionSection("behavior") }
                                    }
                                    Flow {
                                        Layout.fillWidth: true
                                        spacing: 10
                                        RowLayout {
                                            spacing: 6
                                            QQC2.Label { text: "Repeat"; color: win.textSecondary; font.pixelSize: 10 }
                                            StudioSegmented {
                                                currentKey: win.transitionRepeatPolicy
                                                options: [
                                                    { key: "avoid_previous", label: "Avoid Previous" },
                                                    { key: "avoid_last_two", label: "Avoid Last 2" },
                                                    { key: "allow", label: "Allow" }
                                                ]
                                                onSelected: function(k) { win.transitionRepeatPolicy = k; applyDebounce.restart() }
                                            }
                                        }
                                        RowLayout {
                                            spacing: 6
                                            opacity: previewEngine.supportsDirection(win.transitionSelectedId) ? 1.0 : 0.45
                                            enabled: previewEngine.supportsDirection(win.transitionSelectedId)
                                            QQC2.Label { text: "Direction"; color: win.textSecondary; font.pixelSize: 10 }
                                            StudioSegmented {
                                                currentKey: win.transitionDirection
                                                options: [
                                                    { key: "forward", label: "Forward" },
                                                    { key: "reverse", label: "Reverse" },
                                                    { key: "random", label: "Random" }
                                                ]
                                                onSelected: function(k) { win.transitionDirection = k; applyDebounce.restart() }
                                            }
                                        }
                                    }
                                }

                                // 2. Timing & Motion
                                ColumnLayout {
                                    visible: win.advTimingOpen
                                    Layout.fillWidth: true
                                    spacing: 8
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 10
                                        QQC2.Label { text: "Easing"; color: win.textSecondary; font.pixelSize: 10 }
                                        QQC2.ComboBox {
                                            model: ["InOutCubic", "Linear", "InCubic", "OutCubic", "InOutSine", "OutBack"]
                                            currentIndex: Math.max(0, model.indexOf(win.transitionEasing))
                                            Layout.preferredWidth: 128
                                            onActivated: { win.transitionEasing = currentText; applyDebounce.restart() }
                                        }
                                        Item { Layout.fillWidth: true }
                                        StudioBtn { label: "Reset Section"; onClicked: win.resetTransitionSection("timing") }
                                    }
                                    GridLayout {
                                        Layout.fillWidth: true
                                        columns: win.width < 960 ? 2 : 4
                                        columnSpacing: 12
                                        rowSpacing: 8
                                        StudioSlider {
                                            label: "Duration"
                                            from: 300; to: 3000; stepSize: 50
                                            value: win.transitionDurationMs
                                            valueText: Math.round(win.transitionDurationMs) + " ms"
                                            onMovedValue: function(v) { win.transitionDurationMs = Math.round(v); applyDebounce.restart() }
                                        }
                                        StudioSlider {
                                            label: "Start Delay"
                                            from: 0; to: 1500; stepSize: 50
                                            value: win.transitionDelayMs
                                            valueText: Math.round(win.transitionDelayMs) + " ms"
                                            onMovedValue: function(v) { win.transitionDelayMs = Math.round(v); applyDebounce.restart() }
                                        }
                                        StudioSlider {
                                            label: "Speed"
                                            from: 0.5; to: 2.0; stepSize: 0.05
                                            value: win.transitionSpeed
                                            valueText: win.transitionSpeed.toFixed(2) + "x"
                                            onMovedValue: function(v) { win.transitionSpeed = v; applyDebounce.restart() }
                                        }
                                        StudioSlider {
                                            label: "Motion"
                                            from: 0.0; to: 2.0; stepSize: 0.05
                                            value: win.transitionMovementIntensity
                                            valueText: Math.round(win.transitionMovementIntensity * 100) + "%"
                                            onMovedValue: function(v) { win.transitionMovementIntensity = v; applyDebounce.restart() }
                                        }
                                    }
                                }

                                // 3. Visual Effects
                                ColumnLayout {
                                    visible: win.advVisualOpen
                                    Layout.fillWidth: true
                                    spacing: 8
                                    RowLayout {
                                        Layout.fillWidth: true
                                        QQC2.Label { text: "Shader Visual Parameters"; color: win.textSecondary; font.pixelSize: 10; font.weight: Font.DemiBold }
                                        Item { Layout.fillWidth: true }
                                        StudioBtn { label: "Reset Section"; onClicked: win.resetTransitionSection("visual") }
                                    }
                                    GridLayout {
                                        Layout.fillWidth: true
                                        columns: win.width < 960 ? 2 : 5
                                        columnSpacing: 12
                                        rowSpacing: 8
                                        StudioSlider { label: "Strength"; from: 0.25; to: 2.0; stepSize: 0.05; value: win.transitionStrength; valueText: Math.round(win.transitionStrength * 100) + "%"; onMovedValue: function(v) { win.transitionStrength = v; applyDebounce.restart() } }
                                        StudioSlider { label: "Bg Fade"; from: 0.0; to: 1.0; stepSize: 0.05; value: win.transitionBackgroundFade; valueText: Math.round(win.transitionBackgroundFade * 100) + "%"; onMovedValue: function(v) { win.transitionBackgroundFade = v; applyDebounce.restart() } }
                                        StudioSlider { label: "Edge Soft"; from: 0.0; to: 1.0; stepSize: 0.05; value: win.transitionEdgeSoftness; valueText: Math.round(win.transitionEdgeSoftness * 100) + "%"; onMovedValue: function(v) { win.transitionEdgeSoftness = v; applyDebounce.restart() } }
                                        StudioSlider { label: "Noise/Glitch"; from: 0.0; to: 2.0; stepSize: 0.05; value: win.transitionNoiseIntensity; valueText: Math.round(win.transitionNoiseIntensity * 100) + "%"; onMovedValue: function(v) { win.transitionNoiseIntensity = v; applyDebounce.restart() } }
                                        StudioSlider { label: "Distortion"; from: 0.0; to: 2.0; stepSize: 0.05; value: win.transitionDistortion; valueText: Math.round(win.transitionDistortion * 100) + "%"; onMovedValue: function(v) { win.transitionDistortion = v; applyDebounce.restart() } }
                                        StudioSlider { label: "Zoom/Radial"; from: 0.0; to: 2.0; stepSize: 0.05; value: win.transitionZoomIntensity; valueText: Math.round(win.transitionZoomIntensity * 100) + "%"; onMovedValue: function(v) { win.transitionZoomIntensity = v; applyDebounce.restart() } }
                                        StudioSlider { label: "Movement"; from: 0.0; to: 2.0; stepSize: 0.05; value: win.transitionMovementIntensity; valueText: Math.round(win.transitionMovementIntensity * 100) + "%"; onMovedValue: function(v) { win.transitionMovementIntensity = v; applyDebounce.restart() } }
                                        StudioSlider { label: "Color Blend"; from: 0.0; to: 1.0; stepSize: 0.05; value: win.transitionColorBlend; valueText: Math.round(win.transitionColorBlend * 100) + "%"; onMovedValue: function(v) { win.transitionColorBlend = v; applyDebounce.restart() } }
                                        StudioSlider { label: "Particles"; from: 0.25; to: 2.0; stepSize: 0.05; value: win.transitionParticleDensity; valueText: Math.round(win.transitionParticleDensity * 100) + "%"; onMovedValue: function(v) { win.transitionParticleDensity = v; applyDebounce.restart() } }
                                        StudioSlider { label: "Wave Freq"; from: 0.25; to: 2.0; stepSize: 0.05; value: win.transitionWaveFrequency; valueText: Math.round(win.transitionWaveFrequency * 100) + "%"; onMovedValue: function(v) { win.transitionWaveFrequency = v; applyDebounce.restart() } }
                                    }
                                }

                                // 4. Performance & Quality
                                ColumnLayout {
                                    visible: win.advQualityOpen
                                    Layout.fillWidth: true
                                    spacing: 8
                                    Flow {
                                        Layout.fillWidth: true
                                        spacing: 12
                                        RowLayout {
                                            spacing: 6
                                            QQC2.Label { text: "Mode"; color: win.textSecondary; font.pixelSize: 10 }
                                            StudioSegmented {
                                                currentKey: win.transitionQualityMode
                                                options: [
                                                    { key: "auto", label: "Auto" },
                                                    { key: "manual", label: "Manual" }
                                                ]
                                                onSelected: function(k) { win.transitionQualityMode = k; applyDebounce.restart() }
                                            }
                                        }
                                        RowLayout {
                                            spacing: 6
                                            enabled: win.transitionQualityMode === "manual"
                                            opacity: enabled ? 1.0 : 0.45
                                            QQC2.Label { text: "Quality"; color: win.textSecondary; font.pixelSize: 10 }
                                            StudioSegmented {
                                                currentKey: String(win.transitionQuality)
                                                options: [
                                                    { key: "0", label: "Performance" },
                                                    { key: "1", label: "Balanced" },
                                                    { key: "2", label: "High Quality" }
                                                ]
                                                onSelected: function(k) { win.transitionQuality = Number(k); applyDebounce.restart() }
                                            }
                                        }
                                        RowLayout {
                                            spacing: 6
                                            QQC2.Label { text: "Restrict Expensive Effects"; color: win.textSecondary; font.pixelSize: 10 }
                                            StudioToggle {
                                                checked: win.transitionRestrictExpensive
                                                onToggled: function(v) { win.transitionRestrictExpensive = v; applyDebounce.restart() }
                                            }
                                        }
                                        StudioBtn { label: "Reset Section"; onClicked: win.resetTransitionSection("quality") }
                                    }
                                }

                                // 5. Presets
                                ColumnLayout {
                                    visible: win.advPresetsOpen
                                    Layout.fillWidth: true
                                    spacing: 8
                                    Flow {
                                        Layout.fillWidth: true
                                        spacing: 6
                                        QQC2.Label { text: "Built-In:"; color: win.textSecondary; font.pixelSize: 10; verticalAlignment: Text.AlignVCenter }
                                        Repeater {
                                            model: previewEngine.builtInPresetNames()
                                            StudioBtn {
                                                required property var modelData
                                                label: modelData
                                                active: win.transitionActivePreset === modelData
                                                onClicked: {
                                                    var cfg = previewEngine.builtInPresetConfig(modelData)
                                                    win.applyTransitionSettingsMap(cfg)
                                                    win.showNote("Applied preset: " + modelData)
                                                }
                                            }
                                        }
                                    }
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 8
                                        QQC2.TextField {
                                            id: customPresetNameInput
                                            placeholderText: "Custom preset name..."
                                            Layout.preferredWidth: 180
                                            color: win.textPrimary
                                            font.pixelSize: 11
                                        }
                                        StudioBtn {
                                            label: "Save Preset"
                                            primary: true
                                            onClicked: {
                                                var name = customPresetNameInput.text.trim()
                                                if (!name.length || previewEngine.isBuiltInPreset(name)) {
                                                    win.showNote("Enter a unique non-built-in preset name")
                                                    return
                                                }
                                                if (previewEngine.saveCustomPreset(name, win.currentTransitionSettingsMap())) {
                                                    win.transitionCustomPresetsJson = previewEngine.customPresetsJson
                                                    win.transitionActivePreset = name
                                                    customPresetNameInput.text = ""
                                                    applyDebounce.restart()
                                                    win.showNote("Saved preset: " + name)
                                                }
                                            }
                                        }
                                        Repeater {
                                            model: previewEngine.customPresetNames()
                                            RowLayout {
                                                required property var modelData
                                                spacing: 4
                                                StudioBtn {
                                                    label: modelData
                                                    active: win.transitionActivePreset === modelData
                                                    onClicked: {
                                                        win.applyTransitionSettingsMap(previewEngine.customPresetConfig(modelData))
                                                        win.showNote("Applied custom preset: " + modelData)
                                                    }
                                                }
                                                StudioBtn {
                                                    label: "✎"
                                                    onClicked: win.beginRenameCustomPreset(modelData)
                                                }
                                                StudioBtn {
                                                    label: "✕"
                                                    onClicked: {
                                                        if (previewEngine.deleteCustomPreset(modelData)) {
                                                            win.transitionCustomPresetsJson = previewEngine.customPresetsJson
                                                            if (win.transitionActivePreset === modelData) win.transitionActivePreset = ""
                                                            if (win.renamePresetTarget === modelData) win.cancelRenameCustomPreset()
                                                            applyDebounce.restart()
                                                            win.showNote("Deleted preset: " + modelData)
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    }
                                    RowLayout {
                                        visible: win.renamePresetTarget.length > 0
                                        Layout.fillWidth: true
                                        spacing: 8
                                        QQC2.Label {
                                            text: "Rename '" + win.renamePresetTarget + "':"
                                            color: win.textSecondary
                                            font.pixelSize: 10
                                        }
                                        QQC2.TextField {
                                            id: renamePresetInput
                                            objectName: "renamePresetInput"
                                            placeholderText: "New preset name..."
                                            Layout.preferredWidth: 160
                                            color: win.textPrimary
                                            font.pixelSize: 11
                                        }
                                        StudioBtn {
                                            label: "Save"
                                            primary: true
                                            onClicked: win.confirmRenameCustomPreset(renamePresetInput.text)
                                        }
                                        StudioBtn {
                                            label: "Cancel"
                                            onClicked: win.cancelRenameCustomPreset()
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // TAB 4: ADVANCED (Playback, Rendering Quality/Scanlines/Fit, Login Autostart)
                ColumnLayout {
                    id: advancedTab
                    objectName: "advancedTabPanel"
                    visible: win.activeTab === "advanced"
                    opacity: visible ? 1.0 : 0.0
                    Behavior on opacity { NumberAnimation { duration: 170 } }
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 16 }
                    spacing: 14

                    // Playback Group
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10

                        QQC2.Label { text: "Playback"; color: win.textSecondary; font.pixelSize: 10; font.weight: Font.Medium; Layout.preferredWidth: 64 }

                        StudioBtn {
                            iconText: win.paused ? "▶" : "❚❚"
                            label: win.paused ? "Resume" : "Pause"
                            onClicked: { win.paused = !win.paused; applyDebounce.restart() }
                        }
                        StudioBtn {
                            iconText: win.muted ? "🔇" : "🔊"
                            label: win.muted ? "Muted" : "Unmuted"
                            active: !win.muted
                            onClicked: { win.muted = !win.muted; applyDebounce.restart() }
                        }
                        StudioBtn {
                            label: win.loopPlayback ? "Loop: On" : "Loop: Off"
                            active: win.loopPlayback
                            onClicked: { win.loopPlayback = !win.loopPlayback; applyDebounce.restart() }
                        }
                        StudioSlider {
                            label: "Volume"
                            from: 0.0; to: 1.0; stepSize: 0.05
                            value: win.volume
                            valueText: Math.round(win.volume * 100) + "%"
                            onMovedValue: function(v) { win.volume = v; applyDebounce.restart() }
                        }
                        StudioSlider {
                            label: "Speed"
                            from: 0.25; to: 2.0; stepSize: 0.05
                            value: win.playbackRate
                            valueText: win.playbackRate.toFixed(2) + "×"
                            onMovedValue: function(v) { win.playbackRate = v; applyDebounce.restart() }
                        }
                    }

                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: win.hairline }

                    // Rendering Group
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10

                        QQC2.Label { text: "Rendering"; color: win.textSecondary; font.pixelSize: 10; font.weight: Font.Medium; Layout.preferredWidth: 64 }

                        StudioSegmented {
                            currentKey: String(win.renderQuality)
                            options: [
                                { key: "0", label: "Perf" },
                                { key: "1", label: "Low" },
                                { key: "2", label: "Balanced" },
                                { key: "3", label: "Ultra" }
                            ]
                            onSelected: function(k) {
                                win.renderQuality = Number(k)
                                win.markUserEdit()
                            }
                        }

                        StudioBtn {
                            label: win.fitMode === 0 ? "Cover" : "Contain"
                            onClicked: { win.fitMode = (win.fitMode === 0 ? 1 : 0); win.markUserEdit() }
                        }

                        StudioBtn {
                            label: win.scanlines ? "Scanlines: On" : "Scanlines: Off"
                            active: win.scanlines
                            onClicked: { win.scanlines = !win.scanlines; win.markUserEdit() }
                        }

                        StudioSlider {
                            label: "Scanline Intensity"
                            from: 0.0; to: 0.85; stepSize: 0.05
                            value: win.scanlineIntensity
                            valueText: Math.round(win.scanlineIntensity * 100) + "%"
                            onMovedValue: function(v) { win.scanlineIntensity = v; win.markUserEdit() }
                        }
                    }

                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: win.hairline }

                    // Autostart
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 12
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 1
                            QQC2.Label { text: "Start ASCII-Wallpaper at Login"; color: win.textPrimary; font.pixelSize: 11; font.weight: Font.Medium }
                            QQC2.Label {
                                text: AsciiBridge.autostartNote.length > 0
                                    ? AsciiBridge.autostartNote
                                    : "Automatically restore and start your ASCII wallpaper when you log into your desktop."
                                color: win.textSecondary
                                font.pixelSize: 10
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }
                        }
                        StudioToggle {
                            checked: AsciiBridge.autostartEnabled
                            enabledState: !AsciiBridge.autostartBusy
                            onToggled: function(v) { AsciiBridge.setAutostartEnabled(v) }
                        }
                    }
                }

                // TAB 5: APPLY (Explicit Commit / Discard)
                ColumnLayout {
                    id: applyTab
                    objectName: "applyTabPanel"
                    visible: win.activeTab === "apply"
                    opacity: visible ? 1.0 : 0.0
                    Behavior on opacity { NumberAnimation { duration: 170 } }
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 16 }
                    spacing: 14

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 16

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            QQC2.Label { text: "Active Desktop Wallpaper"; color: win.textSecondary; font.pixelSize: 10 }
                            QQC2.Label {
                                text: win.appliedVideoPath.length > 0 ? atlas.videoDisplayName(win.appliedVideoPath) : "Samurai (Default)"
                                color: win.textPrimary
                                font.pixelSize: 13
                                font.weight: Font.DemiBold
                                elide: Text.ElideMiddle
                                Layout.fillWidth: true
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            QQC2.Label {
                                text: win.hasPendingWallpaper ? "Pending Wallpaper Selection" : "Status"
                                color: win.hasPendingWallpaper ? "#FBBF24" : win.textSecondary
                                font.pixelSize: 10
                            }
                            QQC2.Label {
                                text: win.hasPendingWallpaper
                                    ? (atlas.videoDisplayName(win.videoPath) + (win.transitionsEnabled ? " (will transition on Apply)" : " (instant switch)"))
                                    : "No pending wallpaper changes"
                                color: win.hasPendingWallpaper ? "#FBBF24" : win.successColor
                                font.pixelSize: 13
                                font.weight: Font.Medium
                                elide: Text.ElideMiddle
                                Layout.fillWidth: true
                            }
                        }
                    }

                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: win.hairline }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10

                        QQC2.Label {
                            text: win.hasPendingWallpaper
                                ? "Ready to apply pending wallpaper to desktop."
                                : "Browse a new video in the Wallpaper tab to stage a pending change."
                            color: win.textSecondary
                            font.pixelSize: 11
                            Layout.fillWidth: true
                        }

                        StudioBtn {
                            label: "Cancel Changes"
                            enabledState: win.hasPendingWallpaper && !win.applyingWallpaper
                            onClicked: win.cancelPendingWallpaper()
                        }
                        StudioBtn {
                            iconText: "✓"
                            label: win.applyingWallpaper ? "Applying…" : "Apply Changes"
                            primary: true
                            enabledState: win.hasPendingWallpaper && !win.applyingWallpaper
                            onClicked: win.applyWallpaper()
                        }
                    }
                }
            }
        }
    }

    // Keyboard shortcuts
    Item {
        anchors.fill: parent
        focus: true
        Keys.onEscapePressed: win.close()
        Keys.onTabPressed: win.panelVisible = !win.panelVisible
        Keys.onPressed: function(event) {
            if (event.key === Qt.Key_H) {
                win.panelVisible = !win.panelVisible
                event.accepted = true
            } else if (event.key === Qt.Key_Space) {
                win.paused = !win.paused
                applyDebounce.restart()
                event.accepted = true
            } else if (event.key === Qt.Key_M) {
                win.muted = !win.muted
                applyDebounce.restart()
                event.accepted = true
            }
        }
    }

    Component.onCompleted: {
        AsciiBridge.registerHost(false)
        AsciiBridge.refreshAutostartStatus()
        win.applyConfigSnapshot(AsciiBridge.readPlasmaConfig())
        if (win.videoPath.trim().length === 0) {
            const defUrl = atlas.defaultVideoUrl.toString()
            if (defUrl.length > 0) {
                const info = atlas.validateVideo(defUrl)
                if (info.valid) {
                    win.videoPath = info.path
                    win.refreshVideoMetadata(info)
                }
            }
        }
        win.appliedVideoPath = win.videoPath
        win.appliedConfig = win.currentFullConfig("", 0)
        win.loadProfileForVideo(win.videoPath, false)
        win.initialized = true
    }
}
