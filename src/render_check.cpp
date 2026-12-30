#include "AsciiAtlas.h"

#include <QCommandLineParser>
#include <QDir>
#include <QFileInfo>
#include <QGuiApplication>
#include <QImage>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QString>

#include <algorithm>
#include <cmath>
#include <cstdio>

namespace {

// Offline CPU mirror of ascii.frag math for verifying visual clarity and original RGB color preservation.
QImage renderAsciiFrameCpu(const QImage &src, const QImage &atlas, int glyphCount,
                           int cellW, double cellAspect, double density,
                           double contrast, double brightness, double gamma, double edgeBoost,
                           bool scanlines, double scanlineIntensity,
                           int outW, int outH)
{
    const int cellH = std::max(4, static_cast<int>(std::lround(cellW * cellAspect)));
    QImage out(outW, outH, QImage::Format_RGB32);
    out.fill(Qt::black);

    const double screenAspect = static_cast<double>(outW) / outH;
    const double videoAspect = static_cast<double>(src.width()) / src.height();
    double scaleX = 1.0, scaleY = 1.0;
    if (screenAspect > videoAspect) {
        scaleY = videoAspect / screenAspect;
    } else {
        scaleX = screenAspect / videoAspect;
    }

    const int cols = (outW + cellW - 1) / cellW;
    const int rows = (outH + cellH - 1) / cellH;
    const int slotW = atlas.width() / glyphCount;
    const int slotH = atlas.height();

    auto sampleRgb = [&](double u, double v, double &r, double &g, double &b, double &l) {
        const int sx = std::clamp(static_cast<int>(u * src.width()), 0, src.width() - 1);
        const int sy = std::clamp(static_cast<int>(v * src.height()), 0, src.height() - 1);
        const QRgb p = src.pixel(sx, sy);
        r = qRed(p) / 255.0;
        g = qGreen(p) / 255.0;
        b = qBlue(p) / 255.0;
        l = 0.2126 * r + 0.7152 * g + 0.0722 * b;
    };

    for (int r = 0; r < rows; ++r) {
        for (int c = 0; c < cols; ++c) {
            const double screenU = ((c + 0.5) * cellW) / outW;
            const double screenV = ((r + 0.5) * cellH) / outH;
            const double videoU = (screenU - 0.5) * scaleX + 0.5;
            const double videoV = (screenV - 0.5) * scaleY + 0.5;

            const double stepU = (static_cast<double>(cellW) / outW) * scaleX * 0.32;
            const double stepV = (static_cast<double>(cellH) / outH) * scaleY * 0.32;

            double sumR = 0.0, sumG = 0.0, sumB = 0.0;
            double sumL = 0.0, minL = 1.0, maxL = 0.0;
            for (int dy = -1; dy <= 1; ++dy) {
                for (int dx = -1; dx <= 1; ++dx) {
                    double sr = 0, sg = 0, sb = 0, sl = 0;
                    sampleRgb(std::clamp(videoU + dx * stepU, 0.001, 0.999),
                              std::clamp(videoV + dy * stepV, 0.001, 0.999),
                              sr, sg, sb, sl);
                    sumR += sr;
                    sumG += sg;
                    sumB += sb;
                    sumL += sl;
                    minL = std::min(minL, sl);
                    maxL = std::max(maxL, sl);
                }
            }
            const double avgR = sumR / 9.0;
            const double avgG = sumG / 9.0;
            const double avgB = sumB / 9.0;
            const double avgL = sumL / 9.0;
            const double localRange = std::max(maxL - minL, 0.0);
            const double inkWeight = std::clamp(localRange * 2.2, 0.0, 1.0) * edgeBoost;

            const double maxC = std::max({avgR, avgG, avgB});
            const double percepL = avgL * 0.75 + maxC * 0.25;
            double lum = percepL * (1.0 - inkWeight) + minL * inkWeight;

            lum = std::pow(std::max(lum, 0.0), 1.0 / gamma);
            lum = std::clamp((lum - 0.5) * contrast + 0.5 + brightness, 0.0, 1.0);

            const double blackCutoff = 0.14 + (0.015 - 0.14) * std::clamp(density * 0.5, 0.0, 1.0);
            double adjusted = std::clamp((lum - blackCutoff) / std::max(1.0 - blackCutoff, 0.001), 0.0, 1.0);
            adjusted = std::pow(adjusted, 1.0 / std::max(density, 0.15));

            const int gIdx = static_cast<int>(std::floor(std::clamp(adjusted, 0.0, 0.9999) * glyphCount));
            if (gIdx <= 0)
                continue;

            auto adjCh = [&](double v) {
                double g = std::pow(std::max(v, 0.0), 1.0 / gamma);
                return std::clamp((g - 0.5) * contrast + 0.5 + brightness, 0.0, 1.0);
            };
            const double inkScale = (percepL > 0.001)
                ? std::clamp(1.0 * (1.0 - inkWeight * 0.65) + (minL / percepL) * (inkWeight * 0.65), 0.2, 1.0)
                : 1.0;

            const double cr = adjCh(avgR) * inkScale;
            const double cg = adjCh(avgG) * inkScale;
            const double cb = adjCh(avgB) * inkScale;

            const int x0 = c * cellW;
            const int y0 = r * cellH;
            const int x1 = std::min(outW, x0 + cellW);
            const int y1 = std::min(outH, y0 + cellH);

            for (int py = y0; py < y1; ++py) {
                const double lv = static_cast<double>(py - y0) / cellH;
                const double slotV = 0.03 + 0.94 * lv;
                const int ay = std::clamp(static_cast<int>(slotV * slotH), 0, slotH - 1);
                double scanMul = 1.0;
                if (scanlines && scanlineIntensity > 0.001) {
                    const double wave = 0.5 + 0.5 * std::sin(py * 3.14159265);
                    scanMul = 1.0 - std::clamp(scanlineIntensity, 0.0, 0.85) * wave;
                }
                QRgb *dstLine = reinterpret_cast<QRgb *>(out.scanLine(py));
                for (int px = x0; px < x1; ++px) {
                    const double lu = static_cast<double>(px - x0) / cellW;
                    const double slotU = 0.06 + 0.88 * lu;
                    const int ax = std::clamp(gIdx * slotW + static_cast<int>(slotU * slotW), 0, atlas.width() - 1);
                    const double alpha = qAlpha(atlas.pixel(ax, ay)) / 255.0;
                    const int rr = std::clamp(static_cast<int>(std::lround(255.0 * cr * alpha * scanMul)), 0, 255);
                    const int gg = std::clamp(static_cast<int>(std::lround(255.0 * cg * alpha * scanMul)), 0, 255);
                    const int bb = std::clamp(static_cast<int>(std::lround(255.0 * cb * alpha * scanMul)), 0, 255);
                    dstLine[px] = qRgb(rr, gg, bb);
                }
            }
        }
    }
    return out;
}

} // namespace

int main(int argc, char **argv)
{
    qputenv("QT_QPA_PLATFORM", "offscreen");
    QGuiApplication app(argc, argv);

    QCommandLineParser parser;
    parser.addHelpOption();
    QCommandLineOption inputOpt(QStringLiteral("input"), QStringLiteral("Input video or image path"), QStringLiteral("path"));
    QCommandLineOption outputOpt(QStringLiteral("output"), QStringLiteral("Output PNG path"), QStringLiteral("path"));
    QCommandLineOption widthOpt(QStringLiteral("width"), QStringLiteral("Output width"), QStringLiteral("px"), QStringLiteral("1920"));
    QCommandLineOption heightOpt(QStringLiteral("height"), QStringLiteral("Output height"), QStringLiteral("px"), QStringLiteral("1080"));
    QCommandLineOption cellOpt(QStringLiteral("char-size"), QStringLiteral("Character cell width"), QStringLiteral("px"), QStringLiteral("9"));
    QCommandLineOption scanOpt(QStringLiteral("scanlines"), QStringLiteral("Enable CRT scanlines"));
    QCommandLineOption probeJsonOpt(QStringLiteral("probe-json"), QStringLiteral("Validate video file and print JSON metadata"), QStringLiteral("path"));
    parser.addOption(inputOpt);
    parser.addOption(outputOpt);
    parser.addOption(widthOpt);
    parser.addOption(heightOpt);
    parser.addOption(cellOpt);
    parser.addOption(scanOpt);
    parser.addOption(probeJsonOpt);
    parser.process(app);

    AsciiAtlas atlasHelper;
    if (parser.isSet(probeJsonOpt)) {
        const QVariantMap probe = atlasHelper.validateVideo(parser.value(probeJsonOpt));
        const QByteArray json = QJsonDocument(QJsonObject::fromVariantMap(probe)).toJson(QJsonDocument::Compact);
        std::printf("%s\n", json.constData());
        return probe.value(QStringLiteral("valid")).toBool() ? 0 : 1;
    }
    const QImage atlas(atlasHelper.atlasUrl().toLocalFile());
    if (atlas.isNull()) {
        std::fprintf(stderr, "Failed to generate ASCII atlas\n");
        return 1;
    }

    std::printf("Atlas generated: %s (%dx%d, glyphs=%d, font=%s, aspect=%.3f, gpu=%s, hwaccel=%s)\n",
                qPrintable(atlasHelper.atlasUrl().toLocalFile()),
                atlas.width(), atlas.height(),
                atlasHelper.glyphCount(),
                qPrintable(atlasHelper.resolvedFont()),
                atlasHelper.cellAspect(),
                qPrintable(atlasHelper.gpuVendor()),
                qPrintable(atlasHelper.hwAccelBackend()));

    if (!parser.isSet(inputOpt) || !parser.isSet(outputOpt)) {
        return 0;
    }

    const QString inputPath = parser.value(inputOpt);
    QImage frame(inputPath);
    if (frame.isNull()) {
        const QVariantMap probe = atlasHelper.validateVideo(inputPath);
        if (!probe.value(QStringLiteral("valid")).toBool()) {
            std::fprintf(stderr, "Video validation failed: %s\n", qPrintable(probe.value(QStringLiteral("error")).toString()));
            return 1;
        }
        const QString tmpFrame = QDir::tempPath() + QStringLiteral("/ascii_check_frame.png");
        QProcess ff;
        ff.start(QStringLiteral("ffmpeg"), {
            QStringLiteral("-y"), QStringLiteral("-ss"), QStringLiteral("1"),
            QStringLiteral("-i"), inputPath,
            QStringLiteral("-vframes"), QStringLiteral("1"),
            QStringLiteral("-vf"), QStringLiteral("scale=1920:1080"),
            tmpFrame
        });
        if (!ff.waitForFinished(15000) || ff.exitCode() != 0) {
            std::fprintf(stderr, "ffmpeg failed to extract frame from %s\n", qPrintable(inputPath));
            return 1;
        }
        frame.load(tmpFrame);
        QFile::remove(tmpFrame);
    }

    if (frame.isNull()) {
        std::fprintf(stderr, "Could not load frame from %s\n", qPrintable(inputPath));
        return 1;
    }

    const int outW = parser.value(widthOpt).toInt();
    const int outH = parser.value(heightOpt).toInt();
    const int charSize = parser.value(cellOpt).toInt();
    const bool scanlines = parser.isSet(scanOpt);

    const QImage rendered = renderAsciiFrameCpu(
        frame, atlas, atlasHelper.glyphCount(),
        charSize, atlasHelper.cellAspect(),
        1.0, 1.15, 0.0, 1.0, 0.45,
        scanlines, 0.25,
        outW, outH
    );

    const QString outputPath = parser.value(outputOpt);
    if (!rendered.save(outputPath, "PNG")) {
        std::fprintf(stderr, "Failed to save %s\n", qPrintable(outputPath));
        return 1;
    }

    std::printf("Rendered verification frame: %s (%dx%d)\n", qPrintable(outputPath), outW, outH);
    return 0;
}
