#include "PrimarySurfaceCoordinator.h"

#include <QObject>
#include <QPointer>

#include <cstdio>

namespace {

struct FakeScreen
{
    const char *name;
};

class FakeSurface : public QObject
{
public:
    explicit FakeSurface(const char *label, QObject *parent = nullptr)
        : QObject(parent)
        , m_label(label)
    {
    }

    const char *m_label = "";
    bool primarySurface = false;
    bool muted = true;
    int setPrimaryCalls = 0;
};

#define CHECK(cond, msg)                                                           \
    do {                                                                           \
        if (!(cond)) {                                                             \
            std::fprintf(stderr, "[ascii-monitor-test] FAIL: %s\n", (msg));        \
            return 1;                                                              \
        }                                                                          \
    } while (false)

int countPrimary(const QList<QPointer<FakeSurface>> &list)
{
    int c = 0;
    for (const auto &ptr : list) {
        if (ptr && ptr->primarySurface) {
            ++c;
        }
    }
    return c;
}

} // namespace

int main()
{
    PrimarySurfaceCoordinator<FakeScreen *, QPointer<FakeSurface>> coord(
        [](const QPointer<FakeSurface> &surfPtr, bool isPrimary) {
            if (FakeSurface *s = surfPtr.data()) {
                s->primarySurface = isPrimary;
                s->muted = !isPrimary;
                ++s->setPrimaryCalls;
            }
        });

    FakeScreen s1{"eDP-1"};
    FakeScreen s2{"HDMI-A-1"};
    FakeScreen s3{"DP-2"};

    auto *w1 = new FakeSurface("w1");
    auto *w2 = new FakeSurface("w2");
    auto *w3 = new FakeSurface("w3");

    // 1. Initial primary selection
    CHECK(coord.attach(&s1, QPointer<FakeSurface>(w1)), "attach s1");
    CHECK(coord.primaryScreen() == &s1, "s1 must be initial primary");
    CHECK(w1->primarySurface && !w1->muted, "w1 must be primary and unmuted");

    // 2. Secondary monitor addition preserves existing primary
    CHECK(coord.attach(&s2, QPointer<FakeSurface>(w2)), "attach s2");
    CHECK(coord.primaryScreen() == &s1, "s1 must stay primary after adding s2");
    CHECK(w1->primarySurface && !w1->muted, "w1 must remain unmuted");
    CHECK(!w2->primarySurface && w2->muted, "w2 must start secondary and muted");
    CHECK(countPrimary({w1, w2}) == 1, "exactly 1 primary when 2 screens active");

    // 3. Primary monitor removal -> promotes secondary in-place without recreating decoder
    const int prevCallsW2 = w2->setPrimaryCalls;
    const auto removedPrimary = coord.detach(&s1);
    CHECK(removedPrimary == w1, "detach returned w1");
    CHECK(coord.primaryScreen() == &s2, "s2 must be promoted to primary");
    CHECK(w2->primarySurface && !w2->muted, "w2 must become primary and unmuted");
    CHECK(w2->setPrimaryCalls == prevCallsW2 + 1, "w2 callback fired on promotion");
    delete w1;
    w1 = nullptr;

    // 4. Add s3 and remove secondary s3 -> primary stays s2
    CHECK(coord.attach(&s3, QPointer<FakeSurface>(w3)), "attach s3");
    CHECK(coord.primaryScreen() == &s2, "s2 must stay primary when s3 added");
    CHECK(!w3->primarySurface && w3->muted, "w3 must be secondary and muted");
    CHECK(coord.detach(&s3) == w3, "detach s3");
    CHECK(coord.primaryScreen() == &s2, "s2 must remain primary after removing s3");
    delete w3;

    // 5. Destroyed QObject surface handling via Qt destroyed signal (no dangling access, zero-monitor transition)
    QPointer<FakeSurface> w2Ptr(w2);
    QObject::connect(w2, &QObject::destroyed, [&, w2Ptr]() {
        coord.handleDestroyed(&s2, w2Ptr);
    });
    delete w2;
    CHECK(coord.count() == 0, "coordinator count 0 after w2 destroyed");
    CHECK(coord.primaryScreen() == nullptr, "primary null in zero-monitor state");

    // 6. Destroyed primary surface while secondary surface stays alive -> promotes secondary via destroyed signal
    auto *w4p = new FakeSurface("w4p");
    auto *w5s = new FakeSurface("w5s");
    QPointer<FakeSurface> w4Ptr(w4p);
    QPointer<FakeSurface> w5Ptr(w5s);
    CHECK(coord.attach(&s1, w4Ptr), "attach s1 w4p");
    CHECK(coord.attach(&s2, w5Ptr), "attach s2 w5s");
    QObject::connect(w4p, &QObject::destroyed, [&, w4Ptr]() {
        coord.handleDestroyed(&s1, w4Ptr);
    });
    delete w4p;
    CHECK(coord.count() == 1, "coordinator count 1 after w4p destroyed");
    CHECK(coord.primaryScreen() == &s2 && w5s->primarySurface && !w5s->muted, "w5s promoted via destroyed signal");
    coord.detach(&s2);
    delete w5s;

    // 6. Rapid removal and re-addition after zero-monitor state
    auto *w4 = new FakeSurface("w4");
    auto *w5 = new FakeSurface("w5");
    CHECK(coord.attach(&s1, QPointer<FakeSurface>(w4)), "attach s1 after zero-monitor");
    CHECK(coord.attach(&s2, QPointer<FakeSurface>(w5)), "attach s2 rapidly");
    CHECK(coord.primaryScreen() == &s1 && w4->primarySurface && !w5->primarySurface, "w4 primary, w5 secondary");
    coord.detach(&s1);
    CHECK(coord.primaryScreen() == &s2 && w5->primarySurface && !w5->muted, "w5 promoted");
    coord.detach(&s2);
    CHECK(coord.count() == 0 && coord.primaryScreen() == nullptr, "clean return to zero-monitor state");
    delete w4;
    delete w5;

    std::printf("[ascii-monitor-test] All primary-surface promotion assertions passed.\n");
    return 0;
}
