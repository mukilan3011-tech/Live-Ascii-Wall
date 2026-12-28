#include "AsciiBridge.h"
#include "ConfigStore.h"

#include <QCoreApplication>
#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDir>
#include <QFile>
#include <QTemporaryDir>
#include <QTimer>

#include <cmath>
#include <cstdio>
#include <limits>

#define CHECK(cond, msg) \
    do { \
        if (!(cond)) { \
            std::fprintf(stderr, "[ascii-dbus-test] FAIL: %s\n", (msg)); \
            return 1; \
        } \
    } while (false)

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);

    bool expectConflict = false;
    for (int i = 1; i < argc; ++i) {
        if (QString::fromLocal8Bit(argv[i]) == QLatin1String("--expect-conflict")) {
            expectConflict = true;
        }
    }

    QDBusConnection bus = QDBusConnection::sessionBus();
    CHECK(bus.isConnected(), "Session D-Bus must be connected for ascii-dbus-test");

    AsciiBridge bridge;

    // 1. Constructor must NOT register /Control or service ownership
    CHECK(!bridge.isHost(), "Initial isHost must be false");
    CHECK(!bridge.dbusRegistered(), "Initial dbusRegistered must be false");
    CHECK(bus.objectRegisteredAt(QStringLiteral("/Control")) == nullptr,
          "Constructor must not register /Control");

    // 2. Repeated registerHost(false) must not create duplicate poll timers or claim ownership
    CHECK(bridge.registerHost(false), "registerHost(false) #1 should succeed");
    CHECK(bridge.registerHost(false), "registerHost(false) #2 should succeed");
    CHECK(bridge.registerHost(false), "registerHost(false) #3 should succeed");
    CHECK(bridge.findChildren<QTimer *>().size() == 1,
          "Repeated registerHost(false) must reuse a single QTimer");
    CHECK(bus.objectRegisteredAt(QStringLiteral("/Control")) == nullptr,
          "Client mode must not register /Control");

    if (expectConflict) {
        // 3a. Competing host case: another process owns org.ascii.wallpaper.Control
        CHECK(!bridge.registerHost(true), "registerHost(true) must fail when service is already owned");
        CHECK(!bridge.isHost(), "isHost must remain false on registration failure");
        CHECK(!bridge.dbusRegistered(), "dbusRegistered must remain false on registration failure");
        CHECK(!bridge.dbusError().isEmpty(), "dbusError must be populated on registration failure");
        CHECK(bus.objectRegisteredAt(QStringLiteral("/Control")) == nullptr,
              "Failed host registration must not register /Control");
        std::printf("[ascii-dbus-test] Conflict assertions passed: %s\n", qPrintable(bridge.dbusError()));
        return 0;
    }

    // 3b. Solo host case: acquire, multi-monitor refcount, clean release
    CHECK(bridge.registerHost(true), "registerHost(true) #1 should acquire service");
    CHECK(bridge.isHost(), "isHost must be true after registerHost(true)");
    CHECK(bridge.dbusRegistered(), "dbusRegistered must be true");
    CHECK(bridge.dbusError().isEmpty(), "dbusError must be empty on success");
    CHECK(bus.objectRegisteredAt(QStringLiteral("/Control")) == &bridge,
          "/Control must be registered on active host");

    // Second in-process host (multi-monitor)
    CHECK(bridge.registerHost(true), "Idempotent registerHost(true) #2 should succeed");
    bridge.unregisterHost();
    CHECK(bridge.isHost() && bridge.dbusRegistered(),
          "Unregistering one of two monitors must keep D-Bus ownership");

    bridge.unregisterHost();
    CHECK(!bridge.isHost() && !bridge.dbusRegistered(),
          "Unregistering final monitor must release D-Bus ownership");
    CHECK(bus.objectRegisteredAt(QStringLiteral("/Control")) == nullptr,
          "Unregistering final monitor must unregister /Control");
    if (QDBusConnectionInterface *iface = bus.interface()) {
        CHECK(!iface->isServiceRegistered(QStringLiteral("org.ascii.wallpaper.Control")).value(),
              "org.ascii.wallpaper.Control must be released after unregisterHost()");
    }

    // 4. ConfigStore sanitization & corrupt JSON recovery
    {
        QTemporaryDir tmpDir;
        CHECK(tmpDir.isValid(), "QTemporaryDir should be valid");
        const QByteArray prevXdg = qgetenv("XDG_CONFIG_HOME");
        const bool hadXdg = qEnvironmentVariableIsSet("XDG_CONFIG_HOME");
        qputenv("XDG_CONFIG_HOME", tmpDir.path().toUtf8());

        QDir(tmpDir.path()).mkpath(QStringLiteral("ascii-wallpaper"));
        const QString cfgPath = tmpDir.filePath(QStringLiteral("ascii-wallpaper/config.json"));
        {
            QFile corrupt(cfgPath);
            CHECK(corrupt.open(QIODevice::WriteOnly), "Open corrupt config");
            corrupt.write("{invalid json!!!");
        }
        ConfigStore store;
        const QVariantMap recovered = store.load();
        CHECK(recovered.value(QStringLiteral("CharSize")).toInt() == 9,
              "Corrupt JSON must fall back to default CharSize");

        QVariantMap dirty;
        dirty[QStringLiteral("CharSize")] = 999;
        dirty[QStringLiteral("Density")] = std::numeric_limits<double>::quiet_NaN();
        dirty[QStringLiteral("Gamma")] = std::numeric_limits<double>::infinity();
        dirty[QStringLiteral("Contrast")] = -5.0;
        CHECK(store.save(dirty), "ConfigStore::save should succeed");
        const QVariantMap clean = store.load();
        CHECK(clean.value(QStringLiteral("CharSize")).toInt() == 28,
              "CharSize must clamp to 28");
        CHECK(std::isfinite(clean.value(QStringLiteral("Density")).toDouble())
                  && clean.value(QStringLiteral("Density")).toDouble() == 1.0,
              "NaN Density must be rejected and keep default");
        CHECK(std::isfinite(clean.value(QStringLiteral("Gamma")).toDouble())
                  && clean.value(QStringLiteral("Gamma")).toDouble() == 1.0,
              "Inf Gamma must be rejected and keep default");
        CHECK(clean.value(QStringLiteral("Contrast")).toDouble() == 0.4,
              "Contrast must clamp to lower bound 0.4");

        // Verify custom VideoPath persistence & cross-instance configFileChanged live notification
        const QString customVideo = QStringLiteral("/mnt/storage/Downloads/My Video #1.mp4");
        QVariantMap videoUpdate;
        videoUpdate[QStringLiteral("VideoPath")] = customVideo;
        CHECK(store.save(videoUpdate), "ConfigStore::save VideoPath should succeed");

        ConfigStore watcherStore;
        int changedCount = 0;
        QObject::connect(&watcherStore, &ConfigStore::configFileChanged, [&changedCount]() {
            ++changedCount;
        });
        ConfigStore writerStore;
        QVariantMap secondUpdate;
        secondUpdate[QStringLiteral("VideoPath")] = QStringLiteral("/home/user/Videos/second clip.mp4");
        CHECK(writerStore.save(secondUpdate), "Second ConfigStore::save should succeed");
        for (int i = 0; i < 10 && changedCount == 0; ++i) {
            QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
        }
        CHECK(changedCount >= 1, "Watcher ConfigStore must emit configFileChanged on cross-instance save");
        CHECK(watcherStore.load().value(QStringLiteral("VideoPath")).toString()
                  == QStringLiteral("/home/user/Videos/second clip.mp4"),
              "Reloaded VideoPath must match saved custom absolute path");

        if (hadXdg) {
            qputenv("XDG_CONFIG_HOME", prevXdg);
        } else {
            qunsetenv("XDG_CONFIG_HOME");
        }
    }

    std::printf("[ascii-dbus-test] All standalone AsciiBridge unit assertions passed.\n");
    return 0;
}
