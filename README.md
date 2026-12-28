<div align="center">

# ⚡ ASCII-Wallpaper 2.0

**Real-time, GPU-accelerated, full-color RGB video-to-ASCII live wallpaper for Arch Linux.**

Transforms any supported MP4 video into crisp, full-color ASCII art directly on your desktop background using Qt 6, FFmpeg, and GLSL fragment shaders.

[![Arch Linux](https://img.shields.io/badge/Arch_Linux-1793D1?style=for-the-badge&logo=arch-linux&logoColor=white)](#installation)
[![KDE Plasma 6](https://img.shields.io/badge/KDE_Plasma_6-1D99F3?style=for-the-badge&logo=kde&logoColor=white)](#kde-plasma-6)
[![Python](https://img.shields.io/badge/Python_3-3776AB?style=for-the-badge&logo=python&logoColor=white)](#architecture)

[Preview](#preview) • [Features](#features) • [Desktop Support](#desktop-environments) • [Installation](#installation) • [Configuration](#configuration) • [Architecture](#architecture) • [Troubleshooting](#troubleshooting)

<br>

![ASCII-Wallpaper Live Desktop Preview](assets/ascii-frame.png)

<sub>Sample ASCII rendering preview (rendered from a local 4K video).</sub>

</div>

---

## Preview

Every ASCII glyph samples the original video's RGB color, luminance, and local edge contrast per frame—preserving skin tones, shadows, highlights, and gradients against a pure black background.

<table>
  <tr>
    <th width="50%">Reference Frame</th>
    <th width="50%">ASCII-Wallpaper Output</th>
  </tr>
  <tr>
    <td align="center">
      <a href="assets/reference.png">
        <img src="assets/reference.png" alt="Reference frame preview" width="100%">
      </a>
      <br><sub>Click to open full-size <a href="assets/reference.png">reference.png</a></sub>
    </td>
    <td align="center">
      <a href="assets/ascii-frame.png">
        <img src="assets/ascii-frame.png" alt="Rendered full-color ASCII wallpaper output" width="100%">
      </a>
      <br><sub>Click to open full-size <a href="assets/ascii-frame.png">ascii-frame.png</a></sub>
    </td>
  </tr>
  <tr>
    <td colspan="2" align="center">
      <b>Bring Your Own Video:</b> Select any local H.264/MP4 video via Settings Studio (<code>ascii-wallpaper settings</code>) or CLI (<code>ascii-wallpaper start --video-path /path/to/video.mp4</code>).
    </td>
  </tr>
</table>

---

## Features

- **Real-Time GPU ASCII Shader** — Precompiled GLSL fragment shader (`ascii.frag.qsb`) with per-cell RGB color preservation, edge-boosted glyph selection, and optional CRT scanlines.
- **24-Effect GPU Transition Engine** — Precompiled transition shader (`ascii_transition.frag.qsb`) supporting Shuffle, Random, and Selected Effect modes, repeat-avoidance policies, directional control, live preview, 5 built-in presets (`Cinematic`, `Minimal`, `Smooth`, `Dynamic`, `Performance`), and custom presets.
- **Hardware-Accelerated Decoding** — Uses Qt 6 Multimedia + FFmpeg with automatic Intel VA-API (`iHD`) configuration when available.
- **KDE Plasma 6 Native Plugin** — Integrates via `Plasma/Wallpaper` (`org.ascii.wallpaper`) with live wallpaper switching, per-video profiles (`~/.local/state/ascii-wallpaper/video-profiles.json`), and zero permanent desktop overlays.
- **5-Tab Settings Studio** — Full-screen live ASCII preview with unified `General`, `Wallpaper`, `Transitions`, `Advanced`, and `Apply` tabs.
- **Safe Lifecycle & Recovery** — Supports `start`, `stop`, `restart`, `status`, `settings`, and `autostart` commands, automatically backing up and restoring your previous Plasma wallpaper on stop or uninstall.

---

## Desktop Environments

> **Release Scope:** ASCII-Wallpaper 2.0 supports **Arch Linux** with **KDE Plasma 6** only. Other distributions and desktop environments are rejected safely.

### KDE Plasma 6

- **Integration:** Native `Plasma/Wallpaper` QML plugin (`org.ascii.wallpaper`) installed user-locally (`~/.local/share/plasma/wallpapers/org.ascii.wallpaper`).
- **Persistence:** Plasma natively remembers the selected wallpaper plugin in `plasma-org.kde.plasma.desktop-appletsrc`, while `~/.config/plasma-workspace/env/ascii-wallpaper.sh` configures `QML_IMPORT_PATH` and `QML2_IMPORT_PATH` at login.
- **Lifecycle:** `ascii-wallpaper start` backs up your previous wallpaper and activates ASCII Wallpaper; `ascii-wallpaper stop` restores your previous wallpaper; `ascii-wallpaper autostart status` inspects Plasma-native persistence.

---

## Installation

### Requirements

- **OS:** Arch Linux
- **Desktop:** KDE Plasma 6 (Wayland or X11)
- **Packages:** `cmake`, `ninja`, `gcc`, `pkgconf`, `ffmpeg`, `python`, `qt6-base`, `qt6-declarative`, `qt6-shadertools`, `qt6-multimedia`, `qt6-multimedia-ffmpeg`, `qt6-tools`, `kpackage`

### Install

```bash
git clone https://github.com/mukilan3011-tech/Live-Ascii-Wall.git
cd Live-Ascii-Wall
./scripts/ascii-wallpaper install
```

The installer checks all required build, Qt 6, and multimedia dependencies, prompts for explicit `[y/N]` approval before running `sudo pacman -S --needed` for missing packages, builds the C++ QML plugin, shader bundle, and standalone host, installs everything user-locally, and registers the `ascii-wallpaper` command in `~/.local/bin`.

### Selecting Your Video

No large video file is distributed in the public Git repository. You can use any local MP4 video (H.264 video stream with optional AAC audio, playable by FFmpeg and Qt 6 Multimedia):

1. Open Settings Studio:
   ```bash
   ascii-wallpaper settings
   ```
2. Open the **Wallpaper** tab, click **Browse**, select any local `.mp4` file, and click **Apply Changes**.
3. Or start directly from the CLI:
   ```bash
   ascii-wallpaper start --video-path /path/to/your-video.mp4
   ```

### Usage

```bash
# Activate ASCII wallpaper using the saved video in ~/.config/ascii-wallpaper/config.json
ascii-wallpaper start

# Open live 5-tab Settings Studio
ascii-wallpaper settings

# Check running status, monitors, and backend details
ascii-wallpaper status

# Restart using the saved video in ~/.config/ascii-wallpaper/config.json (or specify --video-path)
ascii-wallpaper restart
ascii-wallpaper restart --video-path /path/to/video.mp4

# Stop wallpaper (restores previous wallpaper on Plasma)
ascii-wallpaper stop

# Inspect login persistence (Plasma 6)
ascii-wallpaper autostart status
ascii-wallpaper autostart enable
ascii-wallpaper autostart disable
```

### Standalone Renderer Preview

You can also launch the rendering engine directly in a normal window on any session:

```bash
ascii-wallpaper-host --backend window --video /path/to/your-video.mp4
ascii-wallpaper-host --backend window --video /path/to/your-video.mp4 --width 1280 --height 720
ascii-wallpaper-host --backend window --fullscreen
```

Window shortcuts: `Esc` / `Q` / `Ctrl+Q` exit · `Space` play/pause · `M` mute/unmute · `F` fullscreen.

### Uninstall

```bash
# Safe uninstall (restores previous wallpaper, verifies live Plasma state, preserves user config & backup)
ascii-wallpaper uninstall

# Full cleanup (also removes atlas cache, managed asset symlink, backup state, and unmodified default config)
ascii-wallpaper uninstall --full-cleanup
```

---

## Configuration

Settings are shared across Plasma 6 and standalone mode in `~/.config/ascii-wallpaper/config.json`, or edited live via `ascii-wallpaper settings` (and Plasma's *Configure Desktop and Wallpaper* dialog).

| Setting | Range / Options | Effect |
| :--- | :--- | :--- |
| **Character Size** (`CharSize`) | `5` – `28` px | Controls ASCII cell dimensions; smaller values increase detail, larger values reduce GPU sampling cost. |
| **Density** (`Density`) | `0.3` – `2.2` | Adjusts tonal fill curve and black background cutoff threshold. |
| **Contrast** (`Contrast`) | `0.4` – `3.0` | Scales luminance and RGB contrast per character cell. |
| **Brightness** (`Brightness`) | `-0.6` – `0.6` | Shifts overall brightness before glyph selection and color output. |
| **Gamma** (`Gamma`) | `0.35` – `2.5` | Applies gamma curve correction to both glyph luminance and RGB color. |
| **Edge Boost** (`EdgeBoost`) | `0.0` – `1.0` | Emphasizes local luminance edges for sharper character outlines. |
| **Render Quality** (`RenderQuality`) | `0` – `3` | Selects sub-cell video sampling taps (`0` = 1-tap performance, `1` = 5-tap cross, `2`/`3` = 9-tap 3×3). |
| **ASCII Ramp & Font** | Presets, `CustomChars`, `FontFamily` | Chooses character ramp preset (`anime`, etc.), custom character string, and monospace font (default `Hack`). |
| **CRT Scanlines** | `Scanlines`, `ScanlineIntensity` (`0.0`–`0.85`) | Toggles horizontal CRT scanline shading and its intensity. |
| **Playback & Audio** | `PlaybackRate` (`0.25`–`2.0`), `Loop`, `Volume`, `Muted`, `FitMode` | Controls playback speed, continuous looping, audio volume/mute, and Cover (`0`) vs Contain (`1`) aspect fit. |

---

## Architecture

```text
ascii-wallpaper (CLI wrapper)
  └── wallpaper_ctl.py (desktop detection & backend dispatch)
        └── Plasma6Backend ──▶ plasma-wallpaper.py ──▶ Plasma/Wallpaper QML plugin (org.ascii.wallpaper)
                                     │
                                     ▼
                         Shared Rendering Core (C++ / QML / GLSL)
              AsciiAtlas + ConfigStore + AsciiBridge + AsciiSurface.qml + ascii.frag.qsb
```

- **CLI & Backends (`scripts/`):** `desktop_env.py` detects Arch Linux, session type, and active desktop; `wallpaper_ctl.py` dispatches lifecycle commands to `Plasma6Backend`.
- **Shared Core (`src/`):** `AsciiAtlas` builds and caches the glyph atlas and configures GPU decoding; `ConfigStore` persists sanitized JSON configuration; `AsciiBridge` exposes D-Bus playback controls (`org.ascii.wallpaper.Control`); `AsciiSurface.qml` and `ascii.frag` render full-color ASCII frames on the GPU.

---

## Testing Status

- **Automated Test Suite:** Covered by `python -m pytest -q` (desktop/distro detection, backend selection, PIDFD/process ownership safety, symlink/atomic-write protections, Plasma delegation, video selection, and installer rollback/recovery) and CTest (`primary_surface_coordinator`, `live_video_switch`, `transition_engine`) plus `ascii-dbus-test` and `ascii-render-check` under offscreen/software rendering.
- **KDE Plasma 6 (Arch Linux):** Core Plasma 6 Wayland integration has been live-tested on Intel Iris Xe graphics; the latest 5-tab Transitions redesign requires manual live desktop verification.
- **Not Live-Tested / Out of Scope:** Only **Arch Linux + KDE Plasma 6 Wayland** is supported and targeted in this release; non-Arch distributions, other desktop environments, Plasma X11, AMD GPUs, and NVIDIA GPUs are not supported or live-tested.

---

## License

The source code of this project is licensed under the MIT License. See the [LICENSE](LICENSE) file for full details.

Third-party or user-supplied video files are **not** covered by the repository's MIT License and are not distributed in the public Git repository; supply your own local MP4 files or verify redistribution rights separately.

---

## Troubleshooting

- **Restore previous KDE Plasma wallpaper manually:**
  ```bash
  ascii-wallpaper stop
  # or directly:
  ./scripts/restore-wallpaper.sh
  ```
- **Check detected environment and backend compatibility:**
  ```bash
  python3 scripts/wallpaper_ctl.py detect
  ```
- **Verify standalone renderer without touching desktop wallpaper:**
  ```bash
  ./scripts/smoke-test-host.sh
  ```
