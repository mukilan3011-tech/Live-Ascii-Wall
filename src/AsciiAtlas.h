#pragma once

#include <QObject>
#include <QString>
#include <QStringList>
#include <QUrl>
#include <QVariantMap>
#include <QtQml/qqmlregistration.h>

class AsciiAtlas : public QObject
{
    Q_OBJECT
    QML_ELEMENT

    Q_PROPERTY(QString fontFamily READ fontFamily WRITE setFontFamily NOTIFY atlasChanged)
    Q_PROPERTY(QString rampPreset READ rampPreset WRITE setRampPreset NOTIFY atlasChanged)
    Q_PROPERTY(QString customChars READ customChars WRITE setCustomChars NOTIFY atlasChanged)
    Q_PROPERTY(QUrl atlasUrl READ atlasUrl NOTIFY atlasChanged)
    Q_PROPERTY(int glyphCount READ glyphCount NOTIFY atlasChanged)
    Q_PROPERTY(double cellAspect READ cellAspect NOTIFY atlasChanged)
    Q_PROPERTY(QString resolvedFont READ resolvedFont NOTIFY atlasChanged)
    Q_PROPERTY(QString activeRamp READ activeRamp NOTIFY atlasChanged)
    Q_PROPERTY(QUrl defaultVideoUrl READ defaultVideoUrl CONSTANT)
    Q_PROPERTY(QStringList monospaceFonts READ monospaceFonts CONSTANT)
    Q_PROPERTY(bool hwAccelConfigured READ hwAccelConfigured CONSTANT)
    Q_PROPERTY(QString gpuVendor READ gpuVendor CONSTANT)
    Q_PROPERTY(QString hwAccelBackend READ hwAccelBackend CONSTANT)

public:
    explicit AsciiAtlas(QObject *parent = nullptr);

    QString fontFamily() const { return m_fontFamily; }
    void setFontFamily(const QString &family);

    QString rampPreset() const { return m_rampPreset; }
    void setRampPreset(const QString &preset);

    QString customChars() const { return m_customChars; }
    void setCustomChars(const QString &chars);

    QUrl atlasUrl() const { return m_atlasUrl; }
    int glyphCount() const { return m_glyphCount; }
    double cellAspect() const { return m_cellAspect; }
    QString resolvedFont() const { return m_resolvedFont; }
    QString activeRamp() const { return m_activeRamp; }
    QUrl defaultVideoUrl() const;
    QStringList monospaceFonts() const;
    bool hwAccelConfigured() const { return m_hwAccelConfigured; }
    QString gpuVendor() const { return m_gpuVendor; }
    QString hwAccelBackend() const { return m_hwAccelBackend; }

    Q_INVOKABLE void rebuild();
    Q_INVOKABLE QVariantMap validateVideo(const QString &pathOrUrl) const;
    Q_INVOKABLE QUrl localFileUrl(const QString &path) const;
    Q_INVOKABLE QVariantMap loadVideoProfile(const QString &pathOrUrl) const;
    Q_INVOKABLE QVariantMap saveVideoManualProfile(const QString &pathOrUrl, const QVariantMap &settings) const;
    Q_INVOKABLE QVariantMap resetVideoProfileToAuto(const QString &pathOrUrl) const;
    Q_INVOKABLE QString videoDisplayName(const QString &pathOrUrl) const;

    static QString rampForPreset(const QString &preset, const QString &customChars = QString());
    static QString resolveMonospaceFont(const QString &preferred);

signals:
    void atlasChanged();

private:
    void generateAtlas();

    QString m_fontFamily = QStringLiteral("Hack");
    QString m_rampPreset = QStringLiteral("anime");
    QString m_customChars = QStringLiteral(" .:-=+*#%@");
    QUrl m_atlasUrl;
    int m_glyphCount = 0;
    double m_cellAspect = 1.9;
    QString m_resolvedFont;
    QString m_activeRamp;
    bool m_hwAccelConfigured = false;
    QString m_gpuVendor;
    QString m_hwAccelBackend;
};
