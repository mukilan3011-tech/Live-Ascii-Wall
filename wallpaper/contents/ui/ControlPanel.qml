import QtQuick
import QtCore
import QtQuick.Controls as QQC2
import QtQuick.Dialogs
import QtQuick.Layouts
import QtMultimedia
import org.ascii.wallpaper 1.0

Item {
    id: panel

    // Bound settings properties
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

    property bool liveApply: false

    signal settingsEdited()

    implicitWidth: 660
    implicitHeight: mainColumn.implicitHeight + 36

    // Preview & profile state
    property bool previewReady: false
    property string validationError: ""
    property string profileMessage: ""
    property string videoMetaLabel: ""
    property url previewUrl: atlas.defaultVideoUrl
    property int previewVideoW: 1920
    property int previewVideoH: 1080

    property string profileMode: "auto"       // "auto" | "custom"
    property bool profileDirty: false
    property string activeVideoHash: ""
    property var autoProfileCache: ({})
    property bool applyingProfile: false
    property int profileRequestSeq: 0

    // Minimal dark palette
    readonly property color bgSurface: "#EC090B10"
    readonly property color hairline: "#14FFFFFF"
    readonly property color controlFill: "#14FFFFFF"
    readonly property color controlHover: "#24FFFFFF"
    readonly property color accent: "#38BDF8"
    readonly property color accentSoft: "#2238BDF8"
    readonly property color customColor: "#34D399"
    readonly property color customSoft: "#2034D399"
    readonly property color warnColor: "#FBBF24"
    readonly property color warnSoft: "#20FBBF24"
    readonly property color textPrimary: "#F1F5F9"
    readonly property color textSecondary: "#8B98AB"
    readonly property color textMuted: "#5E6B7E"
    readonly property color dangerBg: "#28EF4444"
    readonly property color dangerBorder: "#66EF4444"

    function formatTime(ms) {
        if (!ms || ms <= 0 || isNaN(ms)) return "00:00"
        const totalSec = Math.floor(ms / 1000)
        const mins = Math.floor(totalSec / 60)
        const secs = totalSec % 60
        return (mins < 10 ? "0" : "") + mins + ":" + (secs < 10 ? "0" : "") + secs
    }

    function currentVisualSettings() {
        return {
            CharSize: panel.charSize,
            Density: Number(panel.density.toFixed(3)),
            Contrast: Number(panel.contrast.toFixed(3)),
            Brightness: Number(panel.brightness.toFixed(3)),
            Gamma: Number(panel.gamma.toFixed(3)),
            EdgeBoost: Number(panel.edgeBoost.toFixed(3)),
            Scanlines: panel.scanlines,
            ScanlineIntensity: Number(panel.scanlineIntensity.toFixed(3)),
            RenderQuality: panel.renderQuality
        }
    }

    function applyVisualProfileMap(prof) {
        if (!prof) return
        panel.applyingProfile = true
        if (prof.CharSize !== undefined) panel.charSize = Number(prof.CharSize)
        if (prof.Density !== undefined) panel.density = Number(prof.Density)
        if (prof.Contrast !== undefined) panel.contrast = Number(prof.Contrast)
        if (prof.Brightness !== undefined) panel.brightness = Number(prof.Brightness)
        if (prof.Gamma !== undefined) panel.gamma = Number(prof.Gamma)
        if (prof.EdgeBoost !== undefined) panel.edgeBoost = Number(prof.EdgeBoost)
        if (prof.Scanlines !== undefined) panel.scanlines = Boolean(prof.Scanlines)
        if (prof.ScanlineIntensity !== undefined) panel.scanlineIntensity = Number(prof.ScanlineIntensity)
        if (prof.RenderQuality !== undefined) panel.renderQuality = Number(prof.RenderQuality)
        panel.applyingProfile = false
    }

    function markUserEdit() {
        if (panel.applyingProfile) return
        panel.profileDirty = true
        panel.profileMessage = ""
        panel.settingsEdited()
    }

    function refreshVideoValidation(pathStr) {
        const target = (pathStr && pathStr.trim().length > 0)
            ? pathStr.trim()
            : atlas.defaultVideoUrl.toString()
        if (target.length === 0) {
            validationError = "No default video found. Browse to select a video."
            videoMetaLabel = "No video loaded"
            return false
        }
        const info = atlas.validateVideo(target)
        if (info.valid) {
            validationError = ""
            previewUrl = info.url
            previewVideoW = info.width
            previewVideoH = info.height
            const parts = [info.width + "×" + info.height, info.codec.toUpperCase()]
            if (info.fps > 0) parts.push(Math.round(info.fps) + " fps")
            if (info.durationMs > 0) parts.push(formatTime(info.durationMs))
            videoMetaLabel = parts.join("  ·  ")
            return true
        }
        validationError = info.error || "Unsupported or invalid video file."
        return false
    }

    function loadProfileForVideo(pathStr, applyValues) {
        const seq = ++panel.profileRequestSeq
        const target = (pathStr && pathStr.trim().length > 0)
            ? pathStr.trim()
            : atlas.defaultVideoUrl.toString()
        if (target.length === 0) return

        const res = atlas.loadVideoProfile(target)
        if (seq !== panel.profileRequestSeq) return

        if (res && res.valid) {
            panel.activeVideoHash = res.hash || ""
            panel.autoProfileCache = res.autoProfile || ({})
            panel.profileMode = (res.mode === "custom") ? "custom" : "auto"
            panel.profileDirty = false
            panel.profileMessage = res.error ? ("Fallback defaults: " + res.error) : ""
            if (applyValues && res.activeProfile) {
                panel.applyVisualProfileMap(res.activeProfile)
            }
        } else {
            panel.profileMode = "auto"
            panel.profileDirty = false
            panel.profileMessage = (res && res.error) ? res.error : "Using safe defaults."
        }
    }

    function handleBrowseAccepted(fileUrlStr) {
        const check = atlas.validateVideo(fileUrlStr)
        if (!check.valid) {
            panel.validationError = check.error || "Unsupported video file."
            return
        }
        panel.validationError = ""
        panel.videoPath = check.path
        panel.loadProfileForVideo(check.path, true)
        panel.settingsEdited()
    }

    function handleApplyAuto() {
        if (!panel.autoProfileCache || Object.keys(panel.autoProfileCache).length === 0) {
            panel.loadProfileForVideo(panel.videoPath, true)
        } else {
            panel.applyVisualProfileMap(panel.autoProfileCache)
            panel.profileDirty = (panel.profileMode === "custom")
        }
        panel.profileMessage = "Auto profile applied."
        panel.settingsEdited()
    }

    function handleSaveManual() {
        const target = (panel.videoPath && panel.videoPath.trim().length > 0)
            ? panel.videoPath.trim()
            : atlas.defaultVideoUrl.toString()
        const res = atlas.saveVideoManualProfile(target, panel.currentVisualSettings())
        if (res && res.valid) {
            panel.activeVideoHash = res.hash || panel.activeVideoHash
            panel.autoProfileCache = res.autoProfile || panel.autoProfileCache
            panel.profileMode = "custom"
            panel.profileDirty = false
            panel.profileMessage = "Saved for this video."
            panel.settingsEdited()
        } else {
            panel.profileMessage = (res && res.error) ? res.error : "Could not save profile."
        }
    }

    function handleResetProfile() {
        const target = (panel.videoPath && panel.videoPath.trim().length > 0)
            ? panel.videoPath.trim()
            : atlas.defaultVideoUrl.toString()
        const res = atlas.resetVideoProfileToAuto(target)
        if (res && res.valid) {
            panel.activeVideoHash = res.hash || panel.activeVideoHash
            panel.autoProfileCache = res.autoProfile || ({})
            panel.profileMode = "auto"
            panel.profileDirty = false
            panel.applyVisualProfileMap(res.autoProfile)
            panel.profileMessage = "Reset to automatic profile."
            panel.settingsEdited()
        } else {
            panel.profileMessage = (res && res.error) ? res.error : "Could not reset profile."
        }
    }

    onVideoPathChanged: {
        refreshVideoValidation(videoPath)
        if (panel.previewReady && !panel.applyingProfile) {
            loadProfileForVideo(videoPath, true)
        }
    }

    Component.onCompleted: {
        Qt.callLater(function() {
            if (!panel) return
            previewReady = true
            refreshVideoValidation(videoPath)
            // Load profile metadata without overwriting already-applied Plasma/config values
            loadProfileForVideo(videoPath, false)
        })
    }

    onVisibleChanged: {
        // AsciiSurface pauses/resumes automatically via bound `paused` property
    }

    AsciiAtlas {
        id: atlas
        fontFamily: panel.fontFamily || "Hack"
        rampPreset: panel.rampPreset || "anime"
        customChars: panel.customChars || " .:-=+*#%@"
    }

    FileDialog {
        id: fileDialog
        title: "Select Video File"
        currentFolder: {
            const p = (panel.videoPath || "").trim()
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
        onAccepted: panel.handleBrowseAccepted(selectedFile.toString())
    }

    component MiniButton: Rectangle {
        id: btn
        property string label: ""
        property bool active: false
        property bool primary: false
        property bool subtle: false
        signal clicked()

        implicitWidth: lbl.implicitWidth + 20
        implicitHeight: 28
        radius: 7
        color: area.pressed
            ? (primary ? "#5538BDF8" : "#2DFFFFFF")
            : (area.containsMouse
                ? (primary || active ? "#3538BDF8" : panel.controlHover)
                : (primary || active ? panel.accentSoft : (subtle ? "transparent" : panel.controlFill)))
        border.width: subtle && !area.containsMouse ? 0 : 1
        border.color: (primary || active) ? "#5538BDF8" : panel.hairline

        Behavior on color { ColorAnimation { duration: 120 } }

        QQC2.Label {
            id: lbl
            anchors.centerIn: parent
            text: btn.label
            color: (btn.primary || btn.active) ? panel.accent : panel.textPrimary
            font.pixelSize: 11
            font.weight: Font.Medium
        }

        MouseArea {
            id: area
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: btn.clicked()
        }
    }

    component Hairline: Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: 1
        color: panel.hairline
    }

    component MinimalSlider: RowLayout {
        id: row
        property string label: ""
        property real value: 0
        property real from: 0
        property real to: 1
        property real stepSize: 0.01
        property string valueText: ""
        signal movedValue(real v)

        Layout.fillWidth: true
        spacing: 12

        QQC2.Label {
            text: row.label
            color: panel.textSecondary
            font.pixelSize: 12
            Layout.preferredWidth: 112
        }

        QQC2.Slider {
            id: sl
            Layout.fillWidth: true
            from: row.from
            to: row.to
            stepSize: row.stepSize
            value: row.value
            onMoved: row.movedValue(value)

            background: Rectangle {
                x: sl.leftPadding
                y: sl.topPadding + sl.availableHeight / 2 - height / 2
                width: sl.availableWidth
                height: 3
                radius: 1.5
                color: "#22FFFFFF"

                Rectangle {
                    width: sl.visualPosition * parent.width
                    height: parent.height
                    radius: 1.5
                    color: panel.accent
                }
            }

            handle: Rectangle {
                x: sl.leftPadding + sl.visualPosition * (sl.availableWidth - width)
                y: sl.topPadding + sl.availableHeight / 2 - height / 2
                width: sl.hovered || sl.pressed ? 13 : 11
                height: width
                radius: width / 2
                color: sl.pressed ? panel.accent : "#F8FAFC"
                border.width: 1.5
                border.color: panel.accent
                Behavior on width { NumberAnimation { duration: 90 } }
            }
        }

        QQC2.Label {
            text: row.valueText
            color: panel.textPrimary
            font.pixelSize: 11
            font.family: "monospace"
            horizontalAlignment: Text.AlignRight
            Layout.preferredWidth: 48
        }
    }

    Rectangle {
        anchors.fill: parent
        radius: 16
        color: panel.bgSurface
        border.width: 1
        border.color: panel.hairline
    }

    ColumnLayout {
        id: mainColumn
        anchors {
            left: parent.left
            right: parent.right
            top: parent.top
            margins: 20
        }
        spacing: 16

        // Header
        RowLayout {
            Layout.fillWidth: true
            spacing: 10

            QQC2.Label {
                text: "ASCII Wallpaper"
                color: panel.textPrimary
                font.pixelSize: 15
                font.weight: Font.DemiBold
                Layout.fillWidth: true
            }

            // Profile badge
            Rectangle {
                implicitWidth: badgeRow.implicitWidth + 16
                implicitHeight: 22
                radius: 11
                color: panel.profileDirty
                    ? panel.warnSoft
                    : (panel.profileMode === "custom" ? panel.customSoft : panel.accentSoft)

                RowLayout {
                    id: badgeRow
                    anchors.centerIn: parent
                    spacing: 5
                    Rectangle {
                        width: 6
                        height: 6
                        radius: 3
                        color: panel.profileDirty
                            ? panel.warnColor
                            : (panel.profileMode === "custom" ? panel.customColor : panel.accent)
                    }
                    QQC2.Label {
                        text: panel.profileDirty
                            ? "Modified"
                            : (panel.profileMode === "custom" ? "Custom" : "Auto")
                        color: panel.profileDirty
                            ? panel.warnColor
                            : (panel.profileMode === "custom" ? panel.customColor : panel.accent)
                        font.pixelSize: 11
                        font.weight: Font.Medium
                    }
                }
            }
        }

        // Wallpaper section (thumbnail + filename + profile actions)
        RowLayout {
            Layout.fillWidth: true
            spacing: 14

            Rectangle {
                Layout.preferredWidth: 164
                Layout.preferredHeight: 92
                radius: 10
                color: "#000000"
                border.width: 1
                border.color: panel.hairline
                clip: true

                AsciiSurface {
                    id: previewAscii
                    anchors.fill: parent
                    bridgeHost: false
                    syncBridgeConfig: false
                    transitionsAllowed: false
                    videoPath: panel.videoPath
                    charSize: Math.max(5, Math.round(panel.charSize * 0.7))
                    density: panel.density
                    contrast: panel.contrast
                    brightness: panel.brightness
                    gamma: panel.gamma
                    edgeBoost: panel.edgeBoost
                    scanlines: panel.scanlines
                    scanlineIntensity: panel.scanlineIntensity
                    rampPreset: panel.rampPreset
                    customChars: panel.customChars
                    fontFamily: panel.fontFamily
                    renderQuality: 0
                    fitMode: panel.fitMode
                    playbackRate: panel.playbackRate
                    paused: !panel.visible || !panel.previewReady || panel.paused
                    loopPlayback: true
                    muted: true
                }

                Rectangle {
                    anchors.fill: parent
                    visible: previewAscii.isSwitchingVideo
                    color: "#AA000000"
                    QQC2.Label {
                        anchors.centerIn: parent
                        text: "Loading…"
                        color: "#CBD5E1"
                        font.pixelSize: 10
                    }
                }

                Rectangle {
                    anchors.fill: parent
                    color: thumbArea.containsMouse ? "#55000000" : "transparent"
                    Behavior on color { ColorAnimation { duration: 120 } }
                    QQC2.Label {
                        anchors.centerIn: parent
                        visible: thumbArea.containsMouse
                        text: "Change Video"
                        color: "#FFFFFF"
                        font.pixelSize: 11
                        font.weight: Font.Medium
                    }
                }

                MouseArea {
                    id: thumbArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: fileDialog.open()
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6

                QQC2.Label {
                    text: atlas.videoDisplayName(panel.videoPath)
                    color: panel.textPrimary
                    font.pixelSize: 14
                    font.weight: Font.Medium
                    elide: Text.ElideMiddle
                    Layout.fillWidth: true
                }

                QQC2.Label {
                    text: panel.videoMetaLabel.length > 0 ? panel.videoMetaLabel : "Ready"
                    color: panel.textSecondary
                    font.pixelSize: 11
                    Layout.fillWidth: true
                }

                RowLayout {
                    spacing: 6
                    Layout.topMargin: 4
                    MiniButton {
                        label: "Browse"
                        primary: true
                        onClicked: fileDialog.open()
                    }
                    MiniButton {
                        label: "Auto"
                        onClicked: panel.handleApplyAuto()
                    }
                    MiniButton {
                        label: "Save"
                        active: panel.profileDirty
                        onClicked: panel.handleSaveManual()
                    }
                    MiniButton {
                        label: "Reset"
                        subtle: true
                        onClicked: panel.handleResetProfile()
                    }
                }

                QQC2.Label {
                    visible: panel.profileMessage.length > 0
                    text: panel.profileMessage
                    color: panel.textMuted
                    font.pixelSize: 10
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                }
            }
        }

        // Validation error banner
        Rectangle {
            visible: panel.validationError.length > 0
            Layout.fillWidth: true
            implicitHeight: errLbl.implicitHeight + 14
            radius: 8
            color: panel.dangerBg
            border.width: 1
            border.color: panel.dangerBorder
            QQC2.Label {
                id: errLbl
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 10 }
                text: panel.validationError
                color: "#FCA5A5"
                font.pixelSize: 11
                wrapMode: Text.WordWrap
            }
        }

        Hairline {}

        // Visual tuning section
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 8

            QQC2.Label {
                text: "VISUAL"
                color: panel.textMuted
                font.pixelSize: 10
                font.weight: Font.DemiBold
                font.letterSpacing: 1.2
            }

            MinimalSlider {
                label: "Brightness"
                from: -0.6; to: 0.6; stepSize: 0.02
                value: panel.brightness
                valueText: (panel.brightness >= 0 ? "+" : "") + panel.brightness.toFixed(2)
                onMovedValue: function(v) { panel.brightness = v; panel.markUserEdit() }
            }

            MinimalSlider {
                label: "Contrast"
                from: 0.4; to: 3.0; stepSize: 0.05
                value: panel.contrast
                valueText: panel.contrast.toFixed(2)
                onMovedValue: function(v) { panel.contrast = v; panel.markUserEdit() }
            }

            MinimalSlider {
                label: "Gamma"
                from: 0.35; to: 2.5; stepSize: 0.05
                value: panel.gamma
                valueText: panel.gamma.toFixed(2)
                onMovedValue: function(v) { panel.gamma = v; panel.markUserEdit() }
            }

            MinimalSlider {
                label: "Density"
                from: 0.3; to: 2.2; stepSize: 0.05
                value: panel.density
                valueText: panel.density.toFixed(2)
                onMovedValue: function(v) { panel.density = v; panel.markUserEdit() }
            }

            MinimalSlider {
                label: "Character Size"
                from: 5; to: 28; stepSize: 1
                value: panel.charSize
                valueText: panel.charSize + " px"
                onMovedValue: function(v) { panel.charSize = Math.round(v); panel.markUserEdit() }
            }

            MinimalSlider {
                label: "Edge Boost"
                from: 0.0; to: 1.0; stepSize: 0.02
                value: panel.edgeBoost
                valueText: Math.round(panel.edgeBoost * 100) + "%"
                onMovedValue: function(v) { panel.edgeBoost = v; panel.markUserEdit() }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                Layout.topMargin: 2

                QQC2.Label {
                    text: "Quality"
                    color: panel.textSecondary
                    font.pixelSize: 12
                    Layout.preferredWidth: 112
                }

                RowLayout {
                    spacing: 5
                    Repeater {
                        model: ["Perf", "Low", "Balanced", "Ultra"]
                        MiniButton {
                            required property int index
                            required property string modelData
                            label: modelData
                            active: panel.renderQuality === index
                            onClicked: { panel.renderQuality = index; panel.markUserEdit() }
                        }
                    }
                }

                Item { Layout.fillWidth: true }

                MiniButton {
                    label: panel.fitMode === 0 ? "Cover" : "Contain"
                    onClicked: { panel.fitMode = (panel.fitMode === 0 ? 1 : 0); panel.markUserEdit() }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 12

                QQC2.Label {
                    text: "Scanlines"
                    color: panel.textSecondary
                    font.pixelSize: 12
                    Layout.preferredWidth: 112
                }

                MiniButton {
                    label: panel.scanlines ? "On" : "Off"
                    active: panel.scanlines
                    onClicked: { panel.scanlines = !panel.scanlines; panel.markUserEdit() }
                }

                QQC2.Slider {
                    Layout.fillWidth: true
                    enabled: panel.scanlines
                    opacity: panel.scanlines ? 1.0 : 0.35
                    from: 0.0; to: 0.85; stepSize: 0.05
                    value: panel.scanlineIntensity
                    onMoved: { panel.scanlineIntensity = value; panel.markUserEdit() }
                }

                QQC2.Label {
                    text: Math.round(panel.scanlineIntensity * 100) + "%"
                    color: panel.textPrimary
                    font.pixelSize: 11
                    font.family: "monospace"
                    horizontalAlignment: Text.AlignRight
                    Layout.preferredWidth: 48
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 10

                QQC2.Label {
                    text: "Ramp / Font"
                    color: panel.textSecondary
                    font.pixelSize: 12
                    Layout.preferredWidth: 112
                }

                QQC2.ComboBox {
                    id: rampCombo
                    model: ["anime", "compact", "dense", "minimal", "symbols", "custom"]
                    currentIndex: Math.max(0, model.indexOf(panel.rampPreset))
                    Layout.preferredWidth: 120
                    onActivated: { panel.rampPreset = currentText; panel.markUserEdit() }
                }

                QQC2.ComboBox {
                    id: fontCombo
                    model: atlas.monospaceFonts
                    currentIndex: Math.max(0, model.indexOf(panel.fontFamily))
                    Layout.fillWidth: true
                    onActivated: { panel.fontFamily = currentText; panel.markUserEdit() }
                }
            }

            QQC2.TextField {
                visible: panel.rampPreset === "custom"
                Layout.fillWidth: true
                text: panel.customChars
                placeholderText: "Custom ASCII ramp characters (dark → light)"
                color: panel.textPrimary
                onTextEdited: { panel.customChars = text; panel.markUserEdit() }
            }
        }

        Hairline {}

        // Compact playback & audio section
        RowLayout {
            Layout.fillWidth: true
            spacing: 8

            MiniButton {
                label: panel.paused ? "Play" : "Pause"
                active: !panel.paused
                onClicked: { panel.paused = !panel.paused; panel.settingsEdited() }
            }
            MiniButton {
                label: "Loop"
                active: panel.loopPlayback
                onClicked: { panel.loopPlayback = !panel.loopPlayback; panel.settingsEdited() }
            }
            MiniButton {
                label: panel.muted ? "Muted" : "Audio"
                active: !panel.muted
                onClicked: { panel.muted = !panel.muted; panel.settingsEdited() }
            }

            QQC2.Slider {
                Layout.fillWidth: true
                from: 0.0; to: 1.0; stepSize: 0.05
                value: panel.volume
                onMoved: { panel.volume = value; panel.settingsEdited() }
            }

            QQC2.Label {
                text: panel.playbackRate.toFixed(2) + "×"
                color: panel.textSecondary
                font.pixelSize: 11
                font.family: "monospace"
            }

            MiniButton {
                label: "Speed"
                subtle: true
                onClicked: {
                    const rates = [0.5, 0.75, 1.0, 1.25, 1.5, 2.0]
                    const idx = rates.findIndex(r => Math.abs(r - panel.playbackRate) < 0.05)
                    panel.playbackRate = rates[(idx + 1) % rates.length]
                    panel.settingsEdited()
                }
            }
        }
    }
}
