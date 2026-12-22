#include "AsciiAtlas.h"
#include "ConfigStore.h"

#include <QCoreApplication>
#include <QDir>
#include <QEventLoop>
#include <QFileInfo>
#include <QGuiApplication>
#include <QImage>
#include <QPointer>
#include <QProcess>
#include <QQmlComponent>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QSGRendererInterface>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QTimer>
#include <QUrl>
#include <QVariantMap>

#include <cstdio>
#include <functional>

#define CHECK(cond, msg) \
    do { \
        if (!(cond)) { \
            std::fprintf(stderr, "[ascii-live-switch-test] FAIL: %s\n", (msg)); \
            return 1; \
        } \
    } while (false)

namespace {

bool generateTestMp4(const QString &outPath, const QString &color)
{
    QProcess proc;
    proc.start(QStringLiteral("ffmpeg"), {
        QStringLiteral("-y"),
        QStringLiteral("-v"), QStringLiteral("error"),
        QStringLiteral("-f"), QStringLiteral("lavfi"),
        QStringLiteral("-i"), QStringLiteral("color=c=%1:s=320x180:d=1.5:r=10").arg(color),
        QStringLiteral("-c:v"), QStringLiteral("libx264"),
        QStringLiteral("-pix_fmt"), QStringLiteral("yuv420p"),
        outPath
    });
    if (!proc.waitForFinished(15000)) {
        proc.kill();
        return false;
    }
    if (proc.exitStatus() == QProcess::NormalExit && proc.exitCode() == 0 && QFileInfo::exists(outPath)) {
        return true;
    }
    // Fallback to mpeg4 if libx264 is unavailable
    QProcess fallback;
    fallback.start(QStringLiteral("ffmpeg"), {
        QStringLiteral("-y"),
        QStringLiteral("-v"), QStringLiteral("error"),
        QStringLiteral("-f"), QStringLiteral("lavfi"),
        QStringLiteral("-i"), QStringLiteral("color=c=%1:s=320x180:d=1.5:r=10").arg(color),
        QStringLiteral("-c:v"), QStringLiteral("mpeg4"),
        outPath
    });
    if (!fallback.waitForFinished(15000)) {
        fallback.kill();
        return false;
    }
    return fallback.exitStatus() == QProcess::NormalExit
        && fallback.exitCode() == 0
        && QFileInfo::exists(outPath);
}

bool waitUntil(int timeoutMs, const std::function<bool()> &pred)
{
    if (pred()) {
        return true;
    }
    QEventLoop loop;
    QTimer poll;
    QTimer timeout;
    timeout.setSingleShot(true);
    QObject::connect(&poll, &QTimer::timeout, &loop, [&]() {
        if (pred()) {
            loop.quit();
        }
    });
    QObject::connect(&timeout, &QTimer::timeout, &loop, &QEventLoop::quit);
    poll.start(25);
    timeout.start(timeoutMs);
    loop.exec();
    return pred();
}

QObject *findMediaPlayer(QObject *root)
{
    if (!root) {
        return nullptr;
    }
    const auto children = root->findChildren<QObject *>();
    for (QObject *obj : children) {
        if (obj && obj->inherits("QMediaPlayer")) {
            return obj;
        }
    }
    return nullptr;
}

QObject *findFileDialog(QObject *root)
{
    if (!root) {
        return nullptr;
    }
    const auto children = root->findChildren<QObject *>();
    for (QObject *obj : children) {
        if (obj && obj->metaObject() && QByteArray(obj->metaObject()->className()).contains("FileDialog")) {
            return obj;
        }
    }
    return nullptr;
}

} // namespace

int main(int argc, char **argv)
{
    QTemporaryDir tempDir;
    CHECK(tempDir.isValid(), "Temporary directory must be valid");

    const QString xdgConfig = tempDir.path() + QStringLiteral("/xdg");
    const QString fakeHome = tempDir.path() + QStringLiteral("/home");
    QDir().mkpath(xdgConfig);
    QDir().mkpath(fakeHome);

    qputenv("XDG_CONFIG_HOME", xdgConfig.toUtf8());
    qputenv("HOME", fakeHome.toUtf8());
    if (qEnvironmentVariableIsEmpty("QT_QPA_PLATFORM")) {
        qputenv("QT_QPA_PLATFORM", "offscreen");
    }

    QGuiApplication app(argc, argv);

    const QString dirA = tempDir.path() + QStringLiteral("/My Videos #1");
    const QString dirB = tempDir.path() + QStringLiteral("/More Videos %20 & Clips");
    QDir().mkpath(dirA);
    QDir().mkpath(dirB);

    const QString videoA = dirA + QStringLiteral("/clip a.mp4");
    const QString videoB = dirB + QStringLiteral("/clip b.mp4");
    const QString videoC = dirB + QStringLiteral("/clip c.mp4");
    CHECK(generateTestMp4(videoA, QStringLiteral("red")), "Failed to generate test MP4 A with ffmpeg");
    CHECK(generateTestMp4(videoB, QStringLiteral("blue")), "Failed to generate test MP4 B with ffmpeg");
    CHECK(generateTestMp4(videoC, QStringLiteral("green")), "Failed to generate test MP4 C with ffmpeg");

    // 1. Verify AsciiAtlas::localFileUrl properly percent-encodes spaces and '#'
    AsciiAtlas atlas;
    const QUrl encodedDirA = atlas.localFileUrl(dirA);
    CHECK(encodedDirA.isValid() && encodedDirA.isLocalFile(), "localFileUrl must return a valid local file URL");
    CHECK(encodedDirA.toLocalFile() == dirA, "localFileUrl round-trip must preserve spaces and '#'");
    CHECK(encodedDirA.toString().contains(QStringLiteral("%23")), "localFileUrl must percent-encode '#' so it is not treated as URL fragment");

    // 2. Write initial config pointing to videoA (after QGuiApplication so QStandardPaths is initialized)
    ConfigStore writer;
    QVariantMap cfg = writer.load();
    cfg.insert(QStringLiteral("VideoPath"), videoA);
    CHECK(writer.save(cfg), "Initial ConfigStore::save must succeed");

    // 3. Load AsciiSurface.qml in QQmlApplicationEngine/QQmlEngine
    QQmlEngine engine;
    engine.addImportPath(QCoreApplication::applicationDirPath() + QStringLiteral("/qml"));

    QQmlComponent surfaceComp(&engine);
    surfaceComp.loadFromModule(QStringLiteral("org.ascii.luffy"), QStringLiteral("AsciiSurface"));
    if (surfaceComp.isError()) {
        for (const QQmlError &err : surfaceComp.errors()) {
            std::fprintf(stderr, "[ascii-live-switch-test] QML error: %s\n", qPrintable(err.toString()));
        }
        return 1;
    }

    QQuickWindow window;
    window.resize(320, 180);

    QVariantMap initialProps;
    initialProps.insert(QStringLiteral("width"), 320);
    initialProps.insert(QStringLiteral("height"), 180);
    initialProps.insert(QStringLiteral("bridgeHost"), true);
    initialProps.insert(QStringLiteral("syncBridgeConfig"), true);

    QObject *surfaceObj = surfaceComp.createWithInitialProperties(initialProps);
    CHECK(surfaceObj != nullptr, "AsciiSurface must instantiate");
    auto *surfaceItem = qobject_cast<QQuickItem *>(surfaceObj);
    CHECK(surfaceItem != nullptr, "AsciiSurface must be a QQuickItem");
    surfaceItem->setParentItem(window.contentItem());
    window.show();

    auto *pipelineHost = surfaceObj->findChild<QQuickItem *>(QStringLiteral("pipelineHost"));
    auto *blackBackdrop = surfaceObj->findChild<QQuickItem *>(QStringLiteral("blackBackdrop"));
    auto *videoSource = surfaceObj->findChild<QQuickItem *>(QStringLiteral("videoSource"));
    auto *asciiShader = surfaceObj->findChild<QQuickItem *>(QStringLiteral("asciiShader"));
    CHECK(pipelineHost != nullptr && blackBackdrop != nullptr && videoSource != nullptr && asciiShader != nullptr,
          "AsciiSurface must expose pipelineHost, blackBackdrop, videoSource, and asciiShader");
    CHECK(pipelineHost->isVisible(), "pipelineHost must remain visible so Qt Quick renders VideoOutput for ShaderEffectSource");
    CHECK(qFuzzyCompare(pipelineHost->opacity(), 1.0), "pipelineHost opacity must be 1.0");
    CHECK(pipelineHost->z() < blackBackdrop->z() && blackBackdrop->z() < asciiShader->z(),
          "Visual stacking must be pipelineHost < blackBackdrop < asciiShader");
    CHECK(videoSource->property("live").toBool() && videoSource->property("hideSource").toBool(),
          "videoSource must have live=true and hideSource=true");

    // Wait for initial videoA to spawn its generation-scoped pipeline and start playing
    const bool loadedA = waitUntil(6000, [&]() {
        QObject *p = findMediaPlayer(surfaceObj);
        return p != nullptr
            && surfaceObj->property("activeVideoPath").toString() == videoA
            && surfaceObj->property("hasLoadedMedia").toBool()
            && surfaceObj->property("hasValidFrame").toBool()
            && asciiShader->isVisible()
            && videoSource->property("sourceItem").value<QObject *>() != nullptr
            && p->property("source").toUrl() == QUrl::fromLocalFile(videoA)
            && p->property("playbackState").toInt() == 1
            && surfaceObj->property("pipelineCreatedCount").toInt() == 1
            && surfaceObj->property("pipelineDestroyedCount").toInt() == 0;
    });
    if (!loadedA) {
        QObject *p = findMediaPlayer(surfaceObj);
        QObject *pipe = surfaceObj->property("activePipeline").value<QObject *>();
        QObject *out = pipe ? pipe->property("output").value<QObject *>() : nullptr;
        std::fprintf(stderr,
            "[ascii-live-switch-test] diag: activeVideoPath=%s hasLoadedMedia=%d hasValidFrame=%d hasDecodedFrame=%d mediaTransitionReady=%d seq=%d committed=%d frameSeq=%d shaderVis=%d srcItem=%p srcRect=%s mediaStatus=%d created=%d destroyed=%d playerSource=%s playbackState=%d err=%s\n",
            qPrintable(surfaceObj->property("activeVideoPath").toString()),
            surfaceObj->property("hasLoadedMedia").toBool() ? 1 : 0,
            surfaceObj->property("hasValidFrame").toBool() ? 1 : 0,
            surfaceObj->property("hasDecodedFrame").toBool() ? 1 : 0,
            surfaceObj->property("mediaTransitionReady").toBool() ? 1 : 0,
            surfaceObj->property("videoSwitchSeq").toInt(),
            surfaceObj->property("sourceCommittedSeq").toInt(),
            surfaceObj->property("activeFrameSeq").toInt(),
            asciiShader->isVisible() ? 1 : 0,
            static_cast<void *>(videoSource->property("sourceItem").value<QObject *>()),
            out ? qPrintable(QStringLiteral("%1x%2").arg(out->property("sourceRect").toRectF().width()).arg(out->property("sourceRect").toRectF().height())) : "<null>",
            p ? p->property("mediaStatus").toInt() : -1,
            surfaceObj->property("pipelineCreatedCount").toInt(),
            surfaceObj->property("pipelineDestroyedCount").toInt(),
            p ? qPrintable(p->property("source").toUrl().toString()) : "<null>",
            p ? p->property("playbackState").toInt() : -1,
            qPrintable(surfaceObj->property("activeErrorText").toString()));
    }
    CHECK(loadedA, "Initial videoA must create 1 pipeline, deliver frame to ShaderEffectSource, and show asciiShader");
    QPointer<QObject> outputA = videoSource->property("sourceItem").value<QObject *>();

    bool pixelReadbackVerified = false;
    if (window.rendererInterface()
        && QSGRendererInterface::isApiRhiBased(window.rendererInterface()->graphicsApi())) {
        QImage grabbed = window.grabWindow();
        CHECK(!grabbed.isNull(), "RHI grabWindow must return a valid image");
        bool hasNonBlack = false;
        for (int y = 0; y < grabbed.height() && !hasNonBlack; y += 4) {
            for (int x = 0; x < grabbed.width(); x += 4) {
                const QRgb px = grabbed.pixel(x, y);
                if (qRed(px) > 10 || qGreen(px) > 10 || qBlue(px) > 10) {
                    hasNonBlack = true;
                    break;
                }
            }
        }
        CHECK(hasNonBlack, "RHI-rendered AsciiSurface must contain non-black ASCII pixels for bright red test video");
        pixelReadbackVerified = true;
    }

    // 4. Atomically update config.json to videoB: old pipeline destroyed, fresh pipeline created
    const int seqBeforeB = surfaceObj->property("videoSwitchSeq").toInt();
    cfg.insert(QStringLiteral("VideoPath"), videoB);
    CHECK(writer.save(cfg), "ConfigStore::save for videoB must succeed");

    const bool switchedToB = waitUntil(6000, [&]() {
        QObject *p = findMediaPlayer(surfaceObj);
        QObject *pipe = surfaceObj->property("activePipeline").value<QObject *>();
        QObject *pipeOut = pipe ? pipe->property("output").value<QObject *>() : nullptr;
        QObject *srcItem = videoSource->property("sourceItem").value<QObject *>();
        return p != nullptr
            && surfaceObj->property("activeVideoPath").toString() == videoB
            && surfaceObj->property("hasValidFrame").toBool()
            && asciiShader->isVisible()
            && srcItem != nullptr
            && srcItem == pipeOut
            && outputA.isNull()
            && p->property("source").toUrl() == QUrl::fromLocalFile(videoB)
            && p->property("playbackState").toInt() == 1
            && surfaceObj->property("videoSwitchSeq").toInt() > seqBeforeB
            && surfaceObj->property("pipelineCreatedCount").toInt() == 2
            && surfaceObj->property("pipelineDestroyedCount").toInt() == 1;
    });
    if (!switchedToB) {
        QObject *p = findMediaPlayer(surfaceObj);
        std::fprintf(stderr,
            "[ascii-live-switch-test] diagB: activeVideoPath=%s hasValidFrame=%d shaderVis=%d srcItem=%p outputA_null=%d seq=%d frameSeq=%d created=%d destroyed=%d playbackState=%d\n",
            qPrintable(surfaceObj->property("activeVideoPath").toString()),
            surfaceObj->property("hasValidFrame").toBool() ? 1 : 0,
            asciiShader->isVisible() ? 1 : 0,
            static_cast<void *>(videoSource->property("sourceItem").value<QObject *>()),
            outputA.isNull() ? 1 : 0,
            surfaceObj->property("videoSwitchSeq").toInt(),
            surfaceObj->property("activeFrameSeq").toInt(),
            surfaceObj->property("pipelineCreatedCount").toInt(),
            surfaceObj->property("pipelineDestroyedCount").toInt(),
            p ? p->property("playbackState").toInt() : -1);
    }
    CHECK(switchedToB, "Switching to videoB must destroy old pipeline, create fresh pipeline, and update videoSource.sourceItem");

    // 4b. Rapid A -> B -> C switching must skip intermediate decoders and only create 1 new pipeline
    const int seqBeforeRapid = surfaceObj->property("videoSwitchSeq").toInt();
    const int createdBeforeRapid = surfaceObj->property("pipelineCreatedCount").toInt();
    const int destroyedBeforeRapid = surfaceObj->property("pipelineDestroyedCount").toInt();
    QMetaObject::invokeMethod(surfaceObj, "beginVideoSwitch", Q_ARG(QVariant, QVariant::fromValue(QUrl::fromLocalFile(videoA))));
    QMetaObject::invokeMethod(surfaceObj, "beginVideoSwitch", Q_ARG(QVariant, QVariant::fromValue(QUrl::fromLocalFile(videoB))));
    QMetaObject::invokeMethod(surfaceObj, "beginVideoSwitch", Q_ARG(QVariant, QVariant::fromValue(QUrl::fromLocalFile(videoC))));

    CHECK(surfaceObj->property("videoSwitchSeq").toInt() == seqBeforeRapid + 3, "rapid A->B->C must advance videoSwitchSeq by 3");
    CHECK(surfaceObj->property("pendingVideoUrlStr").toString() == QUrl::fromLocalFile(videoC).toString(),
          "pendingVideoUrlStr must track the latest requested video C");
    CHECK(surfaceObj->property("sourceCommittedSeq").toInt() == -1, "sourceCommittedSeq must reset to -1 during transition");
    CHECK(!surfaceObj->property("mediaTransitionReady").toBool(), "mediaTransitionReady must be false during transition");
    CHECK(surfaceObj->property("activeFrameSeq").toInt() == -1, "activeFrameSeq must stay -1 during transition");
    CHECK(!surfaceObj->property("hasDecodedFrame").toBool(), "hasDecodedFrame must stay false during transition");
    CHECK(surfaceObj->property("isSwitchingVideo").toBool(), "isSwitchingVideo must remain true during transition");
    CHECK(!surfaceObj->property("hasValidFrame").toBool(), "hasValidFrame must remain false during transition");
    CHECK(surfaceObj->property("pipelineDestroyedCount").toInt() == destroyedBeforeRapid + 1,
          "previous active pipeline must be retired immediately on switch");

    // Simulate a stale deferred callback from an earlier generation
    QMetaObject::invokeMethod(
        surfaceObj,
        "spawnPipeline",
        Q_ARG(QVariant, seqBeforeRapid),
        Q_ARG(QVariant, QVariant::fromValue(QUrl::fromLocalFile(videoA))));
    CHECK(surfaceObj->property("pipelineCreatedCount").toInt() == createdBeforeRapid,
          "Stale spawnPipeline callback must be rejected without creating a pipeline");

    const bool committedLatest = waitUntil(6000, [&]() {
        QObject *p = findMediaPlayer(surfaceObj);
        return p != nullptr
            && p->property("source").toUrl() == QUrl::fromLocalFile(videoC)
            && p->property("playbackState").toInt() == 1
            && surfaceObj->property("hasValidFrame").toBool()
            && surfaceObj->property("sourceCommittedSeq").toInt() == surfaceObj->property("videoSwitchSeq").toInt();
    });
    CHECK(committedLatest, "Latest rapid-switch target C must commit sourceCommittedSeq and play");
    CHECK(surfaceObj->property("pipelineCreatedCount").toInt() == createdBeforeRapid + 1,
          "Rapid A->B->C must only allocate 1 decoder instance (for C)");

    // Verify shared AudioOutput is attached to the active pipeline's player
    QObject *activePlayer = findMediaPlayer(surfaceObj);
    CHECK(activePlayer != nullptr && activePlayer->property("audioOutput").value<QObject *>() != nullptr,
          "Active MediaPlayer must stay connected to shared AudioOutput after pipeline retirement");

    // 4c. Verify pause/resume and looping work on the active generation-scoped pipeline
    surfaceObj->setProperty("paused", true);
    CHECK(waitUntil(2000, [&]() {
        QObject *p = findMediaPlayer(surfaceObj);
        return p != nullptr && p->property("playbackState").toInt() == 2; // PausedState
    }), "Pause must pause active pipeline");
    surfaceObj->setProperty("paused", false);
    CHECK(waitUntil(2000, [&]() {
        QObject *p = findMediaPlayer(surfaceObj);
        return p != nullptr && p->property("playbackState").toInt() == 1; // PlayingState
    }), "Resume must resume active pipeline");

    // 5. Invalid video selection while valid videoC is playing must preserve the currently playing video
    const QString preservedPathBeforeInvalid = surfaceObj->property("activeVideoPath").toString();
    const int createdBeforeInvalid = surfaceObj->property("pipelineCreatedCount").toInt();
    const int destroyedBeforeInvalid = surfaceObj->property("pipelineDestroyedCount").toInt();
    const QString missingVideo = tempDir.path() + QStringLiteral("/missing #bad.mp4");
    cfg.insert(QStringLiteral("VideoPath"), missingVideo);
    CHECK(writer.save(cfg), "ConfigStore::save for missingVideo must succeed");

    const bool errorReported = waitUntil(4000, [&]() {
        return !surfaceObj->property("activeErrorText").toString().isEmpty();
    });
    CHECK(errorReported, "Invalid video update must report activeErrorText");
    CHECK(surfaceObj->property("activeVideoPath").toString() == preservedPathBeforeInvalid,
          "Invalid video update must preserve currently playing activeVideoPath");
    CHECK(surfaceObj->property("hasValidFrame").toBool(),
          "Invalid video update must preserve hasValidFrame");
    CHECK(asciiShader->isVisible(),
          "Invalid video update must keep asciiShader visible");
    CHECK(videoSource->property("sourceItem").value<QObject *>() != nullptr,
          "Invalid video update must preserve videoSource.sourceItem");
    QObject *preservedPlayer = findMediaPlayer(surfaceObj);
    CHECK(preservedPlayer != nullptr
              && preservedPlayer->property("source").toUrl() == QUrl::fromLocalFile(videoC)
              && preservedPlayer->property("playbackState").toInt() == 1,
          "Invalid video update must keep current MediaPlayer (videoC) playing");
    CHECK(surfaceObj->property("pipelineCreatedCount").toInt() == createdBeforeInvalid
              && surfaceObj->property("pipelineDestroyedCount").toInt() == destroyedBeforeInvalid,
          "Invalid video update must not destroy or recreate the active pipeline");

    // 6. Recovery after invalid/error state: switching to valid videoB clears error and plays videoB
    cfg.insert(QStringLiteral("VideoPath"), videoB);
    CHECK(writer.save(cfg), "ConfigStore::save for recovery videoB must succeed");
    const bool recoveredB = waitUntil(6000, [&]() {
        QObject *p = findMediaPlayer(surfaceObj);
        return p != nullptr
            && surfaceObj->property("activeVideoPath").toString() == videoB
            && surfaceObj->property("activeErrorText").toString().isEmpty()
            && surfaceObj->property("hasValidFrame").toBool()
            && asciiShader->isVisible()
            && p->property("source").toUrl() == QUrl::fromLocalFile(videoB)
            && p->property("playbackState").toInt() == 1
            && (surfaceObj->property("pipelineCreatedCount").toInt() - surfaceObj->property("pipelineDestroyedCount").toInt()) == 1;
    });
    CHECK(recoveredB, "AsciiSurface must recover cleanly and play videoB with exactly 1 active decoder");

    delete surfaceObj;

    // 6. Verify ControlPanel.qml FileDialog.currentFolder URL encoding & Home fallback
    const QString controlPanelPath = QStringLiteral(ASCII_SOURCE_ROOT "/wallpaper/contents/ui/ControlPanel.qml");
    if (QFileInfo::exists(controlPanelPath)) {
        QQmlComponent panelComp(&engine, QUrl::fromLocalFile(controlPanelPath));
        if (panelComp.isError()) {
            for (const QQmlError &err : panelComp.errors()) {
                std::fprintf(stderr, "[ascii-live-switch-test] ControlPanel QML error: %s\n", qPrintable(err.toString()));
            }
            return 1;
        }
        QObject *panelObj = panelComp.create();
        CHECK(panelObj != nullptr, "ControlPanel.qml must instantiate");

        QObject *dialog = findFileDialog(panelObj);
        CHECK(dialog != nullptr, "ControlPanel.qml must contain FileDialog");

        panelObj->setProperty("videoPath", videoA);
        CHECK(dialog->property("currentFolder").toUrl() == QUrl::fromLocalFile(dirA),
              "FileDialog.currentFolder must encode directory with spaces and '#' via localFileUrl");

        panelObj->setProperty("videoPath", videoB);
        CHECK(dialog->property("currentFolder").toUrl() == QUrl::fromLocalFile(dirB),
              "FileDialog.currentFolder must encode directory with '%20' and '&' via localFileUrl");

        panelObj->setProperty("videoPath", QString());
        const QUrl homeUrl = QUrl::fromLocalFile(QStandardPaths::writableLocation(QStandardPaths::HomeLocation));
        const QUrl folderWhenEmpty = dialog->property("currentFolder").toUrl();
        CHECK(folderWhenEmpty.toLocalFile() == homeUrl.toLocalFile(),
              "FileDialog.currentFolder must fall back to HomeLocation when videoPath is empty");

        delete panelObj;
    }

    std::printf(
        "[ascii-live-switch-test] PASS: live QML MediaPlayer switching, ShaderEffectSource/pipelineHost visibility & stacking, invalid-video preservation, and FileDialog URL encoding verified (rhiPixelReadback=%s)\n",
        pixelReadbackVerified ? "verified" : "skipped-software-backend");
    return 0;
}
