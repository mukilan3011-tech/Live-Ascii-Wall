#pragma once

#include <QHash>
#include <QList>

#include <functional>
#include <utility>

// Coordinates active monitor surfaces and deterministic primary surface promotion
// without owning or deleting surfaces directly.
template <typename ScreenKey, typename SurfaceHandle>
class PrimarySurfaceCoordinator
{
public:
    using SetPrimaryCallback = std::function<void(const SurfaceHandle &, bool)>;

    explicit PrimarySurfaceCoordinator(SetPrimaryCallback setPrimaryFn = {})
        : m_setPrimaryFn(std::move(setPrimaryFn))
    {
    }

    bool contains(const ScreenKey &screen) const
    {
        return m_surfaces.contains(screen);
    }

    int count() const
    {
        return m_surfaces.size();
    }

    ScreenKey primaryScreen() const
    {
        return m_primaryScreen;
    }

    SurfaceHandle surfaceFor(const ScreenKey &screen) const
    {
        return m_surfaces.value(screen, SurfaceHandle{});
    }

    QList<ScreenKey> orderedScreens() const
    {
        return m_screenOrder;
    }

    QList<SurfaceHandle> takeAll()
    {
        QList<SurfaceHandle> all;
        all.reserve(m_screenOrder.size());
        for (const ScreenKey &screen : std::as_const(m_screenOrder)) {
            if (m_surfaces.contains(screen)) {
                all.append(m_surfaces.value(screen));
            }
        }
        m_screenOrder.clear();
        m_surfaces.clear();
        m_primaryScreen = ScreenKey{};
        return all;
    }

    bool attach(const ScreenKey &screen, const SurfaceHandle &surface)
    {
        if (!screen || !surface || m_surfaces.contains(screen)) {
            return false;
        }

        const bool promoteNow = (!m_primaryScreen || !m_surfaces.contains(m_primaryScreen));
        m_screenOrder.append(screen);
        m_surfaces.insert(screen, surface);

        if (promoteNow) {
            m_primaryScreen = screen;
        }
        if (m_setPrimaryFn) {
            m_setPrimaryFn(surface, promoteNow);
        }
        return true;
    }

    SurfaceHandle detach(const ScreenKey &screen)
    {
        if (!screen || !m_surfaces.contains(screen)) {
            return SurfaceHandle{};
        }

        SurfaceHandle removed = m_surfaces.take(screen);
        m_screenOrder.removeAll(screen);

        if (m_primaryScreen == screen) {
            promoteNextAvailable();
        }
        return removed;
    }

    void handleDestroyed(const ScreenKey &screen, const SurfaceHandle &destroyedSurface)
    {
        if (!screen || !m_surfaces.contains(screen)) {
            return;
        }
        if (m_surfaces.value(screen) != destroyedSurface) {
            return;
        }

        m_surfaces.remove(screen);
        m_screenOrder.removeAll(screen);

        if (m_primaryScreen == screen) {
            promoteNextAvailable();
        }
    }

private:
    void promoteNextAvailable()
    {
        m_primaryScreen = ScreenKey{};
        while (!m_screenOrder.isEmpty()) {
            const ScreenKey candidate = m_screenOrder.first();
            const SurfaceHandle nextSurface = m_surfaces.value(candidate, SurfaceHandle{});
            if (nextSurface) {
                m_primaryScreen = candidate;
                if (m_setPrimaryFn) {
                    m_setPrimaryFn(nextSurface, true);
                }
                return;
            }
            m_screenOrder.removeFirst();
            m_surfaces.remove(candidate);
        }
    }

    SetPrimaryCallback m_setPrimaryFn;
    QList<ScreenKey> m_screenOrder;
    QHash<ScreenKey, SurfaceHandle> m_surfaces;
    ScreenKey m_primaryScreen{};
};
