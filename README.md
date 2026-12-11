# ⚡ ASCII LIVE WALLPAPER

<div align="center">

<img src="assets/ascii-frame.png" width="85%" alt="ASCII Live Wallpaper Preview">

### Turn your desktop into an anime-inspired ASCII experience.

A real-time, GPU-accelerated, full-color RGB video-to-ASCII wallpaper for **KDE Plasma 6**.

<br>





<br>

**[Installation](#-installation) · [Features](#-features) · [Commands](#cli-commands) · [Uninstall](#uninstallation)**

</div>

---

## 🔴 THE EXPERIENCE

Not just a wallpaper. A live rendering experience.

ASCII Live Wallpaper transforms video frames into dynamic ASCII characters while preserving their original RGB colors. Every frame is processed in real time using GPU-accelerated rendering.

## ✨ FEATURES

<table>
<tr>
<td width="50%">

### 🎨 True RGB Colors

Preserves the original video colors in every rendered ASCII character.

</td>
<td width="50%">

### ⚡ GPU Rendering

Real-time rendering using Qt Quick RHI and GLSL shaders.

</td> </tr> <tr> <td width="50%">

### 🎬 Video Playback

Load and switch supported video files without restarting Plasma.

</td> <td width="50%">

### 🎛️ Full Controls

Play, pause, stop, seek, volume, mute, and looping.

</td> </tr> <tr> <td width="50%">

### 🔧 Deep Customization

Character size, density, fonts, character sets, brightness, contrast, and gamma.

</td>
<td width="50%">

### 🖤 Dark Glass UI

A minimal settings studio with a live ASCII preview.

</td> </tr> <tr> <td width="50%">

### 🖥️ Quality Settings

Adjust rendering quality from Performance to Ultra.

</td> <td width="50%">

### 🔄 Safe Restoration

Back up and restore your previous KDE wallpaper configuration.

</td> </tr> </table>

## 🚀 INSTALLATION

### One-command installation

**1. Clone the repository**

```bash
git clone https://github.com/mukilan3011-tech/Live-Ascii-Wall.git
cd Live-Ascii-Wall
```

**2. Install and launch**

```bash
./scripts/ascii-wallpaper install
```

<div align="center">

### That's it. Your Luffy ASCII wallpaper is ready.

</div>

The installer automatically builds the required components, installs the Plasma wallpaper plugin, registers the CLI command, backs up your existing wallpaper, and activates the default wallpaper.

## CLI Commands

Control your wallpaper directly from the terminal.

| Command                            | Action                              |
| :--------------------------------- | :---------------------------------- |
| `ascii-wallpaper install`          | Install wallpaper and CLI           |
| `ascii-wallpaper settings`         | Open settings studio                |
| `ascii-wallpaper start`            | Activate wallpaper                  |
| `ascii-wallpaper stop`             | Restore previous wallpaper          |
| `ascii-wallpaper restart`          | Restart wallpaper                   |
| `ascii-wallpaper status`           | Show live status dashboard          |
| `ascii-wallpaper autostart status` | Inspect Plasma-native persistence   |
| `ascii-wallpaper uninstall`        | Uninstall safely (keeps user data)  |
| `ascii-wallpaper help`             | Show help screen                    |

### Plasma 6 Lifecycle & Autostart Behavior

On KDE Plasma 6, Plasma itself saves the active wallpaper plugin (`org.ascii.luffy`) in its containment configuration (`plasma-org.kde.plasma.desktop-appletsrc`) and loads the user-local QML import paths from `~/.config/plasma-workspace/env/ascii-wallpaper.sh` at login.

Because Plasma 6 natively persists the selected wallpaper plugin across logins:
- `ascii-wallpaper start` activates and persists the ASCII wallpaper.
- `ascii-wallpaper stop` restores the previous wallpaper, which also removes ASCII wallpaper persistence across logins.
- `ascii-wallpaper restart` reactivates the wallpaper without overwriting your saved previous-wallpaper backup.
- `ascii-wallpaper autostart status` reports this Plasma-native persistence (`autostart enable` / `disable` explain Plasma's native behavior without creating extra systemd units or XDG autostart `.desktop` files).

### Quick examples

```bash
# Open settings
ascii-wallpaper settings

# Check wallpaper status
ascii-wallpaper status

# Restart wallpaper
ascii-wallpaper restart

# Restore previous wallpaper
ascii-wallpaper stop
```

### Standalone Window & Wayland Layer-Shell Host

You can also run the shared GPU ASCII rendering engine outside KDE Plasma using `~/.local/bin/ascii-wallpaper-host`:

```bash
# Launch standalone window using shared ~/.config/ascii-wallpaper/config.json
ascii-wallpaper-host --backend window

# Override video file, window size, or fullscreen
ascii-wallpaper-host --backend window --video assets/luffy-h264.mp4 --width 1280 --height 720
ascii-wallpaper-host --backend window --fullscreen
```

#### Hyprland Backend (Wayland Layer Shell via LayerShellQt)

When built with `LayerShellQt`, `ascii-wallpaper-host --backend layer-shell` attaches an ASCII surface on the Wayland `background` layer for every connected monitor (non-focus-stealing, input-transparent, and dynamic on monitor hotplug). `ascii-wallpaper` selects the `hyprland` backend automatically inside Hyprland, or you can target it with `--backend hyprland`:

```bash
ascii-wallpaper start          # Start LayerShellQt background wallpaper
ascii-wallpaper status         # Show running state and detected Hyprland monitors
ascii-wallpaper stop           # Stop owned Hyprland wallpaper host
ascii-wallpaper autostart enable   # Adds ~/.config/hypr/ascii-wallpaper.conf + source block
ascii-wallpaper autostart disable  # Removes only ASCII-Wallpaper autostart entries
```

> **Verification status:** Implemented and compile/unit-tested on Arch Linux (KDE Plasma 6 host). Live compositor stacking, monitor hotplug, and input pass-through should be verified directly inside an active Hyprland session.

Window shortcuts: `Esc` or `Q` / `Ctrl+Q` to exit, `Space` to play/pause, `M` to mute/unmute, `F` to toggle fullscreen.

To run the automated standalone smoke test (help, unsupported-backend/invalid-video checks, and 1.5s live window render):

```bash
./scripts/smoke-test-host.sh
```

## 🎛️ CUSTOMIZATION

Right-click your KDE desktop and open:

**Configure Desktop and Wallpaper → ASCII Live Wallpaper 2.0**

Customize:

- Character size and density
- ASCII character sets and custom characters
- Monospace font selection
- Brightness, contrast, and gamma
- Edge sharpness
- Rendering quality
- CRT scanline effects
- Video playback and volume

## 🖼️ PROJECT PREVIEW

<div align="center">

<img src="assets/ascii-frame.png" width="90%" alt="ASCII Live Wallpaper preview">

*Real-time GPU-accelerated Luffy ASCII wallpaper*

</div>

## 🛠️ TECHNOLOGY STACK

| Technology   | Purpose                              |
| :----------- | :----------------------------------- |
| C++          | Native QML plugin                    |
| Qt 6 / QML   | Interface and wallpaper integration  |
| GLSL         | GPU ASCII rendering                  |
| CMake        | Build configuration                  |
| Ninja        | Build system                         |
| FFmpeg       | Video support                        |
| Python 3     | Wallpaper management and CLI support |
| KDE Plasma 6 | Desktop integration                  |

## 📁 PROJECT STRUCTURE

```text
Live-Ascii-Wall/
│
├── assets/
│   ├── luffy-h264.mp4
│   ├── ascii-frame.png
│   └── reference.png
│
├── scripts/
│   ├── ascii-wallpaper
│   ├── install.sh
│   ├── plasma-wallpaper.py
│   ├── restore-wallpaper.sh
│   ├── run.sh
│   └── uninstall.sh
│
├── src/
│   └── Native C++ and GPU components
│
├── wallpaper/
│   └── KDE Plasma wallpaper package
│
└── README.md
```

## 💻 SYSTEM REQUIREMENTS

- Arch Linux
- KDE Plasma 6
- Wayland or X11
- Qt 6 and Qt Multimedia
- CMake and Ninja
- GCC / G++
- FFmpeg
- Python 3
- Qt Shader Tools (`qsb`)

The installer checks required dependencies before building.

## Uninstallation

Want to return to your original desktop?

```bash
# Default safe uninstall (restores previous wallpaper and preserves config, data, and backup)
ascii-wallpaper uninstall

# Deliberate full cleanup (also removes atlas cache, managed asset symlink, backup state, and unmodified default config)
ascii-wallpaper uninstall --full-cleanup
```

The uninstaller restores the previous wallpaper first (and aborts if restoration fails), verifies ownership before deleting plugin/QML/environment files, preserves user-modified configuration by default, and never touches unrelated KDE configs, startup entries, or your project source files and video assets.

---

<div align="center">

## ⚡ MAKE YOUR DESKTOP DIFFERENT.

**ASCII LIVE WALLPAPER 2.0**

Made with ❤️ for KDE Plasma 6.

[GitHub Repository](https://github.com/mukilan3011-tech/Live-Ascii-Wall)

</div>
