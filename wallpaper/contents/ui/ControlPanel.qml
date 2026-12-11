import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Dialogs
import QtQuick.Layouts
import QtMultimedia
import org.ascii.luffy 1.0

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

    // Set true when hosted in standalone window to push config updates live without Apply dialog
    property bool liveApply: false

    signal settingsEdited()

    implicitWidth: 680
    implicitHeight: mainColumn.implicitHeight + 24

    // Internal preview & validation state
    property bool previewReady: false
    property bool userSeeking: false
    property string validationError: ""
    property string videoMetaLabel: ""
    property url previewUrl: atlas.defaultVideoUrl
    property int previewVideoW: 1920
    property int previewVideoH: 1080

    readonly property color bgSurface: "#E60B0E16"
    readonly property color cardFill: "#BA131826"
    readonly property color cardBorder: "#24FFFFFF"
    readonly property color controlFill: "#20FFFFFF"
    readonly property color controlHover: "#33FFFFFF"
    readonly property color accent: "#38BDF8"
    readonly property color accentSoft: "#2938BDF8"
    readonly property color textPrimary: "#F1F5F9"
    readonly property color textSecondary: "#94A3B8"
    readonly property color dangerBg: "#33EF4444"
    readonly property color dangerBorder: "#88EF4444"

    function formatTime(ms) {
        if (!ms || ms <= 0 || isNaN(ms)) return "00:00"
        const totalSec = Math.floor(ms / 1000)
        const mins = Math.floor(totalSec / 60)
        const secs = totalSec % 60
        return (mins < 10 ? "0" : "") + mins + ":" + (secs < 10 ? "0" : "") + secs
    }

    function refreshVideoValidation(pathStr) {
        const target = (pathStr && pathStr.trim().length > 0)
            ? pathStr.trim()
            : atlas.defaultVideoUrl.toString()
        if (target.length === 0) {
            validationError = "No default video found. Browse to select an MP4 file."
            videoMetaLabel = "No video loaded"
            return
        }
        const info = atlas.validateVideo(target)
        if (info.valid) {
            validationError = ""
            previewUrl = info.url
            previewVideoW = info.width
            previewVideoH = info.height
            const fpsStr = info.fps > 0 ? Math.round(info.fps) + " fps" : ""
            const durStr = info.durationMs > 0 ? formatTime(info.durationMs) : ""
            const parts = [info.width + "x" + info.height, info.codec.toUpperCase()]
            if (fpsStr) parts.push(fpsStr)
            if (durStr) parts.push(durStr)
            videoMetaLabel = parts.join(" • ")
        } else {
            validationError = info.error || "Unsupported or invalid video file."
        }
    }

    onVideoPathChanged: refreshVideoValidation(videoPath)

    Component.onCompleted: {
        // Delay preview startup past Plasma temp-probe instantiation
        Qt.callLater(function() {
            if (panel && panel.visible) {
                previewReady = true
                refreshVideoValidation(videoPath)
                if (!paused && previewUrl.toString().length > 0) {
                    previewPlayer.play()
                }
            }
        })
    }

    onVisibleChanged: {
        if (visible && previewReady && !paused && previewUrl.toString().length > 0) {
            previewPlayer.play()
        } else if (!visible) {
            previewPlayer.pause()
        }
    }

    AsciiAtlas {
        id: atlas
        fontFamily: panel.fontFamily || "Hack"
        rampPreset: panel.rampPreset || "anime"
        customChars: panel.customChars || " .:-=+*#%@"
    }

    FileDialog {
        id: fileDialog
        title: "Select MP4 / Video File"
        nameFilters: [
            "Video files (*.mp4 *.m4v *.mov *.mkv *.webm *.avi)",
            "MP4 files (*.mp4)",
            "All files (*)"
        ]
        onAccepted: {
            const chosen = selectedFile.toString()
            const check = atlas.validateVideo(chosen)
            if (check.valid) {
                panel.validationError = ""
                panel.videoPath = check.path
                panel.settingsEdited()
            } else {
                panel.validationError = check.error || "Unsupported video file."
            }
        }
    }

    component GlassCard: Rectangle {
        default property alias content: innerCol.data
        Layout.fillWidth: true
        implicitHeight: innerCol.implicitHeight + 28
        radius: 14
        color: "#BA131826"
        border.width: 1
        border.color: "#24FFFFFF"

        ColumnLayout {
            id: innerCol
            anchors {
                left: parent.left
                right: parent.right
                top: parent.top
                margins: 14
            }
            spacing: 10
        }
    }

    component PillButton: Rectangle {
        id: btnRoot
        property string label: ""
        property string iconGlyph: ""
        property bool active: false
        property bool primary: false
        signal clicked()

        readonly property color cFill: "#20FFFFFF"
        readonly property color cHover: "#33FFFFFF"
        readonly property color cAccent: "#38BDF8"
        readonly property color cAccentSoft: "#2938BDF8"
        readonly property color cText: "#F1F5F9"

        implicitWidth: btnRow.implicitWidth + 22
        implicitHeight: 34
        radius: 10
        color: btnArea.pressed
            ? (primary ? "#6638BDF8" : "#3DFFFFFF")
            : (btnArea.containsMouse
                ? (primary || active ? "#4438BDF8" : cHover)
                : (primary || active ? cAccentSoft : cFill))
        border.width: 1
        border.color: (primary || active) ? "#8838BDF8" : "#26FFFFFF"

        Behavior on color { ColorAnimation { duration: 140 } }
        Behavior on border.color { ColorAnimation { duration: 140 } }

        RowLayout {
            id: btnRow
            anchors.centerIn: parent
            spacing: 6
            QQC2.Label {
                visible: btnRoot.iconGlyph.length > 0
                text: btnRoot.iconGlyph
                color: (btnRoot.primary || btnRoot.active) ? btnRoot.cAccent : btnRoot.cText
                font.pixelSize: 13
            }
            QQC2.Label {
                visible: btnRoot.label.length > 0
                text: btnRoot.label
                color: btnRoot.cText
                font.pixelSize: 12
                font.weight: Font.Medium
            }
        }

        MouseArea {
            id: btnArea
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: btnRoot.clicked()
        }
    }

    component GlassSliderRow: RowLayout {
        id: sRow
        property string label: ""
        property real value: 0
        property real from: 0
        property real to: 1
        property real stepSize: 0.05
        property string displayValue: ""
        signal movedValue(real val)

        readonly property color cAccent: "#38BDF8"
        readonly property color cTextPrimary: "#F1F5F9"
        readonly property color cTextSecondary: "#94A3B8"

        Layout.fillWidth: true
        spacing: 10

        QQC2.Label {
            text: sRow.label
            color: sRow.cTextSecondary
            font.pixelSize: 12
            Layout.preferredWidth: 128
        }

        QQC2.Slider {
            id: sliderCtrl
            Layout.fillWidth: true
            from: sRow.from
            to: sRow.to
            stepSize: sRow.stepSize
            value: sRow.value
            onMoved: sRow.movedValue(value)

            background: Rectangle {
                x: sliderCtrl.leftPadding
                y: sliderCtrl.topPadding + sliderCtrl.availableHeight / 2 - height / 2
                width: sliderCtrl.availableWidth
                height: 4
                radius: 2
                color: "#28FFFFFF"

                Rectangle {
                    width: sliderCtrl.visualPosition * parent.width
                    height: parent.height
                    radius: 2
                    color: sRow.cAccent
                }
            }
            handle: Rectangle {
                x: sliderCtrl.leftPadding + sliderCtrl.visualPosition * (sliderCtrl.availableWidth - width)
                y: sliderCtrl.topPadding + sliderCtrl.availableHeight / 2 - height / 2
                width: 14
                height: 14
                radius: 7
                color: sliderCtrl.pressed ? sRow.cAccent : "#F8FAFC"
                border.color: sRow.cAccent
                border.width: 2
                Behavior on color { ColorAnimation { duration: 120 } }
            }
        }

        QQC2.Label {
            text: sRow.displayValue
            color: sRow.cTextPrimary
            font.pixelSize: 12
            font.family: "monospace"
            horizontalAlignment: Text.AlignRight
            Layout.preferredWidth: 56
        }
    }

    Rectangle {
        anchors.fill: parent
        radius: 16
        color: panel.bgSurface
        border.width: 1
        border.color: "#1FFFFFFF"
    }

    ColumnLayout {
        id: mainColumn
        anchors {
            left: parent.left
            right: parent.right
            top: parent.top
            margins: 12
        }
        spacing: 12

        // 1. Live GPU ASCII Preview & Playback Transport
        GlassCard {
            RowLayout {
                Layout.fillWidth: true
                QQC2.Label {
                    text: "Live Full-Color ASCII Preview"
                    color: panel.textPrimary
                    font.pixelSize: 14
                    font.weight: Font.DemiBold
                }
                Item { Layout.fillWidth: true }
                Rectangle {
                    visible: panel.videoMetaLabel.length > 0
                    radius: 8
                    color: "#1FFFFFFF"
                    implicitWidth: metaLbl.implicitWidth + 16
                    implicitHeight: 24
                    QQC2.Label {
                        id: metaLbl
                        anchors.centerIn: parent
                        text: panel.videoMetaLabel
                        color: panel.textSecondary
                        font.pixelSize: 11
                    }
                }
            }

            // Preview surface
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 230
                radius: 12
                color: "#000000"
                border.width: 1
                border.color: "#22FFFFFF"
                clip: true

                MediaPlayer {
                    id: previewPlayer
                    source: panel.previewReady ? panel.previewUrl : ""
                    loops: panel.loopPlayback ? MediaPlayer.Infinite : 1
                    playbackRate: panel.playbackRate
                    videoOutput: previewVideoOut
                    // Keep preview muted so only the live desktop wallpaper outputs audio
                    onMediaStatusChanged: {
                        if (mediaStatus === MediaPlayer.EndOfMedia && panel.loopPlayback && !panel.paused) {
                            position = 0
                            play()
                        } else if ((mediaStatus === MediaPlayer.LoadedMedia || mediaStatus === MediaPlayer.BufferedMedia)
                            && panel.previewReady && !panel.paused && playbackState !== MediaPlayer.PlayingState) {
                            play()
                        }
                    }
                }

                VideoOutput {
                    id: previewVideoOut
                    width: 640
                    height: 360
                    fillMode: VideoOutput.Stretch
                    Component.onCompleted: {
                        if ("endOfStreamPolicy" in previewVideoOut) {
                            previewVideoOut["endOfStreamPolicy"] = 1
                        }
                    }
                }

                ShaderEffectSource {
                    id: previewVideoSource
                    sourceItem: previewVideoOut
                    live: panel.previewReady
                    hideSource: true
                    smooth: true
                    textureSize: Qt.size(640, 360)
                }

                Image {
                    id: previewAtlasImg
                    source: atlas.atlasUrl
                    visible: false
                    smooth: true
                    mipmap: false
                    cache: false
                }

                ShaderEffect {
                    anchors.fill: parent
                    visible: previewAtlasImg.status === Image.Ready && previewVideoOut.sourceRect.width > 0

                    property var uVideo: previewVideoSource
                    property var uAtlas: previewAtlasImg

                    readonly property real previewCellW: Math.max(4, panel.charSize * 0.65)
                    readonly property real previewCellH: Math.max(6, Math.round(previewCellW * atlas.cellAspect))

                    property vector4d uScreenAndVideo: Qt.vector4d(
                        Math.max(1, width),
                        Math.max(1, height),
                        previewVideoOut.sourceRect.width > 0 ? previewVideoOut.sourceRect.width : panel.previewVideoW,
                        previewVideoOut.sourceRect.height > 0 ? previewVideoOut.sourceRect.height : panel.previewVideoH
                    )
                    property vector4d uCellAndAtlas: Qt.vector4d(
                        previewCellW,
                        previewCellH,
                        Math.max(2, atlas.glyphCount),
                        panel.edgeBoost
                    )
                    property vector4d uToneAndCrt: Qt.vector4d(
                        panel.density,
                        panel.contrast,
                        panel.brightness,
                        panel.scanlines ? panel.scanlineIntensity : 0.0
                    )
                    property vector4d uColorAndQuality: Qt.vector4d(
                        panel.gamma,
                        panel.fitMode,
                        panel.renderQuality,
                        1.0
                    )

                    fragmentShader: Qt.resolvedUrl("../shaders/ascii.frag.qsb")
                }

                QQC2.Label {
                    anchors.centerIn: parent
                    visible: previewVideoOut.sourceRect.width <= 0
                    text: "Loading GPU ASCII preview..."
                    color: panel.textSecondary
                    font.pixelSize: 12
                }
            }

            // Seek bar & timestamps (synced with live desktop wallpaper when available, else preview)
            RowLayout {
                Layout.fillWidth: true
                spacing: 10

                QQC2.Label {
                    text: panel.formatTime(AsciiBridge.durationMs > 0 ? AsciiBridge.positionMs : previewPlayer.position)
                    color: panel.textSecondary
                    font.pixelSize: 11
                    font.family: "monospace"
                }

                QQC2.Slider {
                    id: seekSlider
                    Layout.fillWidth: true
                    from: 0
                    to: Math.max(1, AsciiBridge.durationMs > 0 ? AsciiBridge.durationMs : previewPlayer.duration)
                    value: panel.userSeeking ? value : (AsciiBridge.durationMs > 0 ? AsciiBridge.positionMs : previewPlayer.position)

                    onPressedChanged: {
                        panel.userSeeking = pressed
                        if (!pressed) {
                            const targetMs = Math.round(value)
                            AsciiBridge.seek(targetMs)
                            previewPlayer.position = targetMs
                        }
                    }

                    background: Rectangle {
                        x: seekSlider.leftPadding
                        y: seekSlider.topPadding + seekSlider.availableHeight / 2 - height / 2
                        width: seekSlider.availableWidth
                        height: 4
                        radius: 2
                        color: "#26FFFFFF"

                        Rectangle {
                            width: seekSlider.visualPosition * parent.width
                            height: parent.height
                            radius: 2
                            color: panel.accent
                        }
                    }
                    handle: Rectangle {
                        x: seekSlider.leftPadding + seekSlider.visualPosition * (seekSlider.availableWidth - width)
                        y: seekSlider.topPadding + seekSlider.availableHeight / 2 - height / 2
                        width: 13
                        height: 13
                        radius: 6.5
                        color: "#F8FAFC"
                        border.color: panel.accent
                        border.width: 2
                    }
                }

                QQC2.Label {
                    text: panel.formatTime(AsciiBridge.durationMs > 0 ? AsciiBridge.durationMs : previewPlayer.duration)
                    color: panel.textSecondary
                    font.pixelSize: 11
                    font.family: "monospace"
                }
            }

            // Playback transport bar
            RowLayout {
                Layout.fillWidth: true
                spacing: 8

                PillButton {
                    readonly property bool playingState: AsciiBridge.durationMs > 0
                        ? AsciiBridge.playing
                        : (previewPlayer.playbackState === MediaPlayer.PlayingState)
                    iconGlyph: playingState ? "⏸" : "▶"
                    label: playingState ? "Pause" : (AsciiBridge.stopped ? "Play" : "Resume")
                    primary: true
                    onClicked: {
                        if (playingState) {
                            panel.paused = true
                            AsciiBridge.pause()
                            previewPlayer.pause()
                        } else {
                            panel.paused = false
                            AsciiBridge.play()
                            previewPlayer.play()
                        }
                        panel.settingsEdited()
                    }
                }

                PillButton {
                    iconGlyph: "⏹"
                    label: "Stop"
                    onClicked: {
                        panel.paused = true
                        AsciiBridge.stop()
                        previewPlayer.stop()
                        panel.settingsEdited()
                    }
                }

                PillButton {
                    iconGlyph: "↻"
                    label: "Loop"
                    active: panel.loopPlayback
                    onClicked: {
                        panel.loopPlayback = !panel.loopPlayback
                        AsciiBridge.setLoopPlayback(panel.loopPlayback)
                        panel.settingsEdited()
                    }
                }

                Item { Layout.fillWidth: true }

                PillButton {
                    iconGlyph: panel.muted ? "🔇" : "🔊"
                    active: !panel.muted
                    onClicked: {
                        panel.muted = !panel.muted
                        AsciiBridge.setMuted(panel.muted)
                        panel.settingsEdited()
                    }
                }

                QQC2.Slider {
                    id: volSlider
                    Layout.preferredWidth: 96
                    from: 0.0
                    to: 1.0
                    stepSize: 0.02
                    value: panel.volume
                    onMoved: {
                        panel.volume = value
                        if (value > 0.01 && panel.muted) {
                            panel.muted = false
                            AsciiBridge.setMuted(false)
                        }
                        AsciiBridge.setVolume(value)
                        panel.settingsEdited()
                    }
                }

                QQC2.Label {
                    text: Math.round(panel.volume * 100) + "%"
                    color: panel.textSecondary
                    font.pixelSize: 11
                    font.family: "monospace"
                    Layout.preferredWidth: 34
                }
            }
        }

        // 2. Video Source Browser
        GlassCard {
            QQC2.Label {
                text: "Video Source"
                color: panel.textPrimary
                font.pixelSize: 13
                font.weight: Font.DemiBold
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: 34
                    radius: 9
                    color: "#1AFFFFFF"
                    border.width: 1
                    border.color: pathInput.activeFocus ? panel.accent : "#24FFFFFF"

                    QQC2.TextField {
                        id: pathInput
                        anchors.fill: parent
                        anchors.leftMargin: 8
                        anchors.rightMargin: 8
                        background: null
                        color: panel.textPrimary
                        placeholderText: "Default Luffy MP4 (or enter / browse any MP4)"
                        placeholderTextColor: "#64748B"
                        text: panel.videoPath
                        font.pixelSize: 12
                        onEditingFinished: {
                            const check = atlas.validateVideo(text.length > 0 ? text : atlas.defaultVideoUrl.toString())
                            if (check.valid || text.trim().length === 0) {
                                panel.validationError = ""
                                panel.videoPath = text.trim()
                                panel.settingsEdited()
                            } else {
                                panel.validationError = check.error
                            }
                        }
                    }
                }

                PillButton {
                    iconGlyph: "📂"
                    label: "Browse"
                    primary: true
                    onClicked: fileDialog.open()
                }

                PillButton {
                    label: "Default"
                    onClicked: {
                        panel.validationError = ""
                        panel.videoPath = ""
                        panel.settingsEdited()
                    }
                }
            }

            Rectangle {
                visible: panel.validationError.length > 0
                Layout.fillWidth: true
                implicitHeight: errLbl.implicitHeight + 14
                radius: 9
                color: panel.dangerBg
                border.width: 1
                border.color: panel.dangerBorder

                QQC2.Label {
                    id: errLbl
                    anchors {
                        left: parent.left
                        right: parent.right
                        verticalCenter: parent.verticalCenter
                        margins: 10
                    }
                    wrapMode: Text.Wrap
                    text: panel.validationError
                    color: "#FECACA"
                    font.pixelSize: 12
                }
            }
        }

        // 3. ASCII & Color Tuning
        GlassCard {
            QQC2.Label {
                text: "ASCII Character & Color Rendering"
                color: panel.textPrimary
                font.pixelSize: 13
                font.weight: Font.DemiBold
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 10

                QQC2.Label {
                    text: "Character Set"
                    color: panel.textSecondary
                    font.pixelSize: 12
                    Layout.preferredWidth: 128
                }

                QQC2.ComboBox {
                    id: rampBox
                    Layout.fillWidth: true
                    model: [
                        { text: "Anime Balanced (25 chars)", value: "anime" },
                        { text: "Compact High-Contrast (10 chars)", value: "compact" },
                        { text: "Dense Gradient (68 chars)", value: "dense" },
                        { text: "Minimal Blocks (5 chars)", value: "minimal" },
                        { text: "Symbols (18 chars)", value: "symbols" },
                        { text: "Custom Characters", value: "custom" }
                    ]
                    textRole: "text"
                    valueRole: "value"
                    currentIndex: {
                        for (let i = 0; i < model.length; ++i) {
                            if (model[i].value === panel.rampPreset) return i
                        }
                        return 0
                    }
                    onActivated: {
                        panel.rampPreset = currentValue
                        panel.settingsEdited()
                    }
                }

                QQC2.ComboBox {
                    id: fontBox
                    Layout.preferredWidth: 185
                    model: atlas.monospaceFonts
                    currentIndex: {
                        const idx = model.indexOf(panel.fontFamily)
                        return idx >= 0 ? idx : 0
                    }
                    onActivated: {
                        panel.fontFamily = currentText
                        panel.settingsEdited()
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                visible: panel.rampPreset === "custom"

                QQC2.Label {
                    text: "Custom Chars"
                    color: panel.textSecondary
                    font.pixelSize: 12
                    Layout.preferredWidth: 128
                }

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: 32
                    radius: 9
                    color: "#1AFFFFFF"
                    border.width: 1
                    border.color: customField.activeFocus ? panel.accent : "#24FFFFFF"

                    QQC2.TextField {
                        id: customField
                        anchors.fill: parent
                        anchors.leftMargin: 8
                        anchors.rightMargin: 8
                        background: null
                        color: panel.textPrimary
                        font.family: "monospace"
                        font.pixelSize: 12
                        text: panel.customChars
                        placeholderText: "e.g.  .:-=+*#%@"
                        onTextEdited: {
                            panel.customChars = text
                            panel.settingsEdited()
                        }
                    }
                }
            }

            GlassSliderRow {
                label: "Character Size"
                from: 5; to: 28; stepSize: 1
                value: panel.charSize
                displayValue: Math.round(panel.charSize) + " px"
                onMovedValue: function(v) { panel.charSize = Math.round(v); panel.settingsEdited() }
            }

            GlassSliderRow {
                label: "Character Density"
                from: 0.30; to: 2.20; stepSize: 0.05
                value: panel.density
                displayValue: panel.density.toFixed(2)
                onMovedValue: function(v) { panel.density = v; panel.settingsEdited() }
            }

            GlassSliderRow {
                label: "Brightness"
                from: -0.50; to: 0.50; stepSize: 0.02
                value: panel.brightness
                displayValue: (panel.brightness >= 0 ? "+" : "") + panel.brightness.toFixed(2)
                onMovedValue: function(v) { panel.brightness = v; panel.settingsEdited() }
            }

            GlassSliderRow {
                label: "Contrast"
                from: 0.40; to: 2.50; stepSize: 0.05
                value: panel.contrast
                displayValue: panel.contrast.toFixed(2)
                onMovedValue: function(v) { panel.contrast = v; panel.settingsEdited() }
            }

            GlassSliderRow {
                label: "Gamma"
                from: 0.40; to: 2.20; stepSize: 0.05
                value: panel.gamma
                displayValue: panel.gamma.toFixed(2)
                onMovedValue: function(v) { panel.gamma = v; panel.settingsEdited() }
            }

            GlassSliderRow {
                label: "Edge Sharpness"
                from: 0.0; to: 1.0; stepSize: 0.05
                value: panel.edgeBoost
                displayValue: panel.edgeBoost.toFixed(2)
                onMovedValue: function(v) { panel.edgeBoost = v; panel.settingsEdited() }
            }
        }

        // 4. Performance, Aspect Fit & CRT Scanlines
        GlassCard {
            QQC2.Label {
                text: "Performance & Display"
                color: panel.textPrimary
                font.pixelSize: 13
                font.weight: Font.DemiBold
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 10

                QQC2.Label {
                    text: "Render Quality"
                    color: panel.textSecondary
                    font.pixelSize: 12
                    Layout.preferredWidth: 128
                }

                QQC2.ComboBox {
                    Layout.fillWidth: true
                    model: [
                        { text: "Performance (360p FBO, 1-tap)", value: 0 },
                        { text: "Balanced (540p FBO, 5-tap)", value: 1 },
                        { text: "High (720p FBO, 9-tap)", value: 2 },
                        { text: "Ultra (1080p FBO, 9-tap)", value: 3 }
                    ]
                    textRole: "text"
                    valueRole: "value"
                    currentIndex: Math.max(0, Math.min(3, panel.renderQuality))
                    onActivated: {
                        panel.renderQuality = currentValue
                        panel.settingsEdited()
                    }
                }

                QQC2.ComboBox {
                    Layout.preferredWidth: 165
                    model: [
                        { text: "Fill (Cover)", value: 0 },
                        { text: "Fit (Letterbox)", value: 1 }
                    ]
                    textRole: "text"
                    valueRole: "value"
                    currentIndex: Math.max(0, Math.min(1, panel.fitMode))
                    onActivated: {
                        panel.fitMode = currentValue
                        panel.settingsEdited()
                    }
                }
            }

            GlassSliderRow {
                label: "Playback Speed"
                from: 0.25; to: 2.0; stepSize: 0.05
                value: panel.playbackRate
                displayValue: panel.playbackRate.toFixed(2) + "x"
                onMovedValue: function(v) { panel.playbackRate = v; panel.settingsEdited() }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 10

                PillButton {
                    iconGlyph: panel.scanlines ? "✓" : ""
                    label: "CRT Scanlines"
                    active: panel.scanlines
                    onClicked: {
                        panel.scanlines = !panel.scanlines
                        panel.settingsEdited()
                    }
                }

                Item { Layout.preferredWidth: 8 }

                QQC2.Slider {
                    Layout.fillWidth: true
                    enabled: panel.scanlines
                    opacity: panel.scanlines ? 1.0 : 0.4
                    from: 0.05
                    to: 0.70
                    stepSize: 0.05
                    value: panel.scanlineIntensity
                    onMoved: {
                        panel.scanlineIntensity = value
                        panel.settingsEdited()
                    }
                }

                QQC2.Label {
                    text: Math.round(panel.scanlineIntensity * 100) + "%"
                    color: panel.textSecondary
                    font.pixelSize: 11
                    font.family: "monospace"
                    Layout.preferredWidth: 38
                }
            }
        }
    }
}
