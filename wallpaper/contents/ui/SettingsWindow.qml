import QtQuick
import QtCore
import QtQuick.Controls as QQC2
import QtQuick.Dialogs
import QtQuick.Layouts
import QtQuick.Window
import org.ascii.luffy 1.0

Window {
    id: win
    visibility: Window.FullScreen
    width: 1280
    height: 720
    minimumWidth: 640
    minimumHeight: 420
    visible: true
    title: "ASCII Wallpaper Studio"
    color: "#000000"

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

    // Studio UI & profile state
    property bool initialized: false
    property bool suppressExternalSync: false
    property bool panelVisible: true
    property bool moreOpen: false
    property string profileMode: "auto"       // "auto" | "custom"
    property bool profileDirty: false
    property string activeVideoHash: ""
    property var autoProfileCache: ({})
    property bool applyingProfile: false
    property int profileRequestSeq: 0
    property string statusNote: ""
    property string validationError: ""

    // Minimal monochrome palette with one restrained cyan accent
    readonly property color dockBg: "#000000"
    readonly property color pillBg: "#000000"
    readonly property color hairline: "#1CFFFFFF"
    readonly property color btnFill: "#16FFFFFF"
    readonly property color btnHover: "#28FFFFFF"
    readonly property color accent: "#38BDF8"
    readonly property color textPrimary: "#F1F5F9"
    readonly property color textSecondary: "#94A3B8"
    readonly property color textMuted: "#64748B"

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
        win.applyingProfile = false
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
        win.loadProfileForVideo(check.path, true)
        applyDebounce.restart()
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
            if (!win.initialized) return
            win.suppressExternalSync = true
            AsciiBridge.applyConfig({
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
                Muted: win.muted
            })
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
        title: "Select MP4 / Video File"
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
            "MP4 files (*.mp4)",
            "Video files (*.mp4 *.m4v *.mov *.mkv *.webm *.avi)",
            "All files (*)"
        ]
        onAccepted: win.handleBrowseAccepted(selectedFile.toString())
    }

    Connections {
        target: AsciiBridge
        function onConfigChanged(cfg) {
            if (!win.initialized || win.suppressExternalSync) return
            const prevVideo = win.videoPath
            win.applyConfigSnapshot(cfg)
            if (win.videoPath !== prevVideo) {
                win.loadProfileForVideo(win.videoPath, false)
            }
        }
    }

    // Inline minimal studio components
    component StudioBtn: Rectangle {
        id: sBtn
        property string label: ""
        property bool active: false
        property bool primary: false
        property bool opaqueBlack: false
        signal clicked()

        implicitWidth: sLbl.implicitWidth + 18
        implicitHeight: 28
        radius: 6
        color: opaqueBlack
            ? "#000000"
            : (sArea.pressed
                ? (primary ? "#4D38BDF8" : "#30FFFFFF")
                : (sArea.containsMouse
                    ? (primary || active ? "#3338BDF8" : win.btnHover)
                    : (primary || active ? "#1E38BDF8" : win.btnFill)))
        border.width: 1
        border.color: opaqueBlack
            ? (sArea.pressed ? "#38BDF8" : (sArea.containsMouse || sBtn.activeFocus ? "#64748B" : "#2E2E2E"))
            : ((primary || active) ? "#5538BDF8" : win.hairline)
        Behavior on color { ColorAnimation { duration: 100 } }

        QQC2.Label {
            id: sLbl
            anchors.centerIn: parent
            text: sBtn.label
            color: (sBtn.primary || sBtn.active) ? win.accent : win.textPrimary
            font.pixelSize: 11
            font.weight: Font.Medium
        }

        MouseArea {
            id: sArea
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: sBtn.clicked()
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
        Layout.minimumWidth: 108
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
                color: "#28FFFFFF"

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
                color: slCtrl.pressed ? win.accent : "#F8FAFC"
                border.width: 1
                border.color: win.accent
                Behavior on width { NumberAnimation { duration: 80 } }
            }
        }
    }

    // 1. FULL-SCREEN LIVE ASCII PREVIEW (100% of window canvas)
    AsciiSurface {
        id: livePreview
        anchors.fill: parent
        bridgeHost: false
        syncBridgeConfig: false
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

    // Subtle loading overlay during video switch (replaces blank black frame)
    Rectangle {
        anchors.centerIn: parent
        visible: livePreview.isSwitchingVideo && livePreview.activeErrorText.length === 0
        implicitWidth: loadRow.implicitWidth + 28
        implicitHeight: 36
        radius: 18
        color: win.pillBg
        border.width: 1
        border.color: win.hairline

        RowLayout {
            id: loadRow
            anchors.centerIn: parent
            spacing: 8
            Rectangle {
                width: 8
                height: 8
                radius: 4
                color: win.accent
            }
            QQC2.Label {
                text: "Loading ASCII preview…"
                color: win.textPrimary
                font.pixelSize: 12
            }
        }
    }

    // Error overlay (never falls back to raw MP4)
    Rectangle {
        anchors.centerIn: parent
        visible: win.validationError.length > 0 || livePreview.activeErrorText.length > 0
        width: Math.min(parent.width - 64, 480)
        implicitHeight: errCol.implicitHeight + 28
        radius: 10
        color: "#D91A0A0A"
        border.width: 1
        border.color: "#66EF4444"

        ColumnLayout {
            id: errCol
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 16 }
            spacing: 8
            QQC2.Label {
                text: win.validationError.length > 0 ? win.validationError : livePreview.activeErrorText
                color: "#FCA5A5"
                font.pixelSize: 12
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
            }
            StudioBtn {
                label: "Browse MP4"
                primary: true
                onClicked: fileDialog.open()
            }
        }
    }

    // 2. TOP-LEFT SUBTLE WALLPAPER IDENTITY
    Rectangle {
        anchors {
            left: parent.left
            top: parent.top
            margins: 20
        }
        implicitWidth: idRow.implicitWidth + 22
        implicitHeight: 32
        radius: 16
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
                color: livePreview.playing ? "#34D399" : win.textMuted
            }

            QQC2.Label {
                text: atlas.videoDisplayName(win.videoPath)
                color: win.textPrimary
                font.pixelSize: 12
                font.weight: Font.Medium
                elide: Text.ElideMiddle
                Layout.maximumWidth: 320
            }

            Rectangle {
                width: 1
                height: 12
                color: win.hairline
            }

            QQC2.Label {
                text: win.profileDirty
                    ? "Modified"
                    : (win.profileMode === "custom" ? "Custom" : "Automatic")
                color: win.profileDirty
                    ? "#FBBF24"
                    : (win.profileMode === "custom" ? "#34D399" : win.accent)
                font.pixelSize: 11
                font.weight: Font.Medium
            }
        }
    }

    // 3. TOP-RIGHT MINIMAL CONTROLS TOGGLE & EXIT
    RowLayout {
        anchors {
            right: parent.right
            top: parent.top
            margins: 20
        }
        spacing: 8

        StudioBtn {
            label: win.panelVisible ? "Hide Controls" : "Controls"
            opaqueBlack: true
            onClicked: win.panelVisible = !win.panelVisible
        }
        StudioBtn {
            label: "Exit"
            opaqueBlack: true
            onClicked: win.close()
        }
    }

    // 4. BOTTOM FLOATING MINIMAL CONTROL DOCK
    Rectangle {
        id: dock
        visible: win.panelVisible
        anchors {
            horizontalCenter: parent.horizontalCenter
            bottom: parent.bottom
            bottomMargin: 24
        }
        width: Math.min(parent.width - 40, 960)
        implicitHeight: dockCol.implicitHeight + 28
        radius: 12
        color: win.dockBg
        border.width: 1
        border.color: win.hairline

        // Prevent clicks on empty dock areas from falling through
        MouseArea { anchors.fill: parent }

        ColumnLayout {
            id: dockCol
            anchors {
                left: parent.left
                right: parent.right
                top: parent.top
                margins: 14
            }
            spacing: 12

            // Row 1: Quick actions + profile buttons
            RowLayout {
                Layout.fillWidth: true
                spacing: 8

                StudioBtn {
                    label: "Browse"
                    primary: true
                    onClicked: fileDialog.open()
                }
                StudioBtn {
                    label: win.paused ? "Play" : "Pause"
                    onClicked: { win.paused = !win.paused; applyDebounce.restart() }
                }
                StudioBtn {
                    label: win.muted ? "Muted" : "Audio"
                    active: !win.muted
                    onClicked: { win.muted = !win.muted; applyDebounce.restart() }
                }

                Item { Layout.fillWidth: true }

                QQC2.Label {
                    visible: win.statusNote.length > 0
                    text: win.statusNote
                    color: win.textSecondary
                    font.pixelSize: 11
                }

                StudioBtn {
                    label: "Auto"
                    onClicked: win.handleApplyAuto()
                }
                StudioBtn {
                    label: "Save"
                    active: win.profileDirty
                    onClicked: win.handleSaveManual()
                }
                StudioBtn {
                    label: "Reset"
                    onClicked: win.handleResetProfile()
                }
                StudioBtn {
                    label: win.moreOpen ? "Less" : "More"
                    active: win.moreOpen
                    onClicked: win.moreOpen = !win.moreOpen
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 1
                color: win.hairline
            }

            // Row 2: Core visual sliders (immediately accessible)
            RowLayout {
                Layout.fillWidth: true
                spacing: 16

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
                    label: "Edge"
                    from: 0.0; to: 1.0; stepSize: 0.02
                    value: win.edgeBoost
                    valueText: Math.round(win.edgeBoost * 100) + "%"
                    onMovedValue: function(v) { win.edgeBoost = v; win.markUserEdit() }
                }
                StudioSlider {
                    label: "Size"
                    from: 5; to: 28; stepSize: 1
                    value: win.charSize
                    valueText: win.charSize + "px"
                    onMovedValue: function(v) { win.charSize = Math.round(v); win.markUserEdit() }
                }
            }

            // Expandable secondary controls (Quality, Fit, Scanlines, Ramp, Font, Playback/Audio)
            ColumnLayout {
                visible: win.moreOpen
                Layout.fillWidth: true
                spacing: 10

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 1
                    color: win.hairline
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 12

                    QQC2.Label { text: "Quality"; color: win.textSecondary; font.pixelSize: 11 }
                    RowLayout {
                        spacing: 4
                        Repeater {
                            model: ["Perf", "Low", "Balanced", "Ultra"]
                            StudioBtn {
                                required property int index
                                required property string modelData
                                label: modelData
                                active: win.renderQuality === index
                                onClicked: { win.renderQuality = index; win.markUserEdit() }
                            }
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

                    StudioBtn {
                        label: win.loopPlayback ? "Loop: On" : "Loop: Off"
                        active: win.loopPlayback
                        onClicked: { win.loopPlayback = !win.loopPlayback; applyDebounce.restart() }
                    }

                    StudioBtn {
                        label: win.playbackRate.toFixed(2) + "×"
                        onClicked: {
                            const rates = [0.5, 0.75, 1.0, 1.25, 1.5, 2.0]
                            const idx = rates.findIndex(r => Math.abs(r - win.playbackRate) < 0.05)
                            win.playbackRate = rates[(idx + 1) % rates.length]
                            applyDebounce.restart()
                        }
                    }

                    Item { Layout.fillWidth: true }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 12

                    QQC2.Label { text: "Ramp"; color: win.textSecondary; font.pixelSize: 11 }
                    QQC2.ComboBox {
                        model: ["anime", "compact", "dense", "minimal", "symbols", "custom"]
                        currentIndex: Math.max(0, model.indexOf(win.rampPreset))
                        Layout.preferredWidth: 116
                        onActivated: { win.rampPreset = currentText; win.markUserEdit() }
                    }

                    QQC2.Label { text: "Font"; color: win.textSecondary; font.pixelSize: 11 }
                    QQC2.ComboBox {
                        model: atlas.monospaceFonts
                        currentIndex: Math.max(0, model.indexOf(win.fontFamily))
                        Layout.preferredWidth: 180
                        onActivated: { win.fontFamily = currentText; win.markUserEdit() }
                    }

                    StudioSlider {
                        label: "Scanline Intensity"
                        from: 0.0; to: 0.85; stepSize: 0.05
                        value: win.scanlineIntensity
                        valueText: Math.round(win.scanlineIntensity * 100) + "%"
                        onMovedValue: function(v) { win.scanlineIntensity = v; win.markUserEdit() }
                    }

                    StudioSlider {
                        label: "Volume"
                        from: 0.0; to: 1.0; stepSize: 0.05
                        value: win.volume
                        valueText: Math.round(win.volume * 100) + "%"
                        onMovedValue: function(v) { win.volume = v; applyDebounce.restart() }
                    }
                }

                QQC2.TextField {
                    visible: win.rampPreset === "custom"
                    Layout.fillWidth: true
                    text: win.customChars
                    placeholderText: "Custom ASCII ramp characters (dark → light)"
                    color: win.textPrimary
                    onTextEdited: { win.customChars = text; win.markUserEdit() }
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
        win.applyConfigSnapshot(AsciiBridge.readPlasmaConfig())
        win.loadProfileForVideo(win.videoPath, false)
        win.initialized = true
    }
}
