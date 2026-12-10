#include "AsciiBridge.h"

#include <QDBusConnection>
#include <QDBusInterface>
#include <QDBusMessage>
#include <QDBusReply>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonArray>
#include <QTimer>

#include <algorithm>

namespace {
constexpr auto kServiceName = "org.ascii.luffy.Control";
constexpr auto kObjectPath = "/Control";
constexpr auto kInterfaceName = "org.ascii.luffy.Control";
} // namespace

AsciiBridge::AsciiBridge(QObject *parent)
    : QObject(parent)
{
    setupDbus();
}

void AsciiBridge::setupDbus()
{
    QDBusConnection bus = QDBusConnection::sessionBus();
    if (!bus.isConnected())
        return;

    // Only register object path; if service is owned by plasmashell, standalone window acts as DBus client.
    bus.registerObject(
        QString::fromLatin1(kObjectPath),
        this,
        QDBusConnection::ExportAllSlots | QDBusConnection::ExportAllProperties | QDBusConnection::ExportAllSignals
    );
}

void AsciiBridge::registerHost(bool isHost)
{
    m_isHost = isHost;
    QDBusConnection bus = QDBusConnection::sessionBus();
    if (!bus.isConnected())
        return;

    if (isHost && !m_dbusRegistered) {
        m_dbusRegistered = bus.registerService(QString::fromLatin1(kServiceName));
    } else if (!isHost) {
        // Standalone client periodically refreshes telemetry from host when not in-process
        auto *timer = new QTimer(this);
        timer->setInterval(250);
        connect(timer, &QTimer::timeout, this, &AsciiBridge::pollDbusState);
        timer->start();
        pollDbusState();
    }
}

void AsciiBridge::pollDbusState()
{
    if (m_isHost)
        return;
    QDBusConnection bus = QDBusConnection::sessionBus();
    if (!bus.isConnected())
        return;

    QDBusInterface iface(
        QString::fromLatin1(kServiceName),
        QString::fromLatin1(kObjectPath),
        QStringLiteral("org.freedesktop.DBus.Properties"),
        bus
    );
    if (!iface.isValid())
        return;

    QDBusReply<QVariantMap> reply = iface.call(QStringLiteral("GetAll"), QString::fromLatin1(kInterfaceName));
    if (!reply.isValid())
        return;

    const QVariantMap props = reply.value();
    const qint64 newPos = props.value(QStringLiteral("positionMs")).toLongLong();
    const qint64 newDur = props.value(QStringLiteral("durationMs")).toLongLong();

    bool changed = false;
    auto upd = [&](auto &field, const auto &val) {
        if (field != val) {
            field = val;
            changed = true;
        }
    };
    upd(m_playing, props.value(QStringLiteral("playing")).toBool());
    upd(m_paused, props.value(QStringLiteral("paused")).toBool());
    upd(m_stopped, props.value(QStringLiteral("stopped")).toBool());
    upd(m_durationMs, newDur);
    upd(m_volume, props.value(QStringLiteral("volume")).toDouble());
    upd(m_muted, props.value(QStringLiteral("muted")).toBool());
    upd(m_loopPlayback, props.value(QStringLiteral("loopPlayback")).toBool());
    upd(m_videoPath, props.value(QStringLiteral("videoPath")).toString());
    upd(m_videoWidth, props.value(QStringLiteral("videoWidth")).toInt());
    upd(m_videoHeight, props.value(QStringLiteral("videoHeight")).toInt());
    upd(m_errorText, props.value(QStringLiteral("errorText")).toString());

    if (m_positionMs != newPos) {
        m_positionMs = newPos;
        emit positionChanged();
    }
    if (changed) {
        emit stateChanged();
    }
}

void AsciiBridge::reportTelemetry(bool playing, bool paused, bool stopped,
                                  qint64 posMs, qint64 durMs,
                                  double volume, bool muted, bool loopPlayback,
                                  const QString &videoPath, int vw, int vh,
                                  const QString &errorText)
{
    bool changed = false;
    auto upd = [&](auto &field, const auto &val) {
        if (field != val) {
            field = val;
            changed = true;
        }
    };

    upd(m_playing, playing);
    upd(m_paused, paused);
    upd(m_stopped, stopped);
    upd(m_durationMs, durMs);
    upd(m_volume, volume);
    upd(m_muted, muted);
    upd(m_loopPlayback, loopPlayback);
    upd(m_videoPath, videoPath);
    upd(m_videoWidth, vw);
    upd(m_videoHeight, vh);
    upd(m_errorText, errorText);

    if (m_positionMs != posMs) {
        m_positionMs = posMs;
        emit positionChanged();
    }
    if (changed) {
        emit stateChanged();
    }
}

void AsciiBridge::reportPosition(qint64 posMs, qint64 durMs)
{
    if (m_durationMs != durMs) {
        m_durationMs = durMs;
        emit stateChanged();
    }
    if (m_positionMs != posMs) {
        m_positionMs = posMs;
        emit positionChanged();
    }
}

void AsciiBridge::sendDbusCommand(const QString &method, const QVariantList &args)
{
    QDBusConnection bus = QDBusConnection::sessionBus();
    if (!bus.isConnected())
        return;
    QDBusMessage msg = QDBusMessage::createMethodCall(
        QString::fromLatin1(kServiceName),
        QString::fromLatin1(kObjectPath),
        QString::fromLatin1(kInterfaceName),
        method
    );
    msg.setArguments(args);
    bus.asyncCall(msg);
}

void AsciiBridge::play()
{
    if (m_isHost || m_dbusRegistered) {
        emit playRequested();
    } else {
        sendDbusCommand(QStringLiteral("play"));
    }
}

void AsciiBridge::pause()
{
    if (m_isHost || m_dbusRegistered) {
        emit pauseRequested();
    } else {
        sendDbusCommand(QStringLiteral("pause"));
    }
}

void AsciiBridge::togglePlayPause()
{
    if (m_isHost || m_dbusRegistered) {
        emit togglePlayPauseRequested();
    } else {
        sendDbusCommand(QStringLiteral("togglePlayPause"));
    }
}

void AsciiBridge::stop()
{
    if (m_isHost || m_dbusRegistered) {
        emit stopRequested();
    } else {
        sendDbusCommand(QStringLiteral("stop"));
    }
}

void AsciiBridge::seek(qint64 posMs)
{
    const qint64 clamped = std::max<qint64>(0, posMs);
    if (m_isHost || m_dbusRegistered) {
        emit seekRequested(clamped);
    } else {
        sendDbusCommand(QStringLiteral("seek"), {QVariant::fromValue(clamped)});
    }
}

void AsciiBridge::setVolume(double volume)
{
    const double clamped = std::clamp(volume, 0.0, 1.0);
    if (m_isHost || m_dbusRegistered) {
        emit volumeRequested(clamped);
    } else {
        sendDbusCommand(QStringLiteral("setVolume"), {clamped});
    }
}

void AsciiBridge::setMuted(bool muted)
{
    if (m_isHost || m_dbusRegistered) {
        emit mutedRequested(muted);
    } else {
        sendDbusCommand(QStringLiteral("setMuted"), {muted});
    }
}

void AsciiBridge::setLoopPlayback(bool loop)
{
    if (m_isHost || m_dbusRegistered) {
        emit loopRequested(loop);
    } else {
        sendDbusCommand(QStringLiteral("setLoopPlayback"), {loop});
    }
}

bool AsciiBridge::applyPlasmaConfig(const QVariantMap &values)
{
    QDBusConnection bus = QDBusConnection::sessionBus();
    if (!bus.isConnected())
        return false;

    QDBusInterface plasma(
        QStringLiteral("org.kde.plasmashell"),
        QStringLiteral("/PlasmaShell"),
        QStringLiteral("org.kde.PlasmaShell"),
        bus
    );
    if (!plasma.isValid())
        return false;

    const QJsonObject obj = QJsonObject::fromVariantMap(values);
    const QString jsonStr = QString::fromUtf8(QJsonDocument(obj).toJson(QJsonDocument::Compact));

    const QString script = QStringLiteral(
        "var cfg = %1;\n"
        "for (var d of desktops()) {\n"
        "    if (d.wallpaperPlugin === 'org.ascii.luffy') {\n"
        "        d.currentConfigGroup = ['Wallpaper', 'org.ascii.luffy', 'General'];\n"
        "        for (var k in cfg) { d.writeConfig(k, cfg[k]); }\n"
        "    }\n"
        "}\n"
    ).arg(jsonStr);

    QDBusMessage reply = plasma.call(QStringLiteral("evaluateScript"), script);
    return reply.type() != QDBusMessage::ErrorMessage;
}

QVariantMap AsciiBridge::readPlasmaConfig()
{
    QVariantMap out;
    QDBusConnection bus = QDBusConnection::sessionBus();
    if (!bus.isConnected())
        return out;

    QDBusInterface plasma(
        QStringLiteral("org.kde.plasmashell"),
        QStringLiteral("/PlasmaShell"),
        QStringLiteral("org.kde.PlasmaShell"),
        bus
    );
    if (!plasma.isValid())
        return out;

    const QString script = QStringLiteral(
        "var res = {};\n"
        "for (var d of desktops()) {\n"
        "    if (d.wallpaperPlugin === 'org.ascii.luffy') {\n"
        "        d.currentConfigGroup = ['Wallpaper', 'org.ascii.luffy', 'General'];\n"
        "        var keys = d.configKeys || [];\n"
        "        for (var i = 0; i < keys.length; i++) { res[keys[i]] = d.readConfig(keys[i]); }\n"
        "        break;\n"
        "    }\n"
        "}\n"
        "print(JSON.stringify(res));\n"
    );

    QDBusReply<QString> reply = plasma.call(QStringLiteral("evaluateScript"), script);
    if (!reply.isValid())
        return out;

    const QJsonDocument doc = QJsonDocument::fromJson(reply.value().toUtf8());
    if (doc.isObject()) {
        out = doc.object().toVariantMap();
    }
    return out;
}
