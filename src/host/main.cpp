#include "AsciiAtlas.h"
#include "ConfigStore.h"

#include <QCommandLineOption>
#include <QCommandLineParser>
#include <QCoreApplication>
#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDBusReply>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QGuiApplication>
#include <QHash>
#include <QLibraryInfo>
#include <QQmlApplicationEngine>
#include <QQmlComponent>
#include <QQmlContext>
#include <QQmlError>
#include <QQuickWindow>
#include <QScreen>
#include <QSocketNotifier>
#include <QStandardPaths>
#include <QStringList>
#include <QTimer>
#include <QUrl>

#ifdef ASCII_HAVE_LAYERSHELLQT
#include <LayerShellQt/Window>
#endif

#include <csignal>
#include <cstdio>
#include <cstring>
#include <sys/socket.h>
#include <unistd.h>

namespace {

constexpr auto kControlService = "org.ascii.luffy.Control";
constexpr auto kPlasmaService = "org.kde.plasmashell";

int g_sigFd[2] = {-1, -1};

void unixSignalHandler(int)
{
    char byte = 1;
    if (g_sigFd[0] != -1) {
        [[maybe_unused]] const ssize_t ignored = ::write(g_sigFd[0], &byte, sizeof(byte));
    }
}

bool installUnixSignalHandlers(QGuiApplication &app)
{
    if (::socketpair(AF_UNIX, SOCK_STREAM, 0, g_sigFd) != 0) {
        return false;
    }
    struct sigaction sa {};
    sa.sa_handler = unixSignalHandler;
    sigemptyset(&sa.sa_mask);
    sa.sa_flags = SA_RESTART;
    ::sigaction(SIGINT, &sa, nullptr);
    ::sigaction(SIGTERM, &sa, nullptr);

    auto *notifier = new QSocketNotifier(g_sigFd[1], QSocketNotifier::Read, &app);
    QObject::connect(notifier, &QSocketNotifier::activated, &app, [&app, notifier]() {
        notifier->setEnabled(false);
        char tmp = 0;
        [[maybe_unused]] const ssize_t ignored = ::read(g_sigFd[1], &tmp, sizeof(tmp));
        app.quit();
    });
    return true;
}

bool hasQmlModule(const QStringList &searchPaths, const QString &relativeQmldir, QString *foundPath = nullptr)
{
    for (const QString &base : searchPaths) {
        const QString candidate = QDir(base).filePath(relativeQmldir);
        if (QFileInfo::exists(candidate)) {
            if (foundPath) {
                *foundPath = candidate;
            }
            return true;
        }
    }
    return false;
}

QString resolveInitialVideoPath(const QString &cliVideo, const ConfigStore &configStore)
{
    if (!cliVideo.trimmed().isEmpty()) {
        return cliVideo.trimmed();
    }
    const QVariantMap cfg = configStore.load();
    const QString cfgPath = cfg.value(QStringLiteral("VideoPath")).toString().trimmed();
    if (!cfgPath.isEmpty()) {
        return cfgPath;
    }
    const QString dataPath = QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation)
        + QStringLiteral("/ascii-wallpaper/luffy-h264.mp4");
    if (QFileInfo::exists(dataPath)) {
        return dataPath;
    }
    const QString localBuildFallback = QCoreApplication::applicationDirPath()
        + QStringLiteral("/../assets/luffy-h264.mp4");
    if (QFileInfo::exists(localBuildFallback)) {
        return QFileInfo(localBuildFallback).canonicalFilePath();
    }
    return {};
}

QString processCommForPid(uint pid)
{
    if (pid == 0)
        return {};
    QFile f(QStringLiteral("/proc/%1/comm").arg(pid));
    if (!f.open(QIODevice::ReadOnly | QIODevice::Text))
        return {};
    return QString::fromUtf8(f.readAll()).trimmed();
}

enum class DbusRole {
    Host,
    Client,
    Conflict,
};

struct DbusOwnershipCheck {
    DbusRole role = DbusRole::Host;
    uint ownerPid = 0;
    QString message;
};

DbusOwnershipCheck determineDbusRole(bool explicitClient)
{
    if (explicitClient) {
        return {DbusRole::Client, 0, QStringLiteral("Explicit --client mode requested; running as D-Bus client.")};
    }

    QDBusConnection bus = QDBusConnection::sessionBus();
    if (!bus.isConnected()) {
        return {
            DbusRole::Conflict,
            0,
            QStringLiteral("Session D-Bus is not connected; cannot establish D-Bus host ownership for '%1'.")
                .arg(QString::fromLatin1(kControlService))
        };
    }

    QDBusConnectionInterface *iface = bus.interface();
    if (!iface) {
        return {DbusRole::Conflict, 0, QStringLiteral("Session D-Bus interface unavailable.")};
    }

    QDBusReply<bool> regReply = iface->isServiceRegistered(QString::fromLatin1(kControlService));
    if (!regReply.isValid() || !regReply.value()) {
        return {DbusRole::Host, 0, QString()};
    }

    uint ownerPid = 0;
    QDBusReply<uint> ownerPidReply = iface->servicePid(QString::fromLatin1(kControlService));
    if (ownerPidReply.isValid()) {
        ownerPid = ownerPidReply.value();
    }

    uint plasmaPid = 0;
    QDBusReply<bool> plasmaReg = iface->isServiceRegistered(QString::fromLatin1(kPlasmaService));
    if (plasmaReg.isValid() && plasmaReg.value()) {
        QDBusReply<uint> plasmaPidReply = iface->servicePid(QString::fromLatin1(kPlasmaService));
        if (plasmaPidReply.isValid()) {
            plasmaPid = plasmaPidReply.value();
        }
    }

    const QString ownerComm = processCommForPid(ownerPid);
    const bool ownedByPlasma = (ownerPid > 0 && ownerPid == plasmaPid)
        || (ownerComm == QLatin1String("plasmashell"));

    if (ownedByPlasma) {
        return {
            DbusRole::Client,
            ownerPid,
            QStringLiteral("KDE Plasma ('plasmashell', PID %1) owns '%2'; running standalone window as D-Bus client without competing for ownership.")
                .arg(ownerPid)
                .arg(QString::fromLatin1(kControlService))
        };
    }

    return {
        DbusRole::Conflict,
        ownerPid,
        QStringLiteral("D-Bus service '%1' is already owned by another host process%2. Pass --client to attach as a client window.")
            .arg(QString::fromLatin1(kControlService))
            .arg(ownerPid > 0 ? QStringLiteral(" (PID %1, %2)").arg(ownerPid).arg(ownerComm.isEmpty() ? QStringLiteral("unknown") : ownerComm) : QString())
    };
}

bool wantsLayerShellBackendArg(int argc, char **argv)
{
    for (int i = 1; i < argc; ++i) {
        const char *arg = argv[i];
        if (!arg)
            continue;
        if (std::strcmp(arg, "--backend=layer-shell") == 0) {
            return true;
        }
        if (std::strcmp(arg, "--backend") == 0 && (i + 1) < argc && argv[i + 1]) {
            if (std::strcmp(argv[i + 1], "layer-shell") == 0) {
                return true;
            }
        }
    }
    return false;
}

#ifdef ASCII_HAVE_LAYERSHELLQT
class LayerShellController : public QObject
{
public:
    LayerShellController(QQmlApplicationEngine &engine, QVariantMap baseHostOptions, QObject *parent = nullptr)
        : QObject(parent)
        , m_component(&engine, QUrl(QStringLiteral("qrc:/ascii/host/LayerShellSurface.qml")))
        , m_baseHostOptions(std::move(baseHostOptions))
    {
    }

    ~LayerShellController() override
    {
        const auto windows = m_surfaces.values();
        m_surfaces.clear();
        for (QQuickWindow *win : windows) {
            if (win) {
                win->close();
                win->deleteLater();
            }
        }
    }

    bool initialize(QGuiApplication &app)
    {
        if (m_component.isError()) {
            std::fprintf(stderr,
                         "[ascii-wallpaper-host] ERROR: Failed to compile LayerShellSurface.qml: %s\n",
                         qPrintable(m_component.errorString()));
            return false;
        }

        const QList<QScreen *> screens = QGuiApplication::screens();
        if (screens.isEmpty()) {
            std::fprintf(stderr, "[ascii-wallpaper-host] ERROR: No screens reported by Wayland compositor.\n");
            return false;
        }

        for (QScreen *screen : screens) {
            if (!attachScreen(screen)) {
                return false;
            }
        }

        connect(&app, &QGuiApplication::screenAdded, this, [this](QScreen *screen) {
            attachScreen(screen);
        });
        connect(&app, &QGuiApplication::screenRemoved, this, [this](QScreen *screen) {
            detachScreen(screen);
        });
        return true;
    }

private:
    bool attachScreen(QScreen *screen)
    {
        if (!screen || m_surfaces.contains(screen)) {
            return true;
        }

        QVariantMap opts = m_baseHostOptions;
        const bool isPrimary = (m_primaryScreen == nullptr);
        opts.insert(QStringLiteral("primarySurface"), isPrimary);

        QObject *obj = m_component.createWithInitialProperties({{QStringLiteral("hostOptions"), opts}});
        if (!obj) {
            std::fprintf(stderr,
                         "[ascii-wallpaper-host] ERROR: Failed to create LayerShellSurface for monitor '%s': %s\n",
                         qPrintable(screen->name()),
                         qPrintable(m_component.errorString()));
            return false;
        }

        auto *win = qobject_cast<QQuickWindow *>(obj);
        if (!win) {
            obj->deleteLater();
            std::fprintf(stderr, "[ascii-wallpaper-host] ERROR: LayerShellSurface root item is not a QQuickWindow.\n");
            return false;
        }

        LayerShellQt::Window *layerWin = LayerShellQt::Window::get(win);
        if (!layerWin) {
            win->deleteLater();
            std::fprintf(stderr,
                         "[ascii-wallpaper-host] ERROR: LayerShellQt::Window integration unavailable on monitor '%s'.\n",
                         qPrintable(screen->name()));
            return false;
        }

        layerWin->setLayer(LayerShellQt::Window::LayerBackground);
        layerWin->setAnchors(LayerShellQt::Window::Anchors(
            LayerShellQt::Window::AnchorTop
            | LayerShellQt::Window::AnchorBottom
            | LayerShellQt::Window::AnchorLeft
            | LayerShellQt::Window::AnchorRight));
        layerWin->setExclusiveZone(-1);
        layerWin->setKeyboardInteractivity(LayerShellQt::Window::KeyboardInteractivityNone);
        layerWin->setActivateOnShow(false);
        layerWin->setScope(QStringLiteral("ascii-wallpaper"));
        layerWin->setCloseOnDismissed(true);
        layerWin->setScreen(screen);

        win->setScreen(screen);
        win->setFlags(win->flags() | Qt::FramelessWindowHint | Qt::WindowTransparentForInput);
        win->resize(screen->size());

        m_surfaces.insert(screen, win);
        if (!m_primaryScreen) {
            m_primaryScreen = screen;
        }

        connect(win, &QObject::destroyed, this, [this, screen]() {
            if (m_surfaces.value(screen) == sender()) {
                m_surfaces.remove(screen);
                if (m_primaryScreen == screen) {
                    m_primaryScreen = m_surfaces.isEmpty() ? nullptr : m_surfaces.constBegin().key();
                }
            }
        });

        win->show();
        return true;
    }

    void detachScreen(QScreen *screen)
    {
        if (!screen) {
            return;
        }
        QQuickWindow *win = m_surfaces.take(screen);
        if (m_primaryScreen == screen) {
            m_primaryScreen = m_surfaces.isEmpty() ? nullptr : m_surfaces.constBegin().key();
        }
        if (win) {
            win->close();
            win->deleteLater();
        }
    }

    QQmlComponent m_component;
    QVariantMap m_baseHostOptions;
    QHash<QScreen *, QQuickWindow *> m_surfaces;
    QScreen *m_primaryScreen = nullptr;
};
#endif

} // namespace

int main(int argc, char **argv)
{
    if (wantsLayerShellBackendArg(argc, argv)
        && !qEnvironmentVariableIsEmpty("WAYLAND_DISPLAY")
        && (qEnvironmentVariableIsEmpty("QT_QPA_PLATFORM") || qEnvironmentVariable("QT_QPA_PLATFORM") == QLatin1String("xcb"))) {
        qputenv("QT_QPA_PLATFORM", "wayland");
    }

    QGuiApplication app(argc, argv);
    QCoreApplication::setApplicationName(QStringLiteral("ascii-wallpaper-host"));
    QCoreApplication::setApplicationVersion(QStringLiteral("2.0.0"));

    installUnixSignalHandlers(app);

    QCommandLineParser parser;
    parser.setApplicationDescription(QStringLiteral("Standalone GPU-accelerated ASCII video wallpaper host (window and layer-shell backends)"));
    parser.addHelpOption();
    parser.addVersionOption();

    QCommandLineOption backendOpt(
        QStringLiteral("backend"),
        QStringLiteral("Desktop surface backend (supported: window, layer-shell)"),
        QStringLiteral("name"),
        QStringLiteral("window")
    );
    QCommandLineOption videoOpt(
        QStringLiteral("video"),
        QStringLiteral("Override video file path (does not modify config.json)"),
        QStringLiteral("path")
    );
    QCommandLineOption widthOpt(
        QStringLiteral("width"),
        QStringLiteral("Window width in pixels"),
        QStringLiteral("px"),
        QStringLiteral("1280")
    );
    QCommandLineOption heightOpt(
        QStringLiteral("height"),
        QStringLiteral("Window height in pixels"),
        QStringLiteral("px"),
        QStringLiteral("720")
    );
    QCommandLineOption charSizeOpt(
        QStringLiteral("char-size"),
        QStringLiteral("Override ASCII character cell width in pixels"),
        QStringLiteral("px"),
        QStringLiteral("0")
    );
    QCommandLineOption fullscreenOpt(QStringLiteral("fullscreen"), QStringLiteral("Launch window in fullscreen mode"));
    QCommandLineOption framelessOpt(QStringLiteral("frameless"), QStringLiteral("Launch borderless window"));
    QCommandLineOption clientOpt(QStringLiteral("client"), QStringLiteral("Run explicitly as a D-Bus client without claiming service ownership"));
    QCommandLineOption quitAfterOpt(
        QStringLiteral("quit-after"),
        QStringLiteral("Automatically exit cleanly after N milliseconds (useful for smoke tests)"),
        QStringLiteral("ms"),
        QStringLiteral("0")
    );

    parser.addOption(backendOpt);
    parser.addOption(videoOpt);
    parser.addOption(widthOpt);
    parser.addOption(heightOpt);
    parser.addOption(charSizeOpt);
    parser.addOption(fullscreenOpt);
    parser.addOption(framelessOpt);
    parser.addOption(clientOpt);
    parser.addOption(quitAfterOpt);
    parser.process(app);

    const QString backend = parser.value(backendOpt).trimmed().toLower();
    if (backend != QLatin1String("window") && backend != QLatin1String("layer-shell")) {
        std::fprintf(stderr,
                     "[ascii-wallpaper-host] ERROR: Backend '%s' is not implemented. Supported backends: window, layer-shell\n",
                     qPrintable(backend));
        return 2;
    }

    if (backend == QLatin1String("layer-shell")) {
#ifndef ASCII_HAVE_LAYERSHELLQT
        std::fprintf(stderr,
                     "[ascii-wallpaper-host] ERROR: layer-shell backend requires LayerShellQt, which was not found at build time.\n");
        return 2;
#else
        if (!app.platformName().startsWith(QLatin1String("wayland"))) {
            std::fprintf(stderr,
                         "[ascii-wallpaper-host] ERROR: layer-shell backend requires a Wayland session (active Qt platform: '%s').\n",
                         qPrintable(app.platformName()));
            return 2;
        }
#endif
    }

    const DbusOwnershipCheck dbusCheck = determineDbusRole(parser.isSet(clientOpt));
    if (dbusCheck.role == DbusRole::Conflict) {
        std::fprintf(stderr, "[ascii-wallpaper-host] ERROR: %s\n", qPrintable(dbusCheck.message));
        return 3;
    }
    if (dbusCheck.role == DbusRole::Client && !dbusCheck.message.isEmpty()) {
        std::fprintf(stderr, "[ascii-wallpaper-host] INFO: %s\n", qPrintable(dbusCheck.message));
    }

    // Configure QML import paths: build dir fallback + user-local QML path + Qt system QML path
    QQmlApplicationEngine engine;
    const QString appDirQml = QCoreApplication::applicationDirPath() + QStringLiteral("/qml");
    const QString userQml = QDir::homePath() + QStringLiteral("/.local/lib/qt6/qml");
    if (QFileInfo(appDirQml).isDir()) {
        engine.addImportPath(appDirQml);
    }
    if (QFileInfo(userQml).isDir()) {
        engine.addImportPath(userQml);
    }

    const QStringList importPaths = engine.importPathList();
    QString asciiModulePath;
    if (!hasQmlModule(importPaths, QStringLiteral("org/ascii/luffy/qmldir"), &asciiModulePath)) {
        std::fprintf(stderr,
                     "[ascii-wallpaper-host] ERROR: Required QML module 'org.ascii.luffy' was not found.\n"
                     "Searched import paths:\n  %s\n"
                     "Build and install the project with ./scripts/install.sh or cmake --install build.\n",
                     qPrintable(importPaths.join(QStringLiteral("\n  "))));
        return 1;
    }

    QString multimediaPath;
    if (!hasQmlModule(importPaths, QStringLiteral("QtMultimedia/qmldir"), &multimediaPath)) {
        const QString qtQmlPath = QLibraryInfo::path(QLibraryInfo::QmlImportsPath);
        std::fprintf(stderr,
                     "[ascii-wallpaper-host] ERROR: Required QML module 'QtMultimedia' was not found.\n"
                     "Qt QML import path: %s\n"
                     "Install qt6-multimedia and qt6-multimedia-ffmpeg (or your distribution's Qt6 Multimedia packages).\n",
                     qPrintable(qtQmlPath));
        return 1;
    }

    // Pre-flight video asset validation before instantiating QML surface
    ConfigStore configStore;
    const QString resolvedVideo = resolveInitialVideoPath(parser.value(videoOpt), configStore);
    if (resolvedVideo.isEmpty()) {
        std::fprintf(stderr,
                     "[ascii-wallpaper-host] ERROR: No video asset found.\n"
                     "Checked config (%s), ~/.local/share/ascii-wallpaper/luffy-h264.mp4, and ../assets/luffy-h264.mp4.\n"
                     "Pass --video <path-to-mp4> or set VideoPath in config.json.\n",
                     qPrintable(configStore.filePath()));
        return 1;
    }

    AsciiAtlas validator;
    const QVariantMap probe = validator.validateVideo(resolvedVideo);
    if (!probe.value(QStringLiteral("valid")).toBool()) {
        std::fprintf(stderr,
                     "[ascii-wallpaper-host] ERROR: Invalid or unsupported video asset '%s': %s\n",
                     qPrintable(resolvedVideo),
                     qPrintable(probe.value(QStringLiteral("error")).toString()));
        return 1;
    }

    const int width = parser.value(widthOpt).toInt();
    const int height = parser.value(heightOpt).toInt();
    const int charSize = parser.value(charSizeOpt).toInt();
    const int quitAfterMs = parser.value(quitAfterOpt).toInt();
    const bool clientMode = (dbusCheck.role == DbusRole::Client);

    QVariantMap hostOptions;
    hostOptions.insert(QStringLiteral("width"), width);
    hostOptions.insert(QStringLiteral("height"), height);
    hostOptions.insert(QStringLiteral("fullscreen"), parser.isSet(fullscreenOpt));
    hostOptions.insert(QStringLiteral("frameless"), parser.isSet(framelessOpt));
    hostOptions.insert(QStringLiteral("clientMode"), clientMode);
    hostOptions.insert(QStringLiteral("requireHostOwnership"), !clientMode);
    hostOptions.insert(QStringLiteral("overrideVideoPath"), parser.isSet(videoOpt) ? resolvedVideo : QString());
    hostOptions.insert(QStringLiteral("overrideCharSize"), charSize);
    hostOptions.insert(QStringLiteral("quitAfterMs"), quitAfterMs);
    hostOptions.insert(QStringLiteral("quitOnError"), true);
    QStringList qmlWarnings;
    QObject::connect(&engine, &QQmlApplicationEngine::warnings, &app, [&qmlWarnings](const QList<QQmlError> &warnings) {
        for (const QQmlError &err : warnings) {
            qmlWarnings.append(err.toString());
            std::fprintf(stderr, "[ascii-wallpaper-host] QML warning: %s\n", qPrintable(err.toString()));
        }
    });

    // Verify embedded GPU shader resource is available
    constexpr auto kEmbeddedShader = ":/qt/qml/org/ascii/luffy/shaders/ascii.frag.qsb";

#ifdef ASCII_HAVE_LAYERSHELLQT
    LayerShellController *layerController = nullptr;
    if (backend == QLatin1String("layer-shell")) {
        layerController = new LayerShellController(engine, hostOptions, &app);
        if (!layerController->initialize(app)) {
            return 1;
        }
        if (quitAfterMs > 0) {
            QTimer::singleShot(quitAfterMs, &app, &QCoreApplication::quit);
        }
    } else
#endif
    {
        engine.setInitialProperties({
            {QStringLiteral("hostOptions"), hostOptions}
        });
        const QUrl mainUrl(QStringLiteral("qrc:/ascii/host/HostWindow.qml"));
        engine.load(mainUrl);

        if (engine.rootObjects().isEmpty()) {
            std::fprintf(stderr,
                         "[ascii-wallpaper-host] ERROR: Failed to load %s.\n"
                         "Ensure QtQuick, QtMultimedia, and org.ascii.luffy modules are installed correctly.\n",
                         qPrintable(mainUrl.toString()));
            return 1;
        }
    }

    if (!QFileInfo::exists(QString::fromLatin1(kEmbeddedShader))) {
        std::fprintf(stderr,
                     "[ascii-wallpaper-host] ERROR: Embedded GPU shader resource '%s' is missing.\n"
                     "Rebuild the project with Qt6 ShaderTools (qsb) enabled.\n",
                     kEmbeddedShader);
        return 1;
    }

    return app.exec();
}
