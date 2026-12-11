#pragma once

#include "ConfigStore.h"

#include <QObject>
#include <QString>
#include <QVariantMap>
#include <QtQml/qqmlregistration.h>

class QTimer;

/**
 * Process-wide + DBus-backed live playback & config bridge between:
 *  - Desktop wallpaper instance(s) (Plasma main.qml / standalone host)
 *  - Plasma Desktop Settings UI (config.qml)
 *  - Standalone glassmorphism settings window (SettingsWindow.qml)
 *  - Shared JSON configuration store (~/.config/ascii-wallpaper/config.json)
 */
class AsciiBridge : public QObject
{
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.ascii.luffy.Control")
    QML_ELEMENT
    QML_SINGLETON

    Q_PROPERTY(bool playing READ playing NOTIFY stateChanged)
    Q_PROPERTY(bool paused READ paused NOTIFY stateChanged)
    Q_PROPERTY(bool stopped READ stopped NOTIFY stateChanged)
    Q_PROPERTY(qint64 positionMs READ positionMs NOTIFY positionChanged)
    Q_PROPERTY(qint64 durationMs READ durationMs NOTIFY stateChanged)
    Q_PROPERTY(double volume READ volume NOTIFY stateChanged)
    Q_PROPERTY(bool muted READ muted NOTIFY stateChanged)
    Q_PROPERTY(bool loopPlayback READ loopPlayback NOTIFY stateChanged)
    Q_PROPERTY(QString videoPath READ videoPath NOTIFY stateChanged)
    Q_PROPERTY(int videoWidth READ videoWidth NOTIFY stateChanged)
    Q_PROPERTY(int videoHeight READ videoHeight NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    Q_PROPERTY(bool isHost READ isHost NOTIFY dbusStateChanged)
    Q_PROPERTY(bool dbusRegistered READ dbusRegistered NOTIFY dbusStateChanged)
    Q_PROPERTY(QString dbusError READ dbusError NOTIFY dbusStateChanged)
    Q_PROPERTY(QString configFilePath READ configFilePath CONSTANT)
    Q_PROPERTY(QVariantMap sharedConfig READ loadConfig NOTIFY configChanged)

public:
    explicit AsciiBridge(QObject *parent = nullptr);
    ~AsciiBridge() override;

    bool playing() const { return m_playing; }
    bool paused() const { return m_paused; }
    bool stopped() const { return m_stopped; }
    qint64 positionMs() const { return m_positionMs; }
    qint64 durationMs() const { return m_durationMs; }
    double volume() const { return m_volume; }
    bool muted() const { return m_muted; }
    bool loopPlayback() const { return m_loopPlayback; }
    QString videoPath() const { return m_videoPath; }
    int videoWidth() const { return m_videoWidth; }
    int videoHeight() const { return m_videoHeight; }
    QString errorText() const { return m_errorText; }
    bool isHost() const { return m_isHost; }
    bool dbusRegistered() const { return m_dbusRegistered; }
    QString dbusError() const { return m_dbusError; }

    // Explicit host/client lifecycle management
    Q_INVOKABLE bool registerHost(bool isHost);
    Q_INVOKABLE void unregisterHost();

    // Called by active wallpaper host to publish live playback telemetry
    Q_INVOKABLE void reportTelemetry(bool playing, bool paused, bool stopped,
                                         qint64 posMs, qint64 durMs,
                                         double volume, bool muted, bool loopPlayback,
                                         const QString &videoPath, int vw, int vh,
                                         const QString &errorText);
    Q_INVOKABLE void reportPosition(qint64 posMs, qint64 durMs);

    Q_INVOKABLE bool applyPlasmaConfig(const QVariantMap &values);
    Q_INVOKABLE QVariantMap readPlasmaConfig();

    // Shared JSON configuration (~/.config/ascii-wallpaper/config.json)
    QString configFilePath() const { return m_configStore.filePath(); }
    Q_INVOKABLE QVariantMap defaultConfig() const;
    Q_INVOKABLE QVariantMap loadConfig() const;
    Q_INVOKABLE bool saveConfig(const QVariantMap &values);
    Q_INVOKABLE bool applyConfig(const QVariantMap &values);

public slots:
    // Called by UI controls (config.qml / SettingsWindow.qml) and DBus to control live wallpaper
    void play();
    void pause();
    void togglePlayPause();
    void stop();
    void seek(qint64 posMs);
    void setVolume(double volume);
    void setMuted(bool muted);
    void setLoopPlayback(bool loop);

signals:
    void stateChanged();
    void positionChanged();
    void configChanged();
    void dbusStateChanged();

    // Commands consumed by active wallpaper host
    void playRequested();
    void pauseRequested();
    void togglePlayPauseRequested();
    void stopRequested();
    void seekRequested(qint64 posMs);
    void volumeRequested(double volume);
    void mutedRequested(bool muted);
    void loopRequested(bool loop);

private:
    void cleanupDbus();
    void sendDbusCommand(const QString &method, const QVariantList &args = {});
    void pollDbusState();
    void setDbusError(const QString &err);

    bool m_isHost = false;
    bool m_dbusObjectRegistered = false;
    bool m_dbusRegistered = false;
    int m_hostCount = 0;
    QString m_dbusError;
    QTimer *m_pollTimer = nullptr;

    bool m_playing = false;
    bool m_paused = false;
    bool m_stopped = false;
    qint64 m_positionMs = 0;
    qint64 m_durationMs = 0;
    double m_volume = 0.7;
    bool m_muted = true;
    bool m_loopPlayback = true;
    QString m_videoPath;
    int m_videoWidth = 0;
    int m_videoHeight = 0;
    QString m_errorText;
    ConfigStore m_configStore;
};
