#include "AsciiAtlas.h"

#include <QCoreApplication>
#include <QCryptographicHash>
#include <QDir>
#include <QFileInfo>
#include <QFont>
#include <QFontDatabase>
#include <QFontMetricsF>
#include <QImage>
#include <QJsonDocument>
#include <QJsonObject>
#include <QPainter>
#include <QProcess>
#include <QSet>
#include <QStandardPaths>

extern "C" {
#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libavutil/avutil.h>
}

#include <algorithm>
#include <vector>

namespace {

constexpr int kSlotWidth = 36;
constexpr int kSlotHeight = 68;

struct GpuAccelDetection {
    QString vendor;
    QString backend;
    bool configured = false;
};

GpuAccelDetection configureGpuAcceleration()
{
    bool hasIntel = false;
    bool hasAmd = false;
    bool hasNvidia = false;

    const QDir drmDir(QStringLiteral("/sys/class/drm"));
    const QStringList cards = drmDir.entryList({QStringLiteral("card*")}, QDir::Dirs | QDir::NoDotAndDotDot);
    for (const QString &card : cards) {
        if (card.contains(QLatin1Char('-')))
            continue;
        QFile vendorFile(drmDir.filePath(card + QStringLiteral("/device/vendor")));
        if (!vendorFile.open(QIODevice::ReadOnly | QIODevice::Text))
            continue;
        const QString vid = QString::fromLatin1(vendorFile.readAll()).trimmed().toLower();
        if (vid == QLatin1String("0x8086")) {
            hasIntel = true;
        } else if (vid == QLatin1String("0x1002")) {
            hasAmd = true;
        } else if (vid == QLatin1String("0x10de")) {
            hasNvidia = true;
        }
    }

    QStringList vendors;
    if (hasIntel) vendors << QStringLiteral("intel");
    if (hasAmd) vendors << QStringLiteral("amd");
    if (hasNvidia) vendors << QStringLiteral("nvidia");
    const QString vendorStr = vendors.isEmpty() ? QStringLiteral("unknown") : vendors.join(QLatin1Char('+'));

    // Respect explicit user overrides only; otherwise allow Qt Multimedia's
    // automatic hardware-device selection and software decoding fallback.
    if (qEnvironmentVariableIsSet("QT_FFMPEG_DECODING_HW_DEVICE_TYPES") || qEnvironmentVariableIsSet("LIBVA_DRIVER_NAME")) {
        const QString hwTypes = QString::fromLocal8Bit(qgetenv("QT_FFMPEG_DECODING_HW_DEVICE_TYPES")).trimmed();
        const QString libvaDriver = QString::fromLocal8Bit(qgetenv("LIBVA_DRIVER_NAME")).trimmed();
        QString configuredDesc = hwTypes.isEmpty() ? QStringLiteral("custom") : hwTypes;
        if (!libvaDriver.isEmpty()) {
            configuredDesc += QLatin1Char(':') + libvaDriver;
        }
        return {vendorStr, configuredDesc, true};
    }

    return {vendorStr, QStringLiteral("auto"), false};
}

QString normalizeLocalPath(const QString &pathOrUrl)
{
    const QString trimmed = pathOrUrl.trimmed();
    if (trimmed.isEmpty())
        return {};
    const QUrl url(trimmed);
    if (url.isValid() && url.isLocalFile())
        return url.toLocalFile();
    if (trimmed.startsWith(QLatin1String("file://")))
        return QUrl(trimmed).toLocalFile();
    return trimmed;
}

} // namespace

AsciiAtlas::AsciiAtlas(QObject *parent)
    : QObject(parent)
{
    const GpuAccelDetection accel = configureGpuAcceleration();
    m_gpuVendor = accel.vendor;
    m_hwAccelBackend = accel.backend;
    m_hwAccelConfigured = accel.configured;
    generateAtlas();
}

void AsciiAtlas::setFontFamily(const QString &family)
{
    const QString trimmed = family.trimmed();
    if (m_fontFamily == trimmed)
        return;
    m_fontFamily = trimmed;
    generateAtlas();
    emit atlasChanged();
}

void AsciiAtlas::setRampPreset(const QString &preset)
{
    const QString normalized = preset.trimmed().toLower();
    if (m_rampPreset == normalized)
        return;
    m_rampPreset = normalized;
    generateAtlas();
    emit atlasChanged();
}

void AsciiAtlas::setCustomChars(const QString &chars)
{
    if (m_customChars == chars)
        return;
    m_customChars = chars;
    if (m_rampPreset == QLatin1String("custom")) {
        generateAtlas();
        emit atlasChanged();
    }
}

void AsciiAtlas::rebuild()
{
    generateAtlas();
    emit atlasChanged();
}

QUrl AsciiAtlas::defaultVideoUrl() const
{
    const QString dataPath = QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation)
        + QStringLiteral("/ascii-wallpaper/Samurai_ascii.mp4");
    if (QFileInfo::exists(dataPath)) {
        return QUrl::fromLocalFile(dataPath);
    }
    const QString localFallback = QCoreApplication::applicationDirPath()
        + QStringLiteral("/../assets/Samurai_ascii.mp4");
    if (QFileInfo::exists(localFallback)) {
        return QUrl::fromLocalFile(QFileInfo(localFallback).canonicalFilePath());
    }
    return QUrl();
}

QStringList AsciiAtlas::monospaceFonts() const
{
    QStringList out;
    const QStringList preferred = {
        QStringLiteral("Hack"),
        QStringLiteral("JetBrainsMono Nerd Font"),
        QStringLiteral("CaskaydiaCove Nerd Font Mono"),
        QStringLiteral("DejaVu Sans Mono"),
        QStringLiteral("Liberation Mono"),
        QStringLiteral("Adwaita Mono"),
        QStringLiteral("FreeMono"),
    };
    const QStringList installed = QFontDatabase::families();
    for (const QString &f : preferred) {
        if (installed.contains(f, Qt::CaseInsensitive) && !out.contains(f)) {
            out.append(f);
        }
    }
    for (const QString &f : installed) {
        if (QFontDatabase::isFixedPitch(f) && !out.contains(f)) {
            out.append(f);
        }
        if (out.size() >= 25)
            break;
    }
    if (out.isEmpty()) {
        out.append(QFontDatabase::systemFont(QFontDatabase::FixedFont).family());
    }
    return out;
}

QVariantMap AsciiAtlas::validateVideo(const QString &pathOrUrl) const
{
    QVariantMap res;
    res.insert(QStringLiteral("valid"), false);

    const QString localPath = normalizeLocalPath(pathOrUrl);
    if (localPath.isEmpty()) {
        res.insert(QStringLiteral("error"), QStringLiteral("No video file specified."));
        return res;
    }

    const QFileInfo fi(localPath);
    if (!fi.exists() || !fi.isFile()) {
        res.insert(QStringLiteral("error"), QStringLiteral("File does not exist: %1").arg(localPath));
        return res;
    }
    if (!fi.isReadable() || fi.size() <= 0) {
        res.insert(QStringLiteral("error"), QStringLiteral("File is empty or unreadable."));
        return res;
    }

    AVFormatContext *fmtCtx = nullptr;
    const QByteArray pathBytes = localPath.toUtf8();
    int ret = avformat_open_input(&fmtCtx, pathBytes.constData(), nullptr, nullptr);
    if (ret < 0 || !fmtCtx) {
        char errBuf[AV_ERROR_MAX_STRING_SIZE] = {0};
        av_strerror(ret, errBuf, sizeof(errBuf));
        res.insert(QStringLiteral("error"), QStringLiteral("Unsupported or corrupt media container (%1).").arg(QString::fromUtf8(errBuf)));
        return res;
    }

    struct Guard {
        AVFormatContext **ctx;
        ~Guard() { if (*ctx) avformat_close_input(ctx); }
    } guard{&fmtCtx};

    if (avformat_find_stream_info(fmtCtx, nullptr) < 0) {
        res.insert(QStringLiteral("error"), QStringLiteral("Could not read media stream information."));
        return res;
    }

    const QString fmtName = fmtCtx->iformat && fmtCtx->iformat->name
        ? QString::fromUtf8(fmtCtx->iformat->name).toLower()
        : QString();
    const QString fmtLongName = fmtCtx->iformat && fmtCtx->iformat->long_name
        ? QString::fromUtf8(fmtCtx->iformat->long_name)
        : fmtName;
    if (fmtName.contains(QLatin1String("image2"))
        || fmtName.contains(QLatin1String("_pipe"))
        || fmtName == QLatin1String("tty")) {
        res.insert(QStringLiteral("error"), QStringLiteral("File is a still image or non-video format (%1), not a video.").arg(fmtName));
        return res;
    }

    const bool hasAudio = av_find_best_stream(fmtCtx, AVMEDIA_TYPE_AUDIO, -1, -1, nullptr, 0) >= 0;

    bool sawAttachedPic = false;
    int videoIdx = av_find_best_stream(fmtCtx, AVMEDIA_TYPE_VIDEO, -1, -1, nullptr, 0);
    if (videoIdx >= 0 && (fmtCtx->streams[videoIdx]->disposition & AV_DISPOSITION_ATTACHED_PIC) != 0) {
        sawAttachedPic = true;
        videoIdx = -1;
    }
    if (videoIdx < 0) {
        for (unsigned int i = 0; i < fmtCtx->nb_streams; ++i) {
            AVStream *st = fmtCtx->streams[i];
            if (!st || !st->codecpar || st->codecpar->codec_type != AVMEDIA_TYPE_VIDEO) {
                continue;
            }
            if ((st->disposition & AV_DISPOSITION_ATTACHED_PIC) != 0) {
                sawAttachedPic = true;
                continue;
            }
            if (st->codecpar->width > 0 && st->codecpar->height > 0) {
                videoIdx = static_cast<int>(i);
                break;
            }
        }
    }

    if (videoIdx < 0) {
        if (sawAttachedPic && hasAudio) {
            res.insert(QStringLiteral("error"), QStringLiteral("File is an audio file with attached cover art, not a video."));
        } else if (sawAttachedPic) {
            res.insert(QStringLiteral("error"), QStringLiteral("File only contains a still image stream."));
        } else if (hasAudio) {
            res.insert(QStringLiteral("error"), QStringLiteral("File is audio-only and contains no playable video stream."));
        } else {
            res.insert(QStringLiteral("error"), QStringLiteral("File contains no playable video stream."));
        }
        return res;
    }

    // Record whether an extra attached cover art stream is also present alongside the video stream.
    if (!sawAttachedPic) {
        for (unsigned int i = 0; i < fmtCtx->nb_streams; ++i) {
            AVStream *st = fmtCtx->streams[i];
            if (st && st->codecpar && st->codecpar->codec_type == AVMEDIA_TYPE_VIDEO
                && (st->disposition & AV_DISPOSITION_ATTACHED_PIC) != 0) {
                sawAttachedPic = true;
                break;
            }
        }
    }

    AVStream *vstream = fmtCtx->streams[videoIdx];
    AVCodecParameters *cp = vstream->codecpar;
    if (!cp || cp->width <= 0 || cp->height <= 0) {
        res.insert(QStringLiteral("error"), QStringLiteral("Video stream has invalid dimensions."));
        return res;
    }

    const QString codecName = QString::fromUtf8(avcodec_get_name(cp->codec_id));
    const AVCodecDescriptor *codecDesc = avcodec_descriptor_get(cp->codec_id);
    const QString codecLongName = codecDesc && codecDesc->long_name
        ? QString::fromUtf8(codecDesc->long_name)
        : codecName;

    const AVCodec *codec = avcodec_find_decoder(cp->codec_id);
    if (!codec) {
        res.insert(QStringLiteral("error"),
                   QStringLiteral("Codec '%1' in container '%2' has no decoder available in the linked FFmpeg validation libraries.")
                       .arg(codecName, fmtName));
        return res;
    }

    // Reject single-frame static GIFs while allowing animated GIFs (peek at most 2 packets, no decoding).
    if (fmtName == QLatin1String("gif")) {
        int gifFrames = 0;
        AVPacket *pkt = av_packet_alloc();
        if (pkt) {
            while (gifFrames < 2 && av_read_frame(fmtCtx, pkt) >= 0) {
                if (pkt->stream_index == videoIdx) {
                    ++gifFrames;
                }
                av_packet_unref(pkt);
            }
            av_packet_free(&pkt);
        }
        if (gifFrames < 2) {
            res.insert(QStringLiteral("error"), QStringLiteral("File is a static GIF image, not an animated video."));
            return res;
        }
    }

    double fps = 0.0;
    AVRational rate = av_guess_frame_rate(fmtCtx, vstream, nullptr);
    if (rate.num <= 0 || rate.den <= 0) {
        rate = vstream->avg_frame_rate;
    }
    if (rate.num <= 0 || rate.den <= 0) {
        rate = vstream->r_frame_rate;
    }
    if (rate.num > 0 && rate.den > 0) {
        fps = av_q2d(rate);
    }

    qint64 durationMs = 0;
    if (fmtCtx->duration > 0) {
        durationMs = fmtCtx->duration / (AV_TIME_BASE / 1000);
    } else if (vstream->duration > 0 && vstream->time_base.den > 0) {
        durationMs = static_cast<qint64>(vstream->duration * av_q2d(vstream->time_base) * 1000.0);
    }

    res.insert(QStringLiteral("valid"), true);
    res.insert(QStringLiteral("path"), localPath);
    res.insert(QStringLiteral("fileName"), fi.fileName());
    res.insert(QStringLiteral("url"), QUrl::fromLocalFile(localPath).toString());
    res.insert(QStringLiteral("container"), fmtName);
    res.insert(QStringLiteral("containerLongName"), fmtLongName);
    res.insert(QStringLiteral("width"), cp->width);
    res.insert(QStringLiteral("height"), cp->height);
    res.insert(QStringLiteral("fps"), fps);
    res.insert(QStringLiteral("durationMs"), durationMs);
    res.insert(QStringLiteral("codec"), codecName);
    res.insert(QStringLiteral("codecLongName"), codecLongName);
    res.insert(QStringLiteral("ffmpegDecoder"), QString::fromUtf8(codec->name));
    res.insert(QStringLiteral("ffmpegDecoderAvailable"), true);
    res.insert(QStringLiteral("validationBackend"), QStringLiteral("ffmpeg"));
    res.insert(QStringLiteral("hasAudio"), hasAudio);
    res.insert(QStringLiteral("hasAttachedCoverArt"), sawAttachedPic);
    res.insert(QStringLiteral("error"), QString());
    return res;
}

QUrl AsciiAtlas::localFileUrl(const QString &path) const
{
    if (path.isEmpty()) {
        return {};
    }
    return QUrl::fromLocalFile(path);
}

QString AsciiAtlas::rampForPreset(const QString &preset, const QString &customChars)
{
    if (preset == QLatin1String("custom")) {
        QString cleaned;
        QSet<QChar> seen;
        cleaned.append(QLatin1Char(' '));
        seen.insert(QLatin1Char(' '));
        for (const QChar &ch : customChars) {
            if (!ch.isPrint() || seen.contains(ch))
                continue;
            seen.insert(ch);
            cleaned.append(ch);
        }
        if (cleaned.size() >= 2) {
            return cleaned;
        }
    }
    if (preset == QLatin1String("compact")) {
        return QStringLiteral(" .:-=+*#%@");
    }
    if (preset == QLatin1String("minimal")) {
        return QStringLiteral(" .oO@");
    }
    if (preset == QLatin1String("symbols")) {
        return QStringLiteral(" .'`^\",:;!~+-=?*#%@");
    }
    if (preset == QLatin1String("dense")) {
        return QStringLiteral(" .'`^\",:;Il!i><~+_-?][}{1)(|/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$");
    }
    // "anime" (default): balanced high-detail ramp
    return QStringLiteral(" .,:;r$zunvcxLOGDQ0+NMW&@");
}

QString AsciiAtlas::resolveMonospaceFont(const QString &preferred)
{
    const QStringList families = QFontDatabase::families();
    const QStringList candidates = {
        preferred,
        QStringLiteral("Hack"),
        QStringLiteral("JetBrainsMono Nerd Font"),
        QStringLiteral("CaskaydiaCove Nerd Font Mono"),
        QStringLiteral("DejaVu Sans Mono"),
        QStringLiteral("Liberation Mono"),
        QStringLiteral("Adwaita Mono"),
        QStringLiteral("FreeMono"),
    };

    for (const QString &candidate : candidates) {
        if (!candidate.isEmpty() && families.contains(candidate, Qt::CaseInsensitive)) {
            return candidate;
        }
    }
    return QFontDatabase::systemFont(QFontDatabase::FixedFont).family();
}

void AsciiAtlas::generateAtlas()
{
    const QString rawRamp = rampForPreset(m_rampPreset, m_customChars);
    m_resolvedFont = resolveMonospaceFont(m_fontFamily);

    QFont font(m_resolvedFont);
    font.setPixelSize(46);
    font.setWeight(QFont::DemiBold);
    font.setStyleStrategy(static_cast<QFont::StyleStrategy>(QFont::PreferAntialias | QFont::PreferQuality));
    font.setHintingPreference(QFont::PreferFullHinting);

    QFontMetricsF fm(font);
    const double charW = std::max(1.0, fm.horizontalAdvance(QLatin1Char('M')));
    const double charH = std::max(1.0, fm.height());
    m_cellAspect = std::clamp(charH / charW, 1.5, 2.3);

    struct GlyphItem {
        QChar ch;
        quint64 weight = 0;
        QImage img;
    };
    std::vector<GlyphItem> glyphs;
    glyphs.reserve(rawRamp.size());

    for (int i = 0; i < rawRamp.size(); ++i) {
        const QChar ch = rawRamp.at(i);
        QImage slot(kSlotWidth, kSlotHeight, QImage::Format_RGBA8888);
        slot.fill(Qt::transparent);

        quint64 weight = 0;
        if (!ch.isSpace()) {
            QPainter p(&slot);
            p.setRenderHint(QPainter::TextAntialiasing, true);
            p.setRenderHint(QPainter::Antialiasing, true);
            p.setFont(font);
            p.setPen(Qt::white);
            p.drawText(QRectF(0, 0, kSlotWidth, kSlotHeight), Qt::AlignCenter, QString(ch));
            p.end();

            for (int y = 0; y < kSlotHeight; ++y) {
                const QRgb *line = reinterpret_cast<const QRgb *>(slot.constScanLine(y));
                for (int x = 0; x < kSlotWidth; ++x) {
                    weight += qAlpha(line[x]);
                }
            }
        }
        glyphs.push_back({ch, weight, std::move(slot)});
    }

    std::stable_sort(glyphs.begin(), glyphs.end(), [](const GlyphItem &a, const GlyphItem &b) {
        return a.weight < b.weight;
    });

    QString sortedRamp;
    sortedRamp.reserve(static_cast<int>(glyphs.size()));
    for (const auto &g : glyphs) {
        sortedRamp.append(g.ch);
    }

    m_activeRamp = sortedRamp;
    m_glyphCount = sortedRamp.size();

    const QString cacheDir = QStandardPaths::writableLocation(QStandardPaths::GenericCacheLocation)
        + QStringLiteral("/ascii-wallpaper");
    QDir().mkpath(cacheDir);

    const QByteArray key = (m_resolvedFont + QLatin1Char('|') + sortedRamp + QStringLiteral("|v2")).toUtf8();
    const QString hash = QString::fromLatin1(QCryptographicHash::hash(key, QCryptographicHash::Sha256).toHex().left(16));
    const QString filePath = cacheDir + QStringLiteral("/atlas_%1.png").arg(hash);

    if (!QFileInfo::exists(filePath)) {
        const int width = kSlotWidth * m_glyphCount;
        const int height = kSlotHeight;
        QImage atlas(width, height, QImage::Format_RGBA8888);
        atlas.fill(Qt::transparent);

        QPainter painter(&atlas);
        for (int i = 0; i < m_glyphCount; ++i) {
            painter.drawImage(i * kSlotWidth, 0, glyphs[i].img);
        }
        painter.end();
        atlas.save(filePath, "PNG");
    }

    m_atlasUrl = QUrl::fromLocalFile(filePath);
}

namespace {

QString resolveVideoPathLocal(const QString &pathOrUrl, const QUrl &defaultUrl)
{
    QString raw = pathOrUrl.trimmed();
    if (raw.isEmpty()) {
        return defaultUrl.isLocalFile() ? defaultUrl.toLocalFile() : QString();
    }
    if (raw.startsWith(QLatin1String("file://"))) {
        const QUrl url(raw);
        if (url.isLocalFile()) {
            return url.toLocalFile();
        }
    }
    return raw;
}

QString resolveVideoProfilesScript(const QUrl &defaultUrl)
{
    const QString envOverride = qEnvironmentVariable("ASCII_WALLPAPER_PROFILES_SCRIPT");
    if (!envOverride.isEmpty() && QFileInfo::exists(envOverride)) {
        return envOverride;
    }

    const QString appRelative = QCoreApplication::applicationDirPath() + QStringLiteral("/../scripts/video_profiles.py");
    if (QFileInfo::exists(appRelative)) {
        return QFileInfo(appRelative).canonicalFilePath();
    }

    if (defaultUrl.isLocalFile()) {
        const QString canonVideo = QFileInfo(defaultUrl.toLocalFile()).canonicalFilePath();
        if (!canonVideo.isEmpty()) {
            const QString repoScript = QFileInfo(canonVideo).dir().absoluteFilePath(QStringLiteral("../scripts/video_profiles.py"));
            if (QFileInfo::exists(repoScript)) {
                return QFileInfo(repoScript).canonicalFilePath();
            }
        }
    }

    return QString();
}

QVariantMap invokeProfileHelper(const QUrl &defaultUrl, const QStringList &args)
{
    const QString script = resolveVideoProfilesScript(defaultUrl);
    if (script.isEmpty()) {
        return {
            {QStringLiteral("valid"), false},
            {QStringLiteral("error"), QStringLiteral("video_profiles.py helper script not found.")},
        };
    }

    QProcess proc;
    QStringList fullArgs;
    fullArgs.append(script);
    const QString storeOverride = qEnvironmentVariable("ASCII_WALLPAPER_PROFILES_STORE");
    if (!storeOverride.isEmpty()) {
        fullArgs << QStringLiteral("--store") << storeOverride;
    }
    fullArgs.append(args);

    proc.start(QStringLiteral("python3"), fullArgs);
    if (!proc.waitForFinished(15000)) {
        proc.kill();
        proc.waitForFinished(1000);
        return {
            {QStringLiteral("valid"), false},
            {QStringLiteral("error"), QStringLiteral("Video analysis timed out.")},
        };
    }

    const QByteArray out = proc.readAllStandardOutput().trimmed();
    QJsonParseError err;
    const QJsonDocument doc = QJsonDocument::fromJson(out, &err);
    if (err.error != QJsonParseError::NoError || !doc.isObject()) {
        return {
            {QStringLiteral("valid"), false},
            {QStringLiteral("error"), QString::fromUtf8(proc.readAllStandardError().trimmed())},
        };
    }
    return doc.object().toVariantMap();
}

} // namespace

QString AsciiAtlas::videoDisplayName(const QString &pathOrUrl) const
{
    const QString local = resolveVideoPathLocal(pathOrUrl, defaultVideoUrl());
    if (local.isEmpty()) {
        return QStringLiteral("Default Video");
    }
    const QFileInfo fi(local);
    return fi.fileName().isEmpty() ? local : fi.fileName();
}

QVariantMap AsciiAtlas::loadVideoProfile(const QString &pathOrUrl) const
{
    const QString local = resolveVideoPathLocal(pathOrUrl, defaultVideoUrl());
    if (local.isEmpty()) {
        return {
            {QStringLiteral("valid"), false},
            {QStringLiteral("error"), QStringLiteral("No video path provided.")},
        };
    }
    return invokeProfileHelper(defaultVideoUrl(), {QStringLiteral("load"), local});
}

QVariantMap AsciiAtlas::saveVideoManualProfile(const QString &pathOrUrl, const QVariantMap &settings) const
{
    const QString local = resolveVideoPathLocal(pathOrUrl, defaultVideoUrl());
    if (local.isEmpty()) {
        return {
            {QStringLiteral("valid"), false},
            {QStringLiteral("error"), QStringLiteral("No video path provided.")},
        };
    }
    const QString jsonStr = QString::fromUtf8(QJsonDocument(QJsonObject::fromVariantMap(settings)).toJson(QJsonDocument::Compact));
    return invokeProfileHelper(defaultVideoUrl(), {QStringLiteral("save-manual"), local, QStringLiteral("--settings-json"), jsonStr});
}

QVariantMap AsciiAtlas::resetVideoProfileToAuto(const QString &pathOrUrl) const
{
    const QString local = resolveVideoPathLocal(pathOrUrl, defaultVideoUrl());
    if (local.isEmpty()) {
        return {
            {QStringLiteral("valid"), false},
            {QStringLiteral("error"), QStringLiteral("No video path provided.")},
        };
    }
    return invokeProfileHelper(defaultVideoUrl(), {QStringLiteral("reset"), local});
}
