#include "ConfigStore.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>
#include <QStandardPaths>

#include <algorithm>
#include <cmath>

ConfigStore::ConfigStore(QObject *parent)
    : QObject(parent)
{
    const QString cfgRoot = QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation);
    m_filePath = cfgRoot + QStringLiteral("/ascii-wallpaper/config.json");

    connect(&m_watcher, &QFileSystemWatcher::fileChanged, this, [this](const QString &path) {
        if (QFileInfo::exists(path) && !m_watcher.files().contains(path)) {
            m_watcher.addPath(path);
        }
        emit configFileChanged();
    });
    connect(&m_watcher, &QFileSystemWatcher::directoryChanged, this, [this](const QString &) {
        ensureWatch();
        if (QFileInfo::exists(m_filePath)) {
            emit configFileChanged();
        }
    });

    ensureWatch();
}

void ConfigStore::ensureWatch()
{
    const QString parentDir = QFileInfo(m_filePath).absolutePath();
    if (QFileInfo::exists(parentDir) && !m_watcher.directories().contains(parentDir)) {
        m_watcher.addPath(parentDir);
    }
    if (QFileInfo::exists(m_filePath) && !m_watcher.files().contains(m_filePath)) {
        m_watcher.addPath(m_filePath);
    }
}

QVariantMap ConfigStore::defaults() const
{
    return {
        {QStringLiteral("VideoPath"), QString()},
        {QStringLiteral("CharSize"), 9},
        {QStringLiteral("Density"), 1.0},
        {QStringLiteral("Contrast"), 1.15},
        {QStringLiteral("Brightness"), 0.0},
        {QStringLiteral("Gamma"), 1.0},
        {QStringLiteral("EdgeBoost"), 0.45},
        {QStringLiteral("Scanlines"), false},
        {QStringLiteral("ScanlineIntensity"), 0.25},
        {QStringLiteral("RampPreset"), QStringLiteral("anime")},
        {QStringLiteral("CustomChars"), QStringLiteral(" .:-=+*#%@")},
        {QStringLiteral("FontFamily"), QStringLiteral("Hack")},
        {QStringLiteral("RenderQuality"), 2},
        {QStringLiteral("FitMode"), 0},
        {QStringLiteral("PlaybackRate"), 1.0},
        {QStringLiteral("Paused"), false},
        {QStringLiteral("Loop"), true},
        {QStringLiteral("Volume"), 0.7},
        {QStringLiteral("Muted"), true},
    };
}

QVariantMap ConfigStore::sanitize(const QVariantMap &raw, const QVariantMap &base)
{
    QVariantMap out = base;

    auto copyStr = [&](const QString &k) {
        if (raw.contains(k)) {
            out[k] = raw.value(k).toString();
        }
    };
    auto copyBool = [&](const QString &k) {
        if (raw.contains(k)) {
            const QVariant v = raw.value(k);
            if (v.typeId() == QMetaType::QString) {
                const QString s = v.toString().trimmed().toLower();
                out[k] = (s == QLatin1String("true") || s == QLatin1String("1") || s == QLatin1String("yes"));
            } else {
                out[k] = v.toBool();
            }
        }
    };
    auto copyInt = [&](const QString &k, int lo, int hi) {
        if (raw.contains(k)) {
            bool ok = false;
            int val = raw.value(k).toInt(&ok);
            if (ok) {
                out[k] = std::clamp(val, lo, hi);
            }
        }
    };
    auto copyDouble = [&](const QString &k, double lo, double hi) {
        if (raw.contains(k)) {
            bool ok = false;
            double val = raw.value(k).toDouble(&ok);
            if (ok && std::isfinite(val)) {
                out[k] = std::clamp(val, lo, hi);
            }
        }
    };

    copyStr(QStringLiteral("VideoPath"));
    copyInt(QStringLiteral("CharSize"), 5, 28);
    copyDouble(QStringLiteral("Density"), 0.3, 2.2);
    copyDouble(QStringLiteral("Contrast"), 0.4, 3.0);
    copyDouble(QStringLiteral("Brightness"), -0.6, 0.6);
    copyDouble(QStringLiteral("Gamma"), 0.35, 2.5);
    copyDouble(QStringLiteral("EdgeBoost"), 0.0, 1.0);
    copyBool(QStringLiteral("Scanlines"));
    copyDouble(QStringLiteral("ScanlineIntensity"), 0.0, 0.85);
    copyStr(QStringLiteral("RampPreset"));
    copyStr(QStringLiteral("CustomChars"));
    copyStr(QStringLiteral("FontFamily"));
    copyInt(QStringLiteral("RenderQuality"), 0, 3);
    copyInt(QStringLiteral("FitMode"), 0, 1);
    copyDouble(QStringLiteral("PlaybackRate"), 0.25, 2.0);
    copyBool(QStringLiteral("Paused"));
    copyBool(QStringLiteral("Loop"));
    copyDouble(QStringLiteral("Volume"), 0.0, 1.0);
    copyBool(QStringLiteral("Muted"));

    return out;
}

QVariantMap ConfigStore::load() const
{
    const QVariantMap base = defaults();
    QFile file(m_filePath);
    if (!file.exists() || !file.open(QIODevice::ReadOnly)) {
        return base;
    }

    const QByteArray bytes = file.readAll();
    file.close();
    if (bytes.trimmed().isEmpty()) {
        return base;
    }

    QJsonParseError err;
    const QJsonDocument doc = QJsonDocument::fromJson(bytes, &err);
    if (err.error != QJsonParseError::NoError || !doc.isObject()) {
        return base;
    }

    return sanitize(doc.object().toVariantMap(), base);
}

bool ConfigStore::save(const QVariantMap &partialOrFull)
{
    const QVariantMap current = load();
    const QVariantMap merged = sanitize(partialOrFull, current);

    const QFileInfo fi(m_filePath);
    if (!QDir().mkpath(fi.absolutePath())) {
        return false;
    }

    QSaveFile file(m_filePath);
    if (!file.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
        return false;
    }

    const QJsonDocument doc(QJsonObject::fromVariantMap(merged));
    if (file.write(doc.toJson(QJsonDocument::Indented)) < 0) {
        file.cancelWriting();
        return false;
    }
    if (!file.commit()) {
        return false;
    }

    ensureWatch();
    emit configFileChanged();
    return true;
}
