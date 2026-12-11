#pragma once

#include <QFileSystemWatcher>
#include <QObject>
#include <QString>
#include <QVariantMap>

/**
 * Manages the shared user-local configuration file at:
 *   ~/.config/ascii-wallpaper/config.json
 * Used by standalone backends and synchronized with Plasma 6 settings.
 */
class ConfigStore : public QObject
{
    Q_OBJECT

public:
    explicit ConfigStore(QObject *parent = nullptr);

    QString filePath() const { return m_filePath; }
    QVariantMap defaults() const;
    QVariantMap load() const;
    bool save(const QVariantMap &partialOrFull);

signals:
    void configFileChanged();

private:
    static QVariantMap sanitize(const QVariantMap &raw, const QVariantMap &base);
    void ensureWatch();

    QString m_filePath;
    QFileSystemWatcher m_watcher;
};
