#pragma once

#include <QList>
#include <QObject>
#include <QSet>
#include <QString>
#include <QVariantList>
#include <QVariantMap>
#include <QtQml/qqmlregistration.h>

#include <random>

class TransitionEngine : public QObject
{
    Q_OBJECT
    QML_ELEMENT

    Q_PROPERTY(int effectCount READ effectCount NOTIFY effectsChanged)
    Q_PROPERTY(int lastEffectId READ lastEffectId NOTIFY transitionSelected)
    Q_PROPERTY(QString lastEffectName READ lastEffectName NOTIFY transitionSelected)
    Q_PROPERTY(QString selectionMode READ selectionMode WRITE setSelectionMode NOTIFY configChanged)
    Q_PROPERTY(int selectedEffectId READ selectedEffectId WRITE setSelectedEffectId NOTIFY configChanged)
    Q_PROPERTY(QString disabledEffectsCsv READ disabledEffectsCsv WRITE setDisabledEffectsCsv NOTIFY configChanged)
    Q_PROPERTY(QString repeatPolicy READ repeatPolicy WRITE setRepeatPolicy NOTIFY configChanged)
    Q_PROPERTY(QString directionMode READ directionMode WRITE setDirectionMode NOTIFY configChanged)
    Q_PROPERTY(bool restrictExpensive READ restrictExpensive WRITE setRestrictExpensive NOTIFY configChanged)
    Q_PROPERTY(QString customPresetsJson READ customPresetsJson WRITE setCustomPresetsJson NOTIFY presetsChanged)

public:
    struct EffectInfo {
        int id = -1;
        QString key;
        QString name;
        QString description;
    };

    explicit TransitionEngine(QObject *parent = nullptr);

    int effectCount() const { return m_effects.size(); }
    int lastEffectId() const { return m_lastId; }
    QString lastEffectName() const { return m_lastName; }

    QString selectionMode() const { return m_selectionMode; }
    void setSelectionMode(const QString &mode);

    int selectedEffectId() const { return m_selectedEffectId; }
    void setSelectedEffectId(int effectId);

    QString disabledEffectsCsv() const;
    void setDisabledEffectsCsv(const QString &csv);

    QString repeatPolicy() const { return m_repeatPolicy; }
    void setRepeatPolicy(const QString &policy);

    QString directionMode() const { return m_directionMode; }
    void setDirectionMode(const QString &dir);

    bool restrictExpensive() const { return m_restrictExpensive; }
    void setRestrictExpensive(bool restrictExp);

    QString customPresetsJson() const;
    void setCustomPresetsJson(const QString &json);

    Q_INVOKABLE QVariantList availableEffects() const;
    Q_INVOKABLE QVariantMap effectInfo(int effectId) const;
    Q_INVOKABLE bool hasEffect(int effectId) const;
    Q_INVOKABLE bool isEffectEnabled(int effectId) const;
    Q_INVOKABLE void setEffectEnabled(int effectId, bool enabled);
    Q_INVOKABLE QVariantList enabledEffectIds() const;
    Q_INVOKABLE bool supportsDirection(int effectId) const;
    Q_INVOKABLE bool isExpensiveEffect(int effectId) const;
    Q_INVOKABLE bool resolveReverseForEffect(int effectId);

    Q_INVOKABLE QVariantList builtInPresetNames() const;
    Q_INVOKABLE QVariantMap builtInPresetConfig(const QString &name) const;
    Q_INVOKABLE bool isBuiltInPreset(const QString &name) const;
    Q_INVOKABLE QVariantList customPresetNames() const;
    Q_INVOKABLE QVariantMap customPresetConfig(const QString &name) const;
    Q_INVOKABLE bool saveCustomPreset(const QString &name, const QVariantMap &settings);
    Q_INVOKABLE bool renameCustomPreset(const QString &oldName, const QString &newName);
    Q_INVOKABLE bool deleteCustomPreset(const QString &name);
    Q_INVOKABLE QVariantMap defaultTransitionSettings() const;

    // Selects the next transition according to selectionMode ("shuffle", "random", "selected").
    // Returns -1 if no enabled effects are available.
    Q_INVOKABLE int nextTransition();

    // Resets and optionally overrides the registered effect list (useful for testing).
    void setEffectsForTesting(const QList<EffectInfo> &effects);
    void reseedForTesting(unsigned int seed);

signals:
    void effectsChanged();
    void configChanged();
    void presetsChanged();
    void transitionSelected(int effectId, const QString &effectName);

private:
    QList<int> computeEnabledIds() const;
    void refillAndShuffleBag();
    int pickRandom();
    int pickShuffle();
    int pickSelected();
    void recordHistory(int id);
    bool isRecentRepeat(int id, int enabledCount) const;

    QList<EffectInfo> m_effects;
    QList<int> m_bag;
    QList<int> m_history;
    QSet<int> m_disabledIds;
    QString m_selectionMode = QStringLiteral("shuffle");
    int m_selectedEffectId = 0;
    QString m_repeatPolicy = QStringLiteral("avoid_previous");
    QString m_directionMode = QStringLiteral("forward");
    bool m_restrictExpensive = false;
    QVariantMap m_customPresets;
    int m_lastId = -1;
    QString m_lastName;
    std::mt19937 m_rng;
};
