#include "ConfigStore.h"
#include "TransitionEngine.h"

#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QSet>
#include <QTemporaryDir>

#include <cstdio>

#define CHECK(cond, msg) \
    do { \
        if (!(cond)) { \
            std::fprintf(stderr, "[ascii-transition-test] FAIL: %s\n", (msg)); \
            return 1; \
        } \
    } while (false)

int main(int argc, char **argv)
{
    QTemporaryDir tempDir;
    CHECK(tempDir.isValid(), "Temporary directory must be valid");
    qputenv("XDG_CONFIG_HOME", (tempDir.path() + QStringLiteral("/xdg")).toUtf8());
    qputenv("HOME", (tempDir.path() + QStringLiteral("/home")).toUtf8());

    QCoreApplication app(argc, argv);

    // 1. Default 24-effect library & metadata
    TransitionEngine engine;
    CHECK(engine.effectCount() == 24, "TransitionEngine must register 24 distinct transition effects");
    const QVariantList list = engine.availableEffects();
    CHECK(list.size() == 24, "availableEffects() must return 24 entries");
    QSet<QString> keys;
    QSet<QString> names;
    for (int i = 0; i < 24; ++i) {
        CHECK(engine.hasEffect(i), "All effect IDs 0..23 must be present");
        const QVariantMap info = engine.effectInfo(i);
        CHECK(info.value(QStringLiteral("valid")).toBool(), "Effect info must be valid");
        const QString key = info.value(QStringLiteral("key")).toString();
        const QString name = info.value(QStringLiteral("name")).toString();
        CHECK(!key.isEmpty() && !name.isEmpty(), "Effect key and name must be non-empty");
        CHECK(!keys.contains(key) && !names.contains(name), "Effect keys and names must be unique");
        keys.insert(key);
        names.insert(name);
    }
    CHECK(!engine.hasEffect(999), "Unknown effect ID must return hasEffect=false");
    CHECK(!engine.effectInfo(999).value(QStringLiteral("valid")).toBool(), "Unknown effect info must be invalid");

    // 2. Shuffle mode: all 24 effects once per cycle, no boundary repeat
    engine.setSelectionMode(QStringLiteral("shuffle"));
    engine.reseedForTesting(42);
    int prevAcrossCycle = -1;
    for (int cycle = 0; cycle < 3; ++cycle) {
        QSet<int> seen;
        for (int i = 0; i < 24; ++i) {
            const int chosen = engine.nextTransition();
            CHECK(chosen >= 0 && chosen < 24, "Chosen transition ID must be in [0, 23]");
            CHECK(!seen.contains(chosen), "Shuffle mode must not repeat before all 24 effects are used");
            if (i == 0 && prevAcrossCycle >= 0) {
                CHECK(chosen != prevAcrossCycle, "Shuffle mode must not repeat immediately across reshuffle");
            }
            seen.insert(chosen);
            prevAcrossCycle = chosen;
        }
        CHECK(seen.size() == 24, "Full shuffle cycle must cover all 24 transitions");
    }

    // 3. Selected Effect mode: test every single one of the 24 effects individually
    engine.setSelectionMode(QStringLiteral("selected"));
    for (int i = 0; i < 24; ++i) {
        engine.setSelectedEffectId(i);
        CHECK(engine.nextTransition() == i, "Selected mode must return the chosen effect ID");
    }

    // 4. Random mode: no immediate repeat when >1 enabled
    engine.setSelectionMode(QStringLiteral("random"));
    int lastRand = -1;
    for (int i = 0; i < 40; ++i) {
        const int chosen = engine.nextTransition();
        CHECK(chosen >= 0 && chosen < 24, "Random mode must return valid effect ID");
        if (lastRand >= 0) {
            CHECK(chosen != lastRand, "Random mode must avoid immediate repetition");
        }
        lastRand = chosen;
    }

    // 5. Disabled effects excluded from Random and Shuffle
    engine.setDisabledEffectsCsv(QStringLiteral("0,1,2,3,4,5"));
    CHECK(engine.enabledEffectIds().size() == 18, "18 effects must remain enabled");
    engine.setSelectionMode(QStringLiteral("shuffle"));
    for (int i = 0; i < 18; ++i) {
        const int chosen = engine.nextTransition();
        CHECK(chosen >= 6 && chosen < 24, "Shuffle mode must skip disabled effects");
    }
    engine.setSelectionMode(QStringLiteral("random"));
    for (int i = 0; i < 25; ++i) {
        const int chosen = engine.nextTransition();
        CHECK(chosen >= 6 && chosen < 24, "Random mode must skip disabled effects");
    }

    // Selected mode with a disabled effect must fall back to an enabled effect
    engine.setSelectionMode(QStringLiteral("selected"));
    engine.setSelectedEffectId(2);
    const int selectedFallback = engine.nextTransition();
    CHECK(selectedFallback >= 6 && selectedFallback < 24,
          "Selected mode must fall back to an enabled effect when selectedEffectId is disabled");

    // 5b. Repeat policy: avoid_last_two vs allow
    engine.setDisabledEffectsCsv(QString());
    engine.setSelectionMode(QStringLiteral("random"));
    engine.setRepeatPolicy(QStringLiteral("avoid_last_two"));
    int p1 = -1, p2 = -1;
    for (int i = 0; i < 30; ++i) {
        const int chosen = engine.nextTransition();
        if (p1 >= 0) CHECK(chosen != p1, "avoid_last_two must not repeat immediately");
        if (p2 >= 0) CHECK(chosen != p2, "avoid_last_two must not repeat last two effects");
        p2 = p1;
        p1 = chosen;
    }
    engine.setRepeatPolicy(QStringLiteral("avoid_previous"));

    // 5c. Direction compatibility & resolution
    CHECK(engine.supportsDirection(18), "Left-to-Right Reveal must support direction");
    CHECK(!engine.supportsDirection(12), "Fade Through Black must not support direction");
    engine.setDirectionMode(QStringLiteral("reverse"));
    CHECK(engine.resolveReverseForEffect(18), "Reverse direction must resolve true for directional effect");
    CHECK(!engine.resolveReverseForEffect(12), "Reverse direction must resolve false for non-directional effect");
    engine.setDirectionMode(QStringLiteral("forward"));
    CHECK(!engine.resolveReverseForEffect(18), "Forward direction must resolve false");

    // 5d. Restrict expensive effects
    engine.setRestrictExpensive(true);
    engine.setSelectionMode(QStringLiteral("shuffle"));
    for (int i = 0; i < 20; ++i) {
        const int chosen = engine.nextTransition();
        CHECK(!engine.isExpensiveEffect(chosen), "restrictExpensive must exclude expensive effects");
    }
    engine.setRestrictExpensive(false);

    // 5e. Built-in and custom presets
    CHECK(engine.builtInPresetNames().size() == 5, "Must expose 5 built-in presets");
    CHECK(engine.isBuiltInPreset(QStringLiteral("Cinematic")), "Cinematic must be a built-in preset");
    CHECK(!engine.builtInPresetConfig(QStringLiteral("Performance")).isEmpty(), "Performance preset config must be valid");
    CHECK(!engine.saveCustomPreset(QStringLiteral("Cinematic"), {{QStringLiteral("TransitionDurationMs"), 900}}),
          "Must reject overwriting built-in preset");
    CHECK(!engine.saveCustomPreset(QStringLiteral("   "), {{QStringLiteral("TransitionDurationMs"), 900}}),
          "Must reject empty custom preset name");
    CHECK(engine.saveCustomPreset(QStringLiteral("MyAnime"), {{QStringLiteral("TransitionDurationMs"), 1100}, {QStringLiteral("TransitionStrength"), 1.4}}),
          "Saving valid custom preset must succeed");
    CHECK(engine.renameCustomPreset(QStringLiteral("MyAnime"), QStringLiteral("AnimeFast")),
          "Renaming custom preset must succeed");
    CHECK(!engine.renameCustomPreset(QStringLiteral("AnimeFast"), QStringLiteral("Cinematic")),
          "Renaming onto built-in preset must fail");
    CHECK(engine.customPresetConfig(QStringLiteral("AnimeFast")).value(QStringLiteral("TransitionDurationMs")).toInt() == 1100,
          "Renamed custom preset must retain settings");
    CHECK(!engine.deleteCustomPreset(QStringLiteral("Cinematic")), "Must reject deleting built-in preset");
    const QString presetsJson = engine.customPresetsJson();
    TransitionEngine engineReloaded;
    engineReloaded.setCustomPresetsJson(presetsJson);
    CHECK(engineReloaded.customPresetNames().contains(QStringLiteral("AnimeFast")),
          "Custom presets must round-trip through customPresetsJson");
    CHECK(engineReloaded.deleteCustomPreset(QStringLiteral("AnimeFast")), "Deleting custom preset must succeed");

    // Disable all effects -> safe -1 return
    for (int i = 0; i < 24; ++i) {
        engine.setEffectEnabled(i, false);
    }
    CHECK(engine.nextTransition() == -1, "All-disabled engine must return -1 safely");

    // 6. Single-effect and empty-effect edge cases
    TransitionEngine single;
    single.setEffectsForTesting({
        {0, QStringLiteral("only"), QStringLiteral("Only Effect"), QStringLiteral("Single effect")},
    });
    CHECK(single.effectCount() == 1 && single.nextTransition() == 0, "Single-effect engine must return ID 0");

    TransitionEngine empty;
    empty.setEffectsForTesting({});
    CHECK(empty.effectCount() == 0 && empty.nextTransition() == -1, "Empty engine must return -1 safely");

    // 7. Old config migration + new transition settings persistence
    ConfigStore store;
    const QString cfgPath = store.filePath();
    QDir().mkpath(QFileInfo(cfgPath).absolutePath());
    QFile oldCfg(cfgPath);
    CHECK(oldCfg.open(QIODevice::WriteOnly | QIODevice::Truncate), "Write legacy config.json");
    oldCfg.write(R"({"VideoPath": "/tmp/legacy.mp4", "CharSize": 10})");
    oldCfg.close();

    const QVariantMap migrated = store.load();
    CHECK(migrated.value(QStringLiteral("TransitionsEnabled")).toBool() == true, "Legacy config must default TransitionsEnabled=true");
    CHECK(migrated.value(QStringLiteral("TransitionDurationMs")).toInt() == 1500, "Legacy config must default TransitionDurationMs=1500");
    CHECK(migrated.value(QStringLiteral("TransitionMode")).toString() == QLatin1String("shuffle"), "Legacy config must default TransitionMode=shuffle");
    CHECK(migrated.value(QStringLiteral("TransitionIntensity")).toDouble() == 1.0, "Legacy config must default TransitionIntensity=1.0");
    CHECK(migrated.value(QStringLiteral("TransitionEasing")).toString() == QLatin1String("InOutCubic"), "Legacy config must default TransitionEasing=InOutCubic");
    CHECK(migrated.value(QStringLiteral("TransitionQuality")).toInt() == 1, "Legacy config must default TransitionQuality=1");

    CHECK(store.save({
        {QStringLiteral("TransitionsEnabled"), false},
        {QStringLiteral("TransitionDurationMs"), 2400},
        {QStringLiteral("TransitionMode"), QStringLiteral("random")},
        {QStringLiteral("TransitionSelectedId"), 17},
        {QStringLiteral("TransitionIntensity"), 1.6},
        {QStringLiteral("TransitionEasing"), QStringLiteral("OutBack")},
        {QStringLiteral("TransitionQuality"), 2},
        {QStringLiteral("TransitionDisabledIds"), QStringLiteral("2,5")},
    }), "Saving all transition settings must succeed");

    ConfigStore reloaded;
    const QVariantMap r = reloaded.load();
    CHECK(r.value(QStringLiteral("TransitionsEnabled")).toBool() == false, "TransitionsEnabled=false must persist");
    CHECK(r.value(QStringLiteral("TransitionDurationMs")).toInt() == 2400, "TransitionDurationMs=2400 must persist");
    CHECK(r.value(QStringLiteral("TransitionMode")).toString() == QLatin1String("random"), "TransitionMode=random must persist");
    CHECK(r.value(QStringLiteral("TransitionSelectedId")).toInt() == 17, "TransitionSelectedId=17 must persist");
    CHECK(qFuzzyCompare(r.value(QStringLiteral("TransitionIntensity")).toDouble(), 1.6), "TransitionIntensity=1.6 must persist");
    CHECK(r.value(QStringLiteral("TransitionEasing")).toString() == QLatin1String("OutBack"), "TransitionEasing=OutBack must persist");
    CHECK(r.value(QStringLiteral("TransitionQuality")).toInt() == 2, "TransitionQuality=2 must persist");
    CHECK(r.value(QStringLiteral("TransitionDisabledIds")).toString() == QLatin1String("2,5"), "TransitionDisabledIds must persist");

    // 8. Validate clamping and invalid enum fallback for new transition settings
    CHECK(store.save({
        {QStringLiteral("TransitionDelayMs"), 99999},
        {QStringLiteral("TransitionSpeed"), 10.0},
        {QStringLiteral("TransitionStrength"), -5.0},
        {QStringLiteral("TransitionBackgroundFade"), 4.0},
        {QStringLiteral("TransitionRepeatPolicy"), QStringLiteral("bogus_policy")},
        {QStringLiteral("TransitionDirection"), QStringLiteral("sideways")},
        {QStringLiteral("TransitionQualityMode"), QStringLiteral("ultra_invalid")},
        {QStringLiteral("TransitionEasing"), QStringLiteral("UnknownEase")},
    }), "Saving out-of-range/invalid transition settings must sanitize safely");
    const QVariantMap clamped = store.load();
    CHECK(clamped.value(QStringLiteral("TransitionDelayMs")).toInt() == 1500, "TransitionDelayMs must clamp to 1500");
    CHECK(qFuzzyCompare(clamped.value(QStringLiteral("TransitionSpeed")).toDouble(), 2.0), "TransitionSpeed must clamp to 2.0");
    CHECK(qFuzzyCompare(clamped.value(QStringLiteral("TransitionStrength")).toDouble(), 0.25), "TransitionStrength must clamp to 0.25");
    CHECK(qFuzzyCompare(clamped.value(QStringLiteral("TransitionBackgroundFade")).toDouble(), 1.0), "TransitionBackgroundFade must clamp to 1.0");
    CHECK(clamped.value(QStringLiteral("TransitionRepeatPolicy")).toString() == QLatin1String("avoid_previous"), "Invalid repeat policy must fall back");
    CHECK(clamped.value(QStringLiteral("TransitionDirection")).toString() == QLatin1String("forward"), "Invalid direction must fall back");
    CHECK(clamped.value(QStringLiteral("TransitionQualityMode")).toString() == QLatin1String("manual"), "Invalid quality mode must fall back");
    CHECK(clamped.value(QStringLiteral("TransitionEasing")).toString() == QLatin1String("InOutCubic"), "Invalid easing must fall back");

    // 9. Legacy Luffy VideoPath migration vs custom VideoPath preservation in ConfigStore
    CHECK(store.save({
        {QStringLiteral("VideoPath"), QStringLiteral("/home/user/.local/share/ascii-wallpaper/luffy-h264.mp4")},
        {QStringLiteral("CharSize"), 11},
    }), "Saving legacy Luffy VideoPath must succeed");
    const QVariantMap migratedVideo = store.load();
    CHECK(!migratedVideo.value(QStringLiteral("VideoPath")).toString().contains(QLatin1String("luffy-h264.mp4")),
          "Legacy luffy-h264.mp4 VideoPath must migrate away from Luffy");
    CHECK(migratedVideo.value(QStringLiteral("CharSize")).toInt() == 11,
          "Legacy migration must preserve existing visual settings");

    CHECK(store.save({
        {QStringLiteral("VideoPath"), QStringLiteral("/tmp/custom-user-video.mp4")},
    }), "Saving custom VideoPath must succeed");
    CHECK(store.load().value(QStringLiteral("VideoPath")).toString() == QLatin1String("/tmp/custom-user-video.mp4"),
          "Custom VideoPath must be preserved untouched");

    std::printf("[ascii-transition-test] PASS: 24 effects, shuffle/random/selected modes, disabled effects, legacy migration, and ConfigStore persistence verified\n");
    return 0;
}
