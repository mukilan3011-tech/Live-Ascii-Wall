#include "TransitionEngine.h"

#include <QJsonDocument>
#include <QJsonObject>
#include <QStringList>

#include <algorithm>
#include <utility>

TransitionEngine::TransitionEngine(QObject *parent)
    : QObject(parent)
    , m_rng(std::random_device{}())
{
    m_effects = {
        {0, QStringLiteral("matrix_rain"), QStringLiteral("Matrix Rain"),
         QStringLiteral("Cascading ASCII glyph columns sweep down to reveal the new frame.")},
        {1, QStringLiteral("digital_glitch"), QStringLiteral("Digital Glitch"),
         QStringLiteral("Horizontal cell-band jitter and chromatic ASCII slice corruption.")},
        {2, QStringLiteral("pixel_dissolve"), QStringLiteral("ASCII Pixel Dissolve"),
         QStringLiteral("Per-cell stochastic dissolve across the ASCII character grid.")},
        {3, QStringLiteral("horizontal_scanline"), QStringLiteral("Horizontal Scanline"),
         QStringLiteral("Top-to-bottom scanline sweep with glowing ASCII leading edge.")},
        {4, QStringLiteral("vertical_scanline"), QStringLiteral("Vertical Scanline"),
         QStringLiteral("Left-to-right vertical scanline sweep across character columns.")},
        {5, QStringLiteral("wave"), QStringLiteral("Wave"),
         QStringLiteral("Sinusoidal wave front rippling across ASCII cells.")},
        {6, QStringLiteral("radial_explosion"), QStringLiteral("Radial Explosion"),
         QStringLiteral("Cells burst outward from the center and reconstruct into the new frame.")},
        {7, QStringLiteral("random_replacement"), QStringLiteral("Random Character Replacement"),
         QStringLiteral("Intermediate glyph scrambling before locking into target characters.")},
        {8, QStringLiteral("mosaic_reveal"), QStringLiteral("Mosaic Reveal"),
         QStringLiteral("Coarse macro-cell blocks resolve progressively into fine ASCII cells.")},
        {9, QStringLiteral("particle_scatter"), QStringLiteral("Particle Scatter"),
         QStringLiteral("Cell blocks scatter along directional vectors and reassemble.")},
        {10, QStringLiteral("center_out"), QStringLiteral("Center-Out Reveal"),
         QStringLiteral("Rectangular iris expansion from the screen center outward.")},
        {11, QStringLiteral("circular_dissolve"), QStringLiteral("Circular Dissolve"),
         QStringLiteral("Aspect-corrected circular radial wipe with noisy ASCII edge.")},
        {12, QStringLiteral("fade_through_black"), QStringLiteral("Fade Through Black"),
         QStringLiteral("Old ASCII frame dims to pure black before emerging into the new frame.")},
        {13, QStringLiteral("horizontal_wave"), QStringLiteral("Horizontal Wave"),
         QStringLiteral("Horizontal shear waves sweep across rows with phase-shifted ASCII reveal.")},
        {14, QStringLiteral("vertical_wave"), QStringLiteral("Vertical Wave"),
         QStringLiteral("Vertical column waves undulate across the frame during reveal.")},
        {15, QStringLiteral("ripple"), QStringLiteral("Ripple"),
         QStringLiteral("Concentric water-like rings expand from the center to displace and reveal.")},
        {16, QStringLiteral("swirl"), QStringLiteral("Swirl"),
         QStringLiteral("Vortex twist pulls cells around the center before unwinding into the new frame.")},
        {17, QStringLiteral("diagonal_scanline"), QStringLiteral("Diagonal Scanline"),
         QStringLiteral("45-degree diagonal beam sweeps across the ASCII grid.")},
        {18, QStringLiteral("left_to_right"), QStringLiteral("Left-to-Right Reveal"),
         QStringLiteral("Crisp left-to-right curtain wipe with ASCII edge highlight.")},
        {19, QStringLiteral("right_to_left"), QStringLiteral("Right-to-Left Reveal"),
         QStringLiteral("Crisp right-to-left curtain wipe across the character grid.")},
        {20, QStringLiteral("top_to_bottom"), QStringLiteral("Top-to-Bottom Reveal"),
         QStringLiteral("Smooth top-down curtain reveal across ASCII rows.")},
        {21, QStringLiteral("bottom_to_top"), QStringLiteral("Bottom-to-Top Reveal"),
         QStringLiteral("Smooth bottom-up curtain reveal across ASCII rows.")},
        {22, QStringLiteral("zoom_reveal"), QStringLiteral("Zoom Reveal"),
         QStringLiteral("Old frame zooms outward while the new ASCII frame scales cleanly into place.")},
        {23, QStringLiteral("pixel_shatter"), QStringLiteral("Pixel Shatter"),
         QStringLiteral("Voronoi-like cell shards break apart with gravity drift to reveal the new frame.")},
    };
    refillAndShuffleBag();
}

void TransitionEngine::setSelectionMode(const QString &mode)
{
    const QString norm = mode.trimmed().toLower();
    const QString validMode = (norm == QLatin1String("random")
        || norm == QLatin1String("selected")
        || norm == QLatin1String("shuffle"))
        ? norm
        : QStringLiteral("shuffle");
    if (m_selectionMode != validMode) {
        m_selectionMode = validMode;
        emit configChanged();
    }
}

void TransitionEngine::setSelectedEffectId(int effectId)
{
    if (m_selectedEffectId != effectId) {
        m_selectedEffectId = effectId;
        emit configChanged();
    }
}

QString TransitionEngine::disabledEffectsCsv() const
{
    QList<int> sorted = m_disabledIds.values();
    std::sort(sorted.begin(), sorted.end());
    QStringList parts;
    parts.reserve(sorted.size());
    for (int id : sorted) {
        parts.append(QString::number(id));
    }
    return parts.join(QLatin1Char(','));
}

void TransitionEngine::setDisabledEffectsCsv(const QString &csv)
{
    QSet<int> next;
    const QStringList parts = csv.split(QLatin1Char(','), Qt::SkipEmptyParts);
    for (const QString &p : parts) {
        bool ok = false;
        const int id = p.trimmed().toInt(&ok);
        if (ok && hasEffect(id)) {
            next.insert(id);
        }
    }
    if (m_disabledIds != next) {
        m_disabledIds = next;
        refillAndShuffleBag();
        emit configChanged();
    }
}

void TransitionEngine::setRepeatPolicy(const QString &policy)
{
    const QString norm = policy.trimmed().toLower();
    const QString valid = (norm == QLatin1String("avoid_last_two")
        || norm == QLatin1String("allow")
        || norm == QLatin1String("avoid_previous"))
        ? norm
        : QStringLiteral("avoid_previous");
    if (m_repeatPolicy != valid) {
        m_repeatPolicy = valid;
        emit configChanged();
    }
}

void TransitionEngine::setDirectionMode(const QString &dir)
{
    const QString norm = dir.trimmed().toLower();
    const QString valid = (norm == QLatin1String("reverse")
        || norm == QLatin1String("random")
        || norm == QLatin1String("forward"))
        ? norm
        : QStringLiteral("forward");
    if (m_directionMode != valid) {
        m_directionMode = valid;
        emit configChanged();
    }
}

void TransitionEngine::setRestrictExpensive(bool restrictExp)
{
    if (m_restrictExpensive != restrictExp) {
        m_restrictExpensive = restrictExp;
        refillAndShuffleBag();
        emit configChanged();
    }
}

bool TransitionEngine::supportsDirection(int effectId) const
{
    // Directional/radial/wave/scanline/shatter effects support forward & reverse;
    // purely stochastic/dissolve/fade effects (2, 7, 8, 9, 12) do not.
    switch (effectId) {
    case 2:
    case 7:
    case 8:
    case 9:
    case 12:
        return false;
    default:
        return hasEffect(effectId);
    }
}

bool TransitionEngine::isExpensiveEffect(int effectId) const
{
    // Multi-tap distortion / shatter / ripple / swirl / zoom / glitch effects
    switch (effectId) {
    case 1:
    case 6:
    case 9:
    case 15:
    case 16:
    case 22:
    case 23:
        return true;
    default:
        return false;
    }
}

bool TransitionEngine::resolveReverseForEffect(int effectId)
{
    if (!supportsDirection(effectId)) {
        return false;
    }
    if (m_directionMode == QLatin1String("reverse")) {
        return true;
    }
    if (m_directionMode == QLatin1String("random")) {
        std::uniform_int_distribution<int> coin(0, 1);
        return coin(m_rng) == 1;
    }
    return false;
}

QVariantMap TransitionEngine::defaultTransitionSettings() const
{
    return {
        {QStringLiteral("TransitionsEnabled"), true},
        {QStringLiteral("TransitionDurationMs"), 1500},
        {QStringLiteral("TransitionMode"), QStringLiteral("shuffle")},
        {QStringLiteral("TransitionSelectedId"), 0},
        {QStringLiteral("TransitionIntensity"), 1.0},
        {QStringLiteral("TransitionEasing"), QStringLiteral("InOutCubic")},
        {QStringLiteral("TransitionQuality"), 1},
        {QStringLiteral("TransitionDisabledIds"), QString()},
        {QStringLiteral("TransitionOnStartup"), true},
        {QStringLiteral("TransitionOnManual"), true},
        {QStringLiteral("TransitionRepeatPolicy"), QStringLiteral("avoid_previous")},
        {QStringLiteral("TransitionDirection"), QStringLiteral("forward")},
        {QStringLiteral("TransitionDelayMs"), 0},
        {QStringLiteral("TransitionSpeed"), 1.0},
        {QStringLiteral("TransitionStrength"), 1.0},
        {QStringLiteral("TransitionBackgroundFade"), 0.0},
        {QStringLiteral("TransitionEdgeSoftness"), 0.5},
        {QStringLiteral("TransitionNoiseIntensity"), 1.0},
        {QStringLiteral("TransitionDistortion"), 1.0},
        {QStringLiteral("TransitionZoomIntensity"), 1.0},
        {QStringLiteral("TransitionMovementIntensity"), 1.0},
        {QStringLiteral("TransitionColorBlend"), 1.0},
        {QStringLiteral("TransitionParticleDensity"), 1.0},
        {QStringLiteral("TransitionWaveFrequency"), 1.0},
        {QStringLiteral("TransitionQualityMode"), QStringLiteral("manual")},
        {QStringLiteral("TransitionRestrictExpensive"), false},
        {QStringLiteral("TransitionActivePreset"), QStringLiteral("Cinematic")},
    };
}

QVariantList TransitionEngine::builtInPresetNames() const
{
    return {
        QStringLiteral("Cinematic"),
        QStringLiteral("Minimal"),
        QStringLiteral("Smooth"),
        QStringLiteral("Dynamic"),
        QStringLiteral("Performance"),
    };
}

bool TransitionEngine::isBuiltInPreset(const QString &name) const
{
    const QString trimmed = name.trimmed();
    for (const QVariant &v : builtInPresetNames()) {
        if (v.toString().compare(trimmed, Qt::CaseInsensitive) == 0) {
            return true;
        }
    }
    return false;
}

QVariantMap TransitionEngine::builtInPresetConfig(const QString &name) const
{
    QVariantMap m = defaultTransitionSettings();
    const QString key = name.trimmed();
    if (key == QLatin1String("Cinematic")) {
        m[QStringLiteral("TransitionDurationMs")] = 1600;
        m[QStringLiteral("TransitionMode")] = QStringLiteral("shuffle");
        m[QStringLiteral("TransitionIntensity")] = 1.15;
        m[QStringLiteral("TransitionEasing")] = QStringLiteral("InOutCubic");
        m[QStringLiteral("TransitionQuality")] = 2;
        m[QStringLiteral("TransitionBackgroundFade")] = 0.2;
        m[QStringLiteral("TransitionEdgeSoftness")] = 0.65;
        m[QStringLiteral("TransitionColorBlend")] = 1.0;
        m[QStringLiteral("TransitionActivePreset")] = QStringLiteral("Cinematic");
    } else if (key == QLatin1String("Minimal")) {
        m[QStringLiteral("TransitionDurationMs")] = 850;
        m[QStringLiteral("TransitionMode")] = QStringLiteral("selected");
        m[QStringLiteral("TransitionSelectedId")] = 12;
        m[QStringLiteral("TransitionIntensity")] = 0.7;
        m[QStringLiteral("TransitionEasing")] = QStringLiteral("InOutSine");
        m[QStringLiteral("TransitionQuality")] = 1;
        m[QStringLiteral("TransitionDistortion")] = 0.35;
        m[QStringLiteral("TransitionNoiseIntensity")] = 0.35;
        m[QStringLiteral("TransitionBackgroundFade")] = 0.35;
        m[QStringLiteral("TransitionActivePreset")] = QStringLiteral("Minimal");
    } else if (key == QLatin1String("Smooth")) {
        m[QStringLiteral("TransitionDurationMs")] = 1400;
        m[QStringLiteral("TransitionMode")] = QStringLiteral("shuffle");
        m[QStringLiteral("TransitionIntensity")] = 0.9;
        m[QStringLiteral("TransitionEasing")] = QStringLiteral("InOutSine");
        m[QStringLiteral("TransitionEdgeSoftness")] = 0.85;
        m[QStringLiteral("TransitionDistortion")] = 0.6;
        m[QStringLiteral("TransitionActivePreset")] = QStringLiteral("Smooth");
    } else if (key == QLatin1String("Dynamic")) {
        m[QStringLiteral("TransitionDurationMs")] = 1250;
        m[QStringLiteral("TransitionMode")] = QStringLiteral("random");
        m[QStringLiteral("TransitionIntensity")] = 1.55;
        m[QStringLiteral("TransitionEasing")] = QStringLiteral("OutBack");
        m[QStringLiteral("TransitionSpeed")] = 1.25;
        m[QStringLiteral("TransitionDistortion")] = 1.5;
        m[QStringLiteral("TransitionMovementIntensity")] = 1.45;
        m[QStringLiteral("TransitionZoomIntensity")] = 1.4;
        m[QStringLiteral("TransitionDirection")] = QStringLiteral("random");
        m[QStringLiteral("TransitionActivePreset")] = QStringLiteral("Dynamic");
    } else if (key == QLatin1String("Performance")) {
        m[QStringLiteral("TransitionDurationMs")] = 750;
        m[QStringLiteral("TransitionMode")] = QStringLiteral("shuffle");
        m[QStringLiteral("TransitionIntensity")] = 0.85;
        m[QStringLiteral("TransitionEasing")] = QStringLiteral("Linear");
        m[QStringLiteral("TransitionQuality")] = 0;
        m[QStringLiteral("TransitionQualityMode")] = QStringLiteral("manual");
        m[QStringLiteral("TransitionRestrictExpensive")] = true;
        m[QStringLiteral("TransitionParticleDensity")] = 0.65;
        m[QStringLiteral("TransitionActivePreset")] = QStringLiteral("Performance");
    } else {
        return {};
    }
    return m;
}

QString TransitionEngine::customPresetsJson() const
{
    const QJsonDocument doc(QJsonObject::fromVariantMap(m_customPresets));
    return QString::fromUtf8(doc.toJson(QJsonDocument::Compact));
}

void TransitionEngine::setCustomPresetsJson(const QString &json)
{
    const QJsonDocument doc = QJsonDocument::fromJson(json.toUtf8());
    QVariantMap next;
    if (doc.isObject()) {
        const QVariantMap raw = doc.object().toVariantMap();
        for (auto it = raw.constBegin(); it != raw.constEnd(); ++it) {
            const QString name = it.key().trimmed();
            if (!name.isEmpty() && !isBuiltInPreset(name) && it.value().typeId() == QMetaType::QVariantMap) {
                next.insert(name, it.value().toMap());
            }
        }
    }
    if (m_customPresets != next) {
        m_customPresets = next;
        emit presetsChanged();
    }
}

QVariantList TransitionEngine::customPresetNames() const
{
    QStringList names = m_customPresets.keys();
    names.sort(Qt::CaseInsensitive);
    QVariantList out;
    out.reserve(names.size());
    for (const QString &n : names) {
        out.append(n);
    }
    return out;
}

QVariantMap TransitionEngine::customPresetConfig(const QString &name) const
{
    return m_customPresets.value(name.trimmed()).toMap();
}

bool TransitionEngine::saveCustomPreset(const QString &name, const QVariantMap &settings)
{
    const QString trimmed = name.trimmed();
    if (trimmed.isEmpty() || isBuiltInPreset(trimmed) || settings.isEmpty()) {
        return false;
    }
    QVariantMap stored = settings;
    stored[QStringLiteral("TransitionActivePreset")] = trimmed;
    m_customPresets.insert(trimmed, stored);
    emit presetsChanged();
    return true;
}

bool TransitionEngine::renameCustomPreset(const QString &oldName, const QString &newName)
{
    const QString oldT = oldName.trimmed();
    const QString newT = newName.trimmed();
    if (oldT.isEmpty() || newT.isEmpty() || isBuiltInPreset(oldT) || isBuiltInPreset(newT)) {
        return false;
    }
    if (!m_customPresets.contains(oldT) || (oldT != newT && m_customPresets.contains(newT))) {
        return false;
    }
    QVariantMap cfg = m_customPresets.take(oldT).toMap();
    cfg[QStringLiteral("TransitionActivePreset")] = newT;
    m_customPresets.insert(newT, cfg);
    emit presetsChanged();
    return true;
}

bool TransitionEngine::deleteCustomPreset(const QString &name)
{
    const QString trimmed = name.trimmed();
    if (trimmed.isEmpty() || isBuiltInPreset(trimmed)) {
        return false;
    }
    if (m_customPresets.remove(trimmed) > 0) {
        emit presetsChanged();
        return true;
    }
    return false;
}

QVariantList TransitionEngine::availableEffects() const
{
    QVariantList out;
    out.reserve(m_effects.size());
    for (const EffectInfo &e : m_effects) {
        QVariantMap m;
        m.insert(QStringLiteral("id"), e.id);
        m.insert(QStringLiteral("key"), e.key);
        m.insert(QStringLiteral("name"), e.name);
        m.insert(QStringLiteral("description"), e.description);
        m.insert(QStringLiteral("enabled"), !m_disabledIds.contains(e.id));
        m.insert(QStringLiteral("supportsDirection"), supportsDirection(e.id));
        m.insert(QStringLiteral("expensive"), isExpensiveEffect(e.id));
        out.append(m);
    }
    return out;
}

QVariantMap TransitionEngine::effectInfo(int effectId) const
{
    for (const EffectInfo &e : m_effects) {
        if (e.id == effectId) {
            return {
                {QStringLiteral("id"), e.id},
                {QStringLiteral("key"), e.key},
                {QStringLiteral("name"), e.name},
                {QStringLiteral("description"), e.description},
                {QStringLiteral("enabled"), !m_disabledIds.contains(e.id)},
                {QStringLiteral("valid"), true},
            };
        }
    }
    return {{QStringLiteral("valid"), false}};
}

bool TransitionEngine::hasEffect(int effectId) const
{
    for (const EffectInfo &e : m_effects) {
        if (e.id == effectId) {
            return true;
        }
    }
    return false;
}

bool TransitionEngine::isEffectEnabled(int effectId) const
{
    return hasEffect(effectId) && !m_disabledIds.contains(effectId);
}

void TransitionEngine::setEffectEnabled(int effectId, bool enabled)
{
    if (!hasEffect(effectId)) {
        return;
    }
    const bool changed = enabled ? (m_disabledIds.remove(effectId)) : (!m_disabledIds.contains(effectId) && (m_disabledIds.insert(effectId), true));
    if (changed) {
        refillAndShuffleBag();
        emit configChanged();
    }
}

QVariantList TransitionEngine::enabledEffectIds() const
{
    QVariantList out;
    for (int id : computeEnabledIds()) {
        out.append(id);
    }
    return out;
}

QList<int> TransitionEngine::computeEnabledIds() const
{
    QList<int> ids;
    ids.reserve(m_effects.size());
    for (const EffectInfo &e : m_effects) {
        if (!m_disabledIds.contains(e.id) && (!m_restrictExpensive || !isExpensiveEffect(e.id))) {
            ids.append(e.id);
        }
    }
    if (ids.isEmpty() && m_restrictExpensive) {
        for (const EffectInfo &e : m_effects) {
            if (!m_disabledIds.contains(e.id)) {
                ids.append(e.id);
            }
        }
    }
    return ids;
}

void TransitionEngine::recordHistory(int id)
{
    if (id < 0) {
        return;
    }
    m_history.prepend(id);
    while (m_history.size() > 2) {
        m_history.removeLast();
    }
}

bool TransitionEngine::isRecentRepeat(int id, int enabledCount) const
{
    if (m_repeatPolicy == QLatin1String("allow") || enabledCount <= 1) {
        return false;
    }
    if (!m_history.isEmpty() && m_history.at(0) == id) {
        return true;
    }
    if (m_repeatPolicy == QLatin1String("avoid_last_two") && enabledCount >= 3 && m_history.size() >= 2 && m_history.at(1) == id) {
        return true;
    }
    return false;
}

void TransitionEngine::refillAndShuffleBag()
{
    m_bag = computeEnabledIds();
    if (m_bag.size() > 1) {
        std::shuffle(m_bag.begin(), m_bag.end(), m_rng);
        // Avoid immediate repeat across reshuffle boundary (back() is popped next)
        if (isRecentRepeat(m_bag.back(), m_bag.size())) {
            for (int i = 0; i < m_bag.size() - 1; ++i) {
                if (!isRecentRepeat(m_bag.at(i), m_bag.size())) {
                    std::swap(m_bag[i], m_bag.back());
                    break;
                }
            }
        }
    }
}

int TransitionEngine::pickShuffle()
{
    if (m_bag.isEmpty()) {
        refillAndShuffleBag();
    }
    const QList<int> enabled = computeEnabledIds();
    while (!m_bag.isEmpty() && !enabled.contains(m_bag.back())) {
        m_bag.removeLast();
    }
    if (m_bag.isEmpty()) {
        refillAndShuffleBag();
    }
    if (m_bag.isEmpty()) {
        return -1;
    }
    return m_bag.takeLast();
}

int TransitionEngine::pickRandom()
{
    const QList<int> enabled = computeEnabledIds();
    if (enabled.isEmpty()) {
        return -1;
    }
    if (enabled.size() == 1) {
        return enabled.first();
    }
    std::uniform_int_distribution<int> dist(0, enabled.size() - 1);
    int chosen = enabled.at(dist(m_rng));
    if (isRecentRepeat(chosen, enabled.size())) {
        for (int candidate : enabled) {
            if (!isRecentRepeat(candidate, enabled.size())) {
                chosen = candidate;
                break;
            }
        }
    }
    return chosen;
}

int TransitionEngine::pickSelected()
{
    const QList<int> enabled = computeEnabledIds();
    if (enabled.contains(m_selectedEffectId)) {
        return m_selectedEffectId;
    }
    return enabled.isEmpty() ? -1 : enabled.first();
}

int TransitionEngine::nextTransition()
{
    if (m_effects.isEmpty()) {
        m_lastId = -1;
        m_lastName.clear();
        return -1;
    }

    int chosen = -1;
    if (m_selectionMode == QLatin1String("selected")) {
        chosen = pickSelected();
    } else if (m_selectionMode == QLatin1String("random")) {
        chosen = pickRandom();
    } else {
        chosen = pickShuffle();
    }

    if (chosen < 0) {
        m_lastId = -1;
        m_lastName.clear();
        return -1;
    }

    m_lastId = chosen;
    recordHistory(chosen);
    m_lastName = effectInfo(chosen).value(QStringLiteral("name")).toString();
    emit transitionSelected(m_lastId, m_lastName);
    return chosen;
}

void TransitionEngine::setEffectsForTesting(const QList<EffectInfo> &effects)
{
    m_effects = effects;
    m_disabledIds.clear();
    m_history.clear();
    m_lastId = -1;
    m_lastName.clear();
    refillAndShuffleBag();
    emit effectsChanged();
}

void TransitionEngine::reseedForTesting(unsigned int seed)
{
    m_rng.seed(seed);
    refillAndShuffleBag();
}
