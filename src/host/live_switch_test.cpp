#include "AsciiAtlas.h"
#include "ConfigStore.h"

#include <QCoreApplication>
#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDBusInterface>
#include <QDBusReply>
#include <QDir>
#include <QEventLoop>
#include <QFileInfo>
#include <QGuiApplication>
#include <QImage>
#include <QMetaMethod>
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

class PhaseInterceptor : public QObject
{
    Q_OBJECT
public:
    QObject *surface = nullptr;
    bool intercepted = false;

public slots:
    void onTransitionPhaseChanged()
    {
        if (!intercepted && surface
            && surface->property("transitionPhase").toString() == QLatin1String("capturing_new")
            && surface->property("hasValidFrame").toBool()) {
            intercepted = true;
            QMetaObject::invokeMethod(
                surface,
                "handleCaptureTimeout",
                Q_ARG(QVariant, QStringLiteral("capturing_new"))
            );
        }
    }
};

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
    surfaceComp.loadFromModule(QStringLiteral("org.ascii.wallpaper"), QStringLiteral("AsciiSurface"));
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
    initialProps.insert(QStringLiteral("transitionsAllowed"), true);
    initialProps.insert(QStringLiteral("transitionsEnabled"), true);
    initialProps.insert(QStringLiteral("applyReason"), QStringLiteral("manual"));
    initialProps.insert(QStringLiteral("applySeq"), 1);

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
    CHECK(surfaceObj->property("transitionCount").toInt() == 0,
          "Startup must NEVER execute a transition even when transitionsEnabled=true and applyReason=manual");
    CHECK(surfaceObj->property("startupComplete").toBool(),
          "startupComplete must become true after initial valid frame");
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

    // 6b. Verify authoritative ShaderEffectSource.scheduledUpdateCompleted capture sync (no software fallback)
    auto *oldCap = surfaceObj->findChild<QQuickItem *>(QStringLiteral("oldAsciiCapture"));
    auto *newCap = surfaceObj->findChild<QQuickItem *>(QStringLiteral("newAsciiCapture"));
    CHECK(oldCap != nullptr && newCap != nullptr, "AsciiSurface must expose oldAsciiCapture and newAsciiCapture");
    CHECK(oldCap->width() > 0 && oldCap->height() > 0 && newCap->width() > 0 && newCap->height() > 0,
          "oldAsciiCapture and newAsciiCapture must have non-zero geometry so Qt Quick schedules texture updates");
    CHECK(oldCap->z() < blackBackdrop->z() && newCap->z() < blackBackdrop->z(),
          "oldAsciiCapture and newAsciiCapture must sit behind blackBackdrop");
    CHECK(!surfaceObj->property("allowSoftwareCaptureFallbackForTesting").toBool(),
          "allowSoftwareCaptureFallbackForTesting must default to false in production");

    const int destroyedBeforeManual = surfaceObj->property("pipelineDestroyedCount").toInt();
    const int transCountBefore = surfaceObj->property("transitionCount").toInt();
    cfg.insert(QStringLiteral("TransitionsEnabled"), true);
    cfg.insert(QStringLiteral("ApplyReason"), QStringLiteral("manual"));
    cfg.insert(QStringLiteral("ApplySeq"), 2);
    cfg.insert(QStringLiteral("VideoPath"), videoA);
    CHECK(writer.save(cfg), "Manual Apply config save for videoA must succeed");

    // Normal renderer path (allowSoftwareCaptureFallbackForTesting=false):
    // Qt Quick's real scheduledUpdateCompleted drives capturing_old -> preparing_new -> capturing_new -> animating -> idle.
    const bool manualTransitionDone = waitUntil(6000, [&]() {
        QObject *p = findMediaPlayer(surfaceObj);
        return p != nullptr
            && surfaceObj->property("activeVideoPath").toString() == videoA
            && surfaceObj->property("committedVideoPath").toString() == videoA
            && surfaceObj->property("hasValidFrame").toBool()
            && surfaceObj->property("transitionPhase").toString() == QLatin1String("idle")
            && surfaceObj->property("transitionCount").toInt() == transCountBefore + 1
            && oldCap->property("sourceItem").value<QObject *>() == nullptr
            && newCap->property("sourceItem").value<QObject *>() == nullptr;
    });
    CHECK(manualTransitionDone, "Manual Apply must complete via real scheduledUpdateCompleted and release capture FBOs");

    // 6c. Delayed old capture timeout on normal renderer path must fall back to instant switch to videoB
    QMetaObject::invokeMethod(surfaceObj, "beginManualTransition",
                              Q_ARG(QVariant, QVariant::fromValue(QUrl::fromLocalFile(videoB))),
                              Q_ARG(QVariant, videoB), Q_ARG(QVariant, 320), Q_ARG(QVariant, 180));
    CHECK(surfaceObj->property("transitionPhase").toString() == QLatin1String("capturing_old"),
          "Must be in capturing_old before timeout");
    QMetaObject::invokeMethod(surfaceObj, "handleCaptureTimeout", Q_ARG(QVariant, QStringLiteral("capturing_old")));
    CHECK(surfaceObj->property("transitionPhase").toString() == QLatin1String("idle"),
          "Delayed old capture timeout must reset transitionPhase to idle");
    CHECK(oldCap->property("sourceItem").value<QObject *>() == nullptr
              && newCap->property("sourceItem").value<QObject *>() == nullptr,
          "Delayed old capture timeout must clear capture sources");
    CHECK(waitUntil(6000, [&]() {
        QObject *p = findMediaPlayer(surfaceObj);
        return p != nullptr
            && p->property("source").toUrl() == QUrl::fromLocalFile(videoB)
            && surfaceObj->property("activeVideoPath").toString() == videoB
            && surfaceObj->property("committedVideoPath").toString() == videoB
            && surfaceObj->property("hasValidFrame").toBool()
            && (surfaceObj->property("pipelineCreatedCount").toInt() - surfaceObj->property("pipelineDestroyedCount").toInt()) == 1;
    }), "Delayed old capture timeout must still switch desktop to videoB via instant fallback");

    // 6d. Rapid Apply across capturing_old, preparing_new, capturing_new, and animating must preserve committedVideoPath until latest finishes
    surfaceObj->setProperty("allowSoftwareCaptureFallbackForTesting", true);
    QMetaObject::invokeMethod(surfaceObj, "beginManualTransition",
                              Q_ARG(QVariant, QVariant::fromValue(QUrl::fromLocalFile(videoA))),
                              Q_ARG(QVariant, videoA), Q_ARG(QVariant, 320), Q_ARG(QVariant, 180));
    CHECK(surfaceObj->property("committedVideoPath").toString() == videoB,
          "committedVideoPath must remain videoB during capturing_old");
    QMetaObject::invokeMethod(surfaceObj, "beginManualTransition",
                              Q_ARG(QVariant, QVariant::fromValue(QUrl::fromLocalFile(videoC))),
                              Q_ARG(QVariant, videoC), Q_ARG(QVariant, 320), Q_ARG(QVariant, 180));
    CHECK(surfaceObj->property("committedVideoPath").toString() == videoB,
          "committedVideoPath must remain videoB after rapid Apply retargeting to videoC");
    CHECK(waitUntil(6000, [&]() {
        QObject *p = findMediaPlayer(surfaceObj);
        return p != nullptr
            && p->property("source").toUrl() == QUrl::fromLocalFile(videoC)
            && surfaceObj->property("committedVideoPath").toString() == videoC
            && surfaceObj->property("hasValidFrame").toBool()
            && surfaceObj->property("transitionPhase").toString() == QLatin1String("idle")
            && (surfaceObj->property("pipelineCreatedCount").toInt() - surfaceObj->property("pipelineDestroyedCount").toInt()) == 1;
    }), "Rapid Apply must settle on videoC, commit videoC, and leave 1 active decoder");
    surfaceObj->setProperty("allowSoftwareCaptureFallbackForTesting", false);

    // 6e. Failure recovery must restore committedVideoPath (videoC) AND previous playback snapshot
    surfaceObj->setProperty("playbackRate", 1.5);
    surfaceObj->setProperty("loopPlayback", false);
    surfaceObj->setProperty("volume", 0.42);
    surfaceObj->setProperty("muted", false);
    QMetaObject::invokeMethod(surfaceObj, "beginManualTransition",
                              Q_ARG(QVariant, QVariant::fromValue(QUrl::fromLocalFile(QStringLiteral("/tmp/nonexistent-transition-fail.mp4")))),
                              Q_ARG(QVariant, QStringLiteral("/tmp/nonexistent-transition-fail.mp4")),
                              Q_ARG(QVariant, 320), Q_ARG(QVariant, 180));
    // Mutate playback settings while pending transition is in flight
    surfaceObj->setProperty("playbackRate", 0.75);
    surfaceObj->setProperty("loopPlayback", true);
    surfaceObj->setProperty("volume", 0.9);
    surfaceObj->setProperty("muted", true);
    QMetaObject::invokeMethod(surfaceObj, "handleTransitionTimeout");
    CHECK(surfaceObj->property("transitionPhase").toString() == QLatin1String("idle"),
          "Failed transition recovery must reset transitionPhase to idle");
    CHECK(oldCap->property("sourceItem").value<QObject *>() == nullptr
              && newCap->property("sourceItem").value<QObject *>() == nullptr,
          "Failed transition recovery must release capture sources");
    CHECK(waitUntil(6000, [&]() {
        QObject *p = findMediaPlayer(surfaceObj);
        return p != nullptr
            && p->property("source").toUrl() == QUrl::fromLocalFile(videoC)
            && surfaceObj->property("activeVideoPath").toString() == videoC
            && surfaceObj->property("committedVideoPath").toString() == videoC
            && surfaceObj->property("hasValidFrame").toBool()
            && qFuzzyCompare(surfaceObj->property("playbackRate").toDouble(), 1.5)
            && !surfaceObj->property("loopPlayback").toBool()
            && qFuzzyCompare(surfaceObj->property("volume").toDouble(), 0.42)
            && !surfaceObj->property("muted").toBool()
            && (surfaceObj->property("pipelineCreatedCount").toInt() - surfaceObj->property("pipelineDestroyedCount").toInt()) == 1;
    }), "Failed transition recovery must restore committed videoC, all playback settings, and 1 active decoder");

    // 6f. Instant-reveal fallback in handleCaptureTimeout("capturing_new") must commit new wallpaper and playback snapshot
    surfaceObj->setProperty("loopPlayback", true);
    surfaceObj->setProperty("playbackRate", 1.25);
    PhaseInterceptor interceptor;
    interceptor.surface = surfaceObj;
    const int phasePropIdx = surfaceObj->metaObject()->indexOfProperty("transitionPhase");
    const int validPropIdx = surfaceObj->metaObject()->indexOfProperty("hasValidFrame");
    CHECK(phasePropIdx >= 0 && validPropIdx >= 0, "AsciiSurface must expose transitionPhase and hasValidFrame properties");
    const QMetaMethod phaseSig = surfaceObj->metaObject()->property(phasePropIdx).notifySignal();
    const QMetaMethod validSig = surfaceObj->metaObject()->property(validPropIdx).notifySignal();
    const int slotIdx = interceptor.metaObject()->indexOfSlot("onTransitionPhaseChanged()");
    CHECK(phaseSig.isValid() && validSig.isValid() && slotIdx >= 0, "PhaseInterceptor signal/slot must be valid");
    const QMetaObject::Connection phaseConn = QObject::connect(
        surfaceObj,
        phaseSig,
        &interceptor,
        interceptor.metaObject()->method(slotIdx)
    );
    const QMetaObject::Connection validConn = QObject::connect(
        surfaceObj,
        validSig,
        &interceptor,
        interceptor.metaObject()->method(slotIdx)
    );
    CHECK(static_cast<bool>(phaseConn) && static_cast<bool>(validConn), "PhaseInterceptor must connect to transitionPhaseChanged and hasValidFrameChanged");
    QMetaObject::invokeMethod(surfaceObj, "beginManualTransition",
                              Q_ARG(QVariant, QVariant::fromValue(QUrl::fromLocalFile(videoA))),
                              Q_ARG(QVariant, videoA), Q_ARG(QVariant, 320), Q_ARG(QVariant, 180));
    CHECK(waitUntil(6000, [&]() {
        return interceptor.intercepted && surfaceObj->property("transitionPhase").toString() == QLatin1String("idle");
    }), "capturing_new instant reveal must intercept capturing_new and reset transitionPhase to idle");
    QObject::disconnect(phaseConn);
    QObject::disconnect(validConn);
    CHECK(surfaceObj->property("committedVideoPath").toString() == videoA,
          "capturing_new instant reveal must commit videoA");
    CHECK(qFuzzyCompare(surfaceObj->property("committedPlaybackSnapshot").toMap().value(QStringLiteral("playbackRate")).toDouble(), 1.25),
          "capturing_new instant reveal must commit current playbackRate snapshot");

    // 6g. Instant-reveal fallback in handleTransitionTimeout() during animating must commit new wallpaper and playback snapshot
    surfaceObj->setProperty("playbackRate", 1.75);
    QMetaObject::invokeMethod(surfaceObj, "beginManualTransition",
                              Q_ARG(QVariant, QVariant::fromValue(QUrl::fromLocalFile(videoB))),
                              Q_ARG(QVariant, videoB), Q_ARG(QVariant, 320), Q_ARG(QVariant, 180));
    CHECK(waitUntil(6000, [&]() {
        return surfaceObj->property("transitionPhase").toString() == QLatin1String("animating")
            && surfaceObj->property("hasValidFrame").toBool();
    }), "Transition to videoB must reach animating with valid frame");
    QMetaObject::invokeMethod(surfaceObj, "handleTransitionTimeout");
    CHECK(surfaceObj->property("transitionPhase").toString() == QLatin1String("idle"),
          "animating timeout instant reveal must reset transitionPhase to idle");
    CHECK(surfaceObj->property("committedVideoPath").toString() == videoB,
          "animating timeout instant reveal must commit videoB");
    CHECK(qFuzzyCompare(surfaceObj->property("committedPlaybackSnapshot").toMap().value(QStringLiteral("playbackRate")).toDouble(), 1.75),
          "animating timeout instant reveal must commit current playbackRate snapshot");
    // Reset playbackRate to 1.0 before SettingsWindow tests
    surfaceObj->setProperty("playbackRate", 1.0);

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

    // 7. Verify SettingsWindow.qml Apply / Cancel / Preview Isolation / TransitionsEnabled persistence
    const QString settingsWindowPath = QStringLiteral(ASCII_SOURCE_ROOT "/wallpaper/contents/ui/SettingsWindow.qml");
    if (QFileInfo::exists(settingsWindowPath)) {
        // Seed config.json with videoA before opening SettingsWindow
        cfg.insert(QStringLiteral("VideoPath"), videoA);
        cfg.insert(QStringLiteral("TransitionsEnabled"), true);
        CHECK(writer.save(cfg), "Seed config.json with videoA must succeed");

        QQmlComponent studioComp(&engine, QUrl::fromLocalFile(settingsWindowPath));
        if (studioComp.isError()) {
            for (const QQmlError &err : studioComp.errors()) {
                std::fprintf(stderr, "[ascii-live-switch-test] SettingsWindow QML error: %s\n", qPrintable(err.toString()));
            }
            return 1;
        }
        QObject *studioObj = studioComp.create();
        CHECK(studioObj != nullptr, "SettingsWindow.qml must instantiate");

        QObject *previewSurface = studioObj->findChild<QObject *>();
        Q_UNUSED(previewSurface);
        CHECK(studioObj->property("appliedVideoPath").toString() == videoA,
              "SettingsWindow must initialize appliedVideoPath from config");
        CHECK(!studioObj->property("hasPendingWallpaper").toBool(),
              "SettingsWindow must start with no pending wallpaper");
        CHECK(studioObj->property("transitionDurationMs").toInt() == 1500,
              "SettingsWindow must default transitionDurationMs to 1500");
        CHECK(studioObj->property("activeTab").toString() == QLatin1String("general"),
              "SettingsWindow must start on general tab");
        auto *transPanel = studioObj->findChild<QQuickItem *>(QStringLiteral("transitionsTabPanel"));
        CHECK(transPanel != nullptr && !transPanel->isVisible(),
              "transitionsTabPanel must be hidden while on general tab");
        studioObj->setProperty("activeTab", QStringLiteral("transitions"));
        CHECK(transPanel->isVisible(),
              "transitionsTabPanel must become visible when activeTab switches to transitions");
        auto *galleryGrid = studioObj->findChild<QQuickItem *>(QStringLiteral("transitionGalleryGrid"));
        CHECK(galleryGrid != nullptr && waitUntil(500, [&]() { return galleryGrid->width() >= 600; }),
              "transitionGalleryGrid must fill the dock width (>= 600px) rather than collapsing");
        CHECK(studioObj->findChild<QObject *>(QStringLiteral("studioWorkspace")) == nullptr
                  && studioObj->findChild<QObject *>(QStringLiteral("transitionsPage")) == nullptr,
              "Legacy standalone studioWorkspace / transitionsPage must not exist");
        CHECK(!studioObj->property("advBehaviorOpen").toBool()
                  && !studioObj->property("advTimingOpen").toBool()
                  && !studioObj->property("advVisualOpen").toBool()
                  && !studioObj->property("advQualityOpen").toBool()
                  && !studioObj->property("advPresetsOpen").toBool(),
              "Advanced transition sections must be collapsed by default");
        studioObj->setProperty("transitionDurationMs", 2100);
        studioObj->setProperty("charSize", 13);
        QMetaObject::invokeMethod(studioObj, "resetAllTransitionSettings");
        CHECK(studioObj->property("transitionDurationMs").toInt() == 1500,
              "resetAllTransitionSettings must restore default TransitionDurationMs");
        CHECK(studioObj->property("charSize").toInt() == 13,
              "resetAllTransitionSettings must not alter unrelated CharSize setting");

        // Custom preset save, rename (valid + invalid/built-in/duplicate rejection + cancel), and delete
        QObject *prevEng = studioObj->findChild<QObject *>();
        Q_UNUSED(prevEng);
        QVariant retVal;
        studioObj->setProperty("transitionDurationMs", 1234);
        QObject *engineSingleton = nullptr;
        for (QObject *child : studioObj->findChildren<QObject *>()) {
            if (child->metaObject()->className() == QByteArrayLiteral("TransitionEngine")) {
                engineSingleton = child;
                break;
            }
        }
        CHECK(engineSingleton != nullptr, "SettingsWindow must instantiate TransitionEngine");
        bool savedCustom = false;
        QMetaObject::invokeMethod(studioObj, "currentTransitionSettingsMap", Q_RETURN_ARG(QVariant, retVal));
        QMetaObject::invokeMethod(engineSingleton, "saveCustomPreset", Q_RETURN_ARG(bool, savedCustom),
                                  Q_ARG(QString, QStringLiteral("CustomA")), Q_ARG(QVariantMap, retVal.toMap()));
        CHECK(savedCustom, "Saving CustomA preset must succeed");
        studioObj->setProperty("transitionCustomPresetsJson", engineSingleton->property("customPresetsJson"));
        studioObj->setProperty("transitionActivePreset", QStringLiteral("CustomA"));

        bool renameOk = false;
        QMetaObject::invokeMethod(studioObj, "beginRenameCustomPreset", Q_RETURN_ARG(QVariant, retVal),
                                  Q_ARG(QVariant, QStringLiteral("Cinematic")));
        CHECK(!retVal.toBool(), "beginRenameCustomPreset must reject built-in preset");
        QMetaObject::invokeMethod(studioObj, "beginRenameCustomPreset", Q_RETURN_ARG(QVariant, retVal),
                                  Q_ARG(QVariant, QStringLiteral("CustomA")));
        CHECK(retVal.toBool(), "beginRenameCustomPreset must accept custom preset CustomA");
        QMetaObject::invokeMethod(studioObj, "cancelRenameCustomPreset");
        CHECK(studioObj->property("renamePresetTarget").toString().isEmpty(),
              "cancelRenameCustomPreset must clear renamePresetTarget");

        QMetaObject::invokeMethod(studioObj, "beginRenameCustomPreset", Q_RETURN_ARG(QVariant, retVal),
                                  Q_ARG(QVariant, QStringLiteral("CustomA")));
        QMetaObject::invokeMethod(studioObj, "confirmRenameCustomPreset", Q_RETURN_ARG(QVariant, retVal),
                                  Q_ARG(QVariant, QStringLiteral("   ")));
        CHECK(!retVal.toBool(), "confirmRenameCustomPreset must reject empty name");
        QMetaObject::invokeMethod(studioObj, "confirmRenameCustomPreset", Q_RETURN_ARG(QVariant, retVal),
                                  Q_ARG(QVariant, QStringLiteral("Cinematic")));
        CHECK(!retVal.toBool(), "confirmRenameCustomPreset must reject built-in name");
        QMetaObject::invokeMethod(studioObj, "confirmRenameCustomPreset", Q_RETURN_ARG(QVariant, retVal),
                                  Q_ARG(QVariant, QStringLiteral("CustomB")));
        CHECK(retVal.toBool(), "confirmRenameCustomPreset must succeed for valid CustomB");
        CHECK(studioObj->property("transitionActivePreset").toString() == QLatin1String("CustomB"),
              "Renaming active custom preset must update transitionActivePreset");
        QMetaObject::invokeMethod(engineSingleton, "deleteCustomPreset", Q_RETURN_ARG(bool, renameOk),
                                  Q_ARG(QString, QStringLiteral("CustomB")));
        CHECK(renameOk, "Deleting renamed CustomB preset must succeed");
        studioObj->setProperty("transitionCustomPresetsJson", engineSingleton->property("customPresetsJson"));
        studioObj->setProperty("transitionDurationMs", 1500);
        studioObj->setProperty("transitionSelectedId", 7);
        studioObj->setProperty("activeTab", QStringLiteral("general"));
        CHECK(!transPanel->isVisible(),
              "transitionsTabPanel must hide when switching back to general tab");
        CHECK(studioObj->property("transitionSelectedId").toInt() == 7,
              "Switching tabs must preserve transitionSelectedId");

        // Previewing a transition in Settings Studio must NOT alter committed desktop config or ApplySeq
        QMetaObject::invokeMethod(studioObj, "previewSelectedTransition", Q_ARG(QVariant, 15));
        CHECK(writer.load().value(QStringLiteral("VideoPath")).toString() == videoA,
              "Transition preview must NOT change desktop VideoPath");
        CHECK(writer.load().value(QStringLiteral("ApplySeq")).toInt() == 0
                  || writer.load().value(QStringLiteral("ApplySeq")).toInt() == cfg.value(QStringLiteral("ApplySeq")).toInt(),
              "Transition preview must NOT increment ApplySeq");

        // Select videoB -> pending only, config.json must stay videoA
        QMetaObject::invokeMethod(studioObj, "handleBrowseAccepted", Q_ARG(QVariant, QUrl::fromLocalFile(videoB).toString()));
        CHECK(studioObj->property("videoPath").toString() == videoB, "Pending videoPath must update to videoB");
        CHECK(studioObj->property("hasPendingWallpaper").toBool(), "hasPendingWallpaper must become true");
        CHECK(studioObj->property("appliedVideoPath").toString() == videoA, "appliedVideoPath must remain videoA before Apply");
        CHECK(writer.load().value(QStringLiteral("VideoPath")).toString() == videoA,
              "Selecting wallpaper in browser must NOT overwrite config.json VideoPath");

        // Select videoC -> pending updates to videoC, config.json still videoA
        QMetaObject::invokeMethod(studioObj, "handleBrowseAccepted", Q_ARG(QVariant, QUrl::fromLocalFile(videoC).toString()));
        CHECK(studioObj->property("videoPath").toString() == videoC, "Pending videoPath must update to videoC");
        CHECK(writer.load().value(QStringLiteral("VideoPath")).toString() == videoA,
              "Multiple selections must NOT modify desktop config.json");

        // Cancel -> discards pending videoC, restores videoA
        QMetaObject::invokeMethod(studioObj, "cancelPendingWallpaper");
        CHECK(studioObj->property("videoPath").toString() == videoA, "Cancel must restore videoPath to appliedVideoPath");
        CHECK(!studioObj->property("hasPendingWallpaper").toBool(), "Cancel must clear hasPendingWallpaper");
        CHECK(writer.load().value(QStringLiteral("VideoPath")).toString() == videoA,
              "Cancel must preserve config.json VideoPath");

        // Failed Apply (no desktop host or Plasma running) -> SettingsWindow MUST stay open with error
        QObject *bridgeSingleton = engine.singletonInstance<QObject *>(
            QStringLiteral("org.ascii.wallpaper"),
            QStringLiteral("AsciiBridge")
        );
        CHECK(bridgeSingleton != nullptr, "AsciiBridge singleton must be accessible from QML engine");
        QMetaObject::invokeMethod(
            bridgeSingleton,
            "setPlasmaServiceNameForTesting",
            Q_ARG(QString, QStringLiteral("org.kde.plasmashell.UnavailableForTest"))
        );
        QMetaObject::invokeMethod(studioObj, "handleBrowseAccepted", Q_ARG(QVariant, QUrl::fromLocalFile(videoB).toString()));
        QMetaObject::invokeMethod(studioObj, "applyWallpaper");
        CHECK(studioObj->property("visible").toBool(),
              "Failed Apply must keep SettingsWindow open");
        CHECK(!studioObj->property("validationError").toString().isEmpty(),
              "Failed Apply must surface a validationError message");
        CHECK(studioObj->property("appliedVideoPath").toString() == videoA,
              "Failed Apply must preserve appliedVideoPath=videoA");
        CHECK(studioObj->property("hasPendingWallpaper").toBool(),
              "Failed Apply must preserve pending wallpaper state for retry");
        QMetaObject::invokeMethod(
            bridgeSingleton,
            "setPlasmaServiceNameForTesting",
            Q_ARG(QString, QString())
        );

        // Launch separate desktop host process on session D-Bus to verify real end-to-end Apply -> Close -> Desktop Switch
        const QString hostBin = QCoreApplication::applicationDirPath() + QStringLiteral("/ascii-wallpaper-host");
        CHECK(QFileInfo::exists(hostBin), "ascii-wallpaper-host binary must exist for D-Bus Apply test");
        QProcess hostProc;
        hostProc.setProcessChannelMode(QProcess::ForwardedErrorChannel);
        hostProc.start(hostBin, {
            QStringLiteral("--backend"), QStringLiteral("window"),
            QStringLiteral("--video"), videoA,
            QStringLiteral("--quit-after"), QStringLiteral("8000")
        });
        CHECK(hostProc.waitForStarted(3000), "ascii-wallpaper-host process must start");

        const bool dbusReady = waitUntil(4000, []() {
            QDBusConnection bus = QDBusConnection::sessionBus();
            return bus.isConnected()
                && bus.interface()
                && bus.interface()->isServiceRegistered(QStringLiteral("org.ascii.wallpaper.Control"));
        });
        CHECK(dbusReady, "ascii-wallpaper-host must register org.ascii.wallpaper.Control on session D-Bus");

        // Successful Apply -> dispatches to desktop host via D-Bus, updates committed state, and closes SettingsWindow
        QMetaObject::invokeMethod(studioObj, "applyWallpaper");
        CHECK(!studioObj->property("visible").toBool(),
              "Successful Apply must close SettingsWindow");
        CHECK(studioObj->property("appliedVideoPath").toString() == videoB, "Apply must commit appliedVideoPath to videoB");
        CHECK(!studioObj->property("hasPendingWallpaper").toBool(), "Apply must clear hasPendingWallpaper");
        const QVariantMap afterApply = writer.load();
        CHECK(afterApply.value(QStringLiteral("VideoPath")).toString() == videoB, "Apply must persist VideoPath=videoB");
        CHECK(afterApply.value(QStringLiteral("ApplyReason")).toString() == QLatin1String("manual"),
              "Apply must tag ApplyReason=manual");
        CHECK(afterApply.value(QStringLiteral("ApplySeq")).toInt() > 0,
              "Apply must set positive ApplySeq");

        // Verify the running desktop host process actually switched to videoB over D-Bus
        const bool hostSwitched = waitUntil(5000, [&]() {
            QDBusInterface iface(
                QStringLiteral("org.ascii.wallpaper.Control"),
                QStringLiteral("/Control"),
                QStringLiteral("org.freedesktop.DBus.Properties"),
                QDBusConnection::sessionBus()
            );
            QDBusReply<QVariant> rep = iface.call(QStringLiteral("Get"), QStringLiteral("org.ascii.wallpaper.Control"), QStringLiteral("videoPath"));
            return rep.isValid() && rep.value().toString() == videoB;
        });
        CHECK(hostSwitched, "Desktop host must receive manual Apply and switch to videoB over D-Bus");

        hostProc.terminate();
        if (!hostProc.waitForFinished(2000)) {
            hostProc.kill();
            hostProc.waitForFinished(1000);
        }

        delete studioObj;
    }

    // 8. Verify QML destruction while Qt.callLater from beginVideoSwitch is pending does not crash or throw TypeError
    {
        QObject *tempSurface = surfaceComp.create();
        CHECK(tempSurface != nullptr, "Temporary AsciiSurface must instantiate for destruction test");
        tempSurface->setProperty("width", 320);
        tempSurface->setProperty("height", 180);
        QMetaObject::invokeMethod(
            tempSurface,
            "beginVideoSwitch",
            Q_ARG(QVariant, QVariant::fromValue(QUrl::fromLocalFile(videoA)))
        );
        delete tempSurface;
        for (int i = 0; i < 10; ++i) {
            QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
        }
    }

    std::printf(
        "[ascii-live-switch-test] PASS: live QML MediaPlayer switching, ShaderEffectSource/pipelineHost visibility & stacking, invalid-video preservation, and FileDialog URL encoding verified (rhiPixelReadback=%s)\n",
        pixelReadbackVerified ? "verified" : "skipped-software-backend");
    return 0;
}

#include "live_switch_test.moc"
