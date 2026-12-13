# ⚡ ASCII LIVE WALLPAPER 2.0

\<div align="center">

\<img src="assets/ascii-frame.png" width="90%" alt="ASCII Live Wallpaper Preview">

### Turn your desktop into an anime-inspired ASCII experience.

A real-time, GPU-accelerated, full-color RGB video-to-ASCII wallpaper for **KDE Plasma 6 on Arch Linux**.

**[Installation](#-installation) · [Features](#-features) · [Commands](#-cli-commands) · [Customization](#-customization)**

\</div>

---

## 🔴 THE EXPERIENCE

Not just a wallpaper. A live rendering experience.

ASCII Live Wallpaper transforms video frames into dynamic ASCII characters while preserving their original RGB colors. Every frame is rendered in real time using GPU-accelerated shaders.

## ✨ FEATURES

\<table> \<tr> \<td width="50%">

### 🎨 True RGB Colors

Preserves the original video colors in every rendered ASCII character.

\</td> \<td width="50%">

### ⚡ GPU Rendering

Real-time rendering using Qt Quick RHI and GLSL shaders.

\</td> \</tr> \<tr> \<td>

### 🎬 Video Playback

Use supported video files without restarting Plasma.

\</td> \<td>

### 🎛️ Playback Controls

Play, pause, stop, seek, volume, mute, and looping.

\</td>
\</tr>
\<tr>
\<td>

### 🔧 Deep Customization

Adjust character size, density, fonts, character sets, brightness, contrast, and gamma.

\</td>
\<td>

### 🖤 Dark Glass UI

A minimal settings studio with a live ASCII preview.

\</td>
\</tr>
\<tr>
\<td>

### 🖥️ Quality Settings

Choose rendering quality from Performance to Ultra.

\</td>
\<td>

### 🔄 Safe Restoration

Back up and restore your previous KDE wallpaper configuration.

\</td>
\</tr>
\</table>

## 🚀 INSTALLATION

**Requirements:** Arch Linux + KDE Plasma 6.

### 1. Clone the repository

```bash
git clone https://github.com/mukilan3011-tech/Live-Ascii-Wall.git
cd Live-Ascii-Wall
```

### 2. Install

```bash
./scripts/ascii-wallpaper install
```

The installer checks dependencies, requests approval before installing missing Arch packages, builds the required components, installs the Plasma wallpaper plugin, registers the CLI command, backs up your existing wallpaper, and activates ASCII Live Wallpaper.

\<div align="center">

### That's it. Your Luffy ASCII wallpaper is ready! ⚡

\</div>

## CLI COMMANDS

Control your wallpaper directly from the terminal.

| Command                            | Action                          |
| :--------------------------------- | :------------------------------ |
| `ascii-wallpaper install`          | Install the wallpaper and CLI   |
| `ascii-wallpaper settings`         | Open the settings studio        |
| `ascii-wallpaper start`            | Activate the wallpaper          |
| `ascii-wallpaper stop`             | Restore your previous wallpaper |
| `ascii-wallpaper restart`          | Restart the wallpaper           |
| `ascii-wallpaper status`           | Show wallpaper status           |
| `ascii-wallpaper autostart status` | Inspect Plasma persistence      |
| `ascii-wallpaper uninstall`        | Safely uninstall                |
| `ascii-wallpaper help`             | Show available commands         |

### Plasma 6 persistence

Plasma remembers the selected wallpaper plugin in its desktop configuration.

ASCII Live Wallpaper uses a user-local QML environment configuration so Plasma can find its wallpaper plugin after login.

- `start` activates the ASCII wallpaper.
- `stop` restores your previous wallpaper.
- `restart` reactivates the wallpaper without replacing your saved wallpaper backup.
- `autostart status` inspects Plasma's native wallpaper persistence.

No additional systemd service or XDG autostart entry is required for wallpaper persistence.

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

## 🖥️ OPTIONAL STANDALONE PREVIEW

The rendering host also provides an optional standalone window preview. This is a renderer preview, not an additional supported desktop wallpaper integration.

```bash
# Open a standalone preview
ascii-wallpaper-host --backend window

# Specify a video and window size
ascii-wallpaper-host --backend window \
  --video assets/luffy-h264.mp4 \
  --width 1280 \
  --height 720

# Fullscreen preview
ascii-wallpaper-host --backend window --fullscreen
```

Window shortcuts:

| Shortcut               | Action            |
| :--------------------- | :---------------- |
| `Esc` / `Q` / `Ctrl+Q` | Exit              |
| `Space`                | Play / Pause      |
| `M`                    | Mute / Unmute     |
| `F`                    | Toggle fullscreen |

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

\<div align="center">

\<img src="assets/ascii-frame.png" width="90%" alt="Real-time Luffy ASCII wallpaper preview">

*Real-time GPU-accelerated Luffy ASCII wallpaper*

\</div>

## 🛠️ TECHNOLOGY STACK

| Technology   | Purpose                                   |
| :----------- | :---------------------------------------- |
| C++          | Native wallpaper and rendering components |
| Qt 6 / QML   | Interface and Plasma integration          |
| GLSL         | GPU ASCII rendering                       |
| CMake        | Build configuration                       |
| Ninja        | Build system                              |
| FFmpeg       | Video decoding                            |
| Python 3     | Wallpaper management and CLI              |
| KDE Plasma 6 | Desktop integration                       |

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
- Wayland (live-tested)
- Qt 6 and Qt Multimedia
- Qt Shader Tools (`qsb`)
- CMake and Ninja
- GCC / G++
- FFmpeg
- Python 3

The installer checks required dependencies and requests approval before installing missing packages using pacman.

## 📦 RELEASE SUPPORT

| Platform                                | Status                    |
| :-------------------------------------- | :------------------------ |
| **Arch Linux + KDE Plasma 6 (Wayland)** | Supported and live-tested |
| KDE Plasma 6 on X11                     | Not live-tested           |
| Arch Linux + other desktop environments | Unsupported in 2.0        |
| Other Linux distributions               | Unsupported in 2.0        |

The standalone window preview is an optional renderer mode, not a separately supported desktop integration.

## 🔄 RECOVERY & UNINSTALLATION

Want to return to your original desktop?

```bash
# Restore your previous wallpaper
ascii-wallpaper stop

# Or use the recovery script
./scripts/restore-wallpaper.sh

# Safe uninstall
ascii-wallpaper uninstall
```

For deliberate full cleanup:

```bash
ascii-wallpaper uninstall --full-cleanup
```

The uninstaller restores your previous wallpaper first and checks ownership before removing managed plugin and environment files.

The default uninstall preserves user configuration and wallpaper backup data. Full cleanup removes additional managed data. Your project source files and video assets are not deleted by the normal uninstall.

> **Testing:** Live installation and wallpaper rendering were tested on Arch Linux + KDE Plasma 6 (Wayland) with Intel Iris Xe graphics. X11, AMD, and NVIDIA configurations have not been live-tested.

---

\<div align="center">

## ⚡ MAKE YOUR DESKTOP DIFFERENT.

**ASCII LIVE WALLPAPER 2.0**

Made with ❤️ for KDE Plasma 6.

[GitHub Repository](https://github.com/mukilan3011-tech/Live-Ascii-Wall)

\</div>
