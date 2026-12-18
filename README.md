# Vpad — Local-First Voice Dictation & Notes

**Vpad** is a cross-platform, local-first voice dictation and notes application. Speak naturally into any app with a global shortcut, watch live transcription stream on an editorial floating HUD, and have text inserted into your focused window (terminal, code editor, browser, notes).

All transcripts are persisted locally to an offline SQLite outbox and can optionally sync to the web client ([https://vpad.app](https://vpad.app) / [https://vpad.moab.workers.dev](https://vpad.moab.workers.dev)) via Cloudflare Workers KV or Supabase. **Cloud configuration is completely optional**—Vpad works 100% locally out of the box.

---

## Key Features

1. **Local-First & Offline Speech Engine**
   - Built on `faster-whisper` (`base.en` quantized model by default, downloaded automatically on first launch).
   - Multi-threaded CPU decoding (`int8`). Runs completely offline with zero speech API subscriptions.
   - Non-blocking audio recorder with real-time partial streaming.

2. **Everywhere Text Injection**
   - **Windows:** `Ctrl + Space` toggles/holds dictation; inserts text via clipboard + `Ctrl + V` (retaining prior clipboard).
   - **macOS:** `Ctrl + Shift + Space` default (avoids macOS Input Source `Ctrl + Space` and Spotlight `Cmd + Space` conflicts); inserts text via `pbcopy` + `Cmd + V`.
   - **Prompt Mode (`F9`):** Press `F9` on Linux, Windows, or macOS to speak rough thoughts and paste a structured AI prompt.

3. **Floating Editorial HUD Indicator**
   - Non-focus-stealing floating Tkinter capsule with live 6-bar waveform and active app context pill (`TERMINAL`, `CODE`, `CHAT`, `EMAIL`, `NOTES`, `BROWSER`).

4. **Installable PWA Client**
   - Built with **Astro 4**, **TypeScript**, and **Tailwind CSS** (`apps/web/`).
   - Offline-resilient IndexedDB caching with tasks, notes, projects, snippets/dictionary, AI modes, and audio file transcription.

---

## Repository Structure

```text
vpad/
├── apps/
│   ├── desktop/              # Python voice agent & HUD
│   │   ├── main.py           # Core agent loop, single-instance lock, CLI
│   │   ├── hotkey.py         # Global shortcut listener (pynput)
│   │   ├── recorder.py       # Non-blocking audio capture (sounddevice)
│   │   ├── transcriber.py    # Multi-core faster-whisper pipeline
│   │   ├── indicator.py      # Editorial HUD window (Tkinter)
│   │   ├── injector.py       # OS-native clipboard & keystroke injector
│   │   ├── context.py        # Active window detection (Win32 / lsappinfo / X11)
│   │   ├── database.py       # Local SQLite durable outbox
│   │   ├── sync.py           # Optional Cloudflare KV / Supabase background sync
│   │   └── config.py         # Environment & OS-native path configuration
│   └── web/                  # Astro PWA web client
├── tests/                    # Automated desktop unit tests
├── install_windows.bat       # Windows 10/11 installer & startup shortcut setup
├── uninstall_windows.bat     # Windows startup & .venv uninstaller
├── install_macos.sh          # macOS (Apple Silicon & Intel) installer
├── run_vpad.sh               # macOS / Linux .venv launcher
├── uninstall_macos.sh        # macOS LaunchAgent & .venv uninstaller
├── setup.sh                  # Linux GNOME on-demand toggle setup
├── pyproject.toml            # Python packaging metadata (Python 3.10–3.13)
└── .env.example              # Optional environment & cloud sync configuration
```

---

## Desktop Installation & Setup

### Option 1: Standalone App (No Terminal / Python Required)

Download the pre-built binary for your OS from [**GitHub Releases**](https://github.com/MoAb786/vpad/releases/latest):
- **Windows:** `Vpad-Setup-x64.exe` (one-click installer with optional Windows Startup & built-in GUI Settings) or `Vpad-Windows-x64.zip`
- **Linux:** `vpad_0.1.0_amd64.deb` (Ubuntu/Debian) or `vpad-linux-amd64.tar.gz`
- **macOS:** `Vpad-macOS-arm64.tar.gz` (`Vpad.app`)

On first launch, the standalone app opens a **Setup & Settings GUI** where you can choose your Whisper model (`base` / `small` for 99+ languages, `base.en` for English), review **`Ctrl + Space`** & **`F9` (Prompt Mode)**, and optionally attach a KV Sync Key.

---

### Option 2: Install from Source (1-Command Installers)

Choose your operating system below. **Cloud sync is optional**; you do not need any API keys or cloud accounts to dictate locally.

---

### Windows (10 / 11)

**Requirements:**
- **Python 3.10 – 3.13** (Python 3.13 confirmed working). Download from [python.org/downloads/windows](https://www.python.org/downloads/windows/) and check **"Add python.exe to PATH"** during setup.
- **Git for Windows** from [git-scm.com/download/win](https://git-scm.com/download/win).

#### 1. Install Vpad

Open **Command Prompt** or **PowerShell** and run:

```bat
git clone https://github.com/MoAb786/vpad.git
cd vpad
install_windows.bat
```

The installer automatically:
- Creates a project-local `.venv`
- Upgrades `pip`, `setuptools`, and `wheel`
- Installs Vpad and all dependencies (`sounddevice` bundles PortAudio)
- Runs `python -m compileall apps`, verifies `vpad --help`, and checks imports
- Copies `.env.example` to `.env` if you don't have one yet
- Optionally creates a Windows Startup shortcut (with your consent)

#### 2. First Launch & Usage

```bat
.venv\Scripts\python.exe -m apps.desktop.main
```

Or launch silently in the background (without a terminal window):

```bat
start "" ".venv\Scripts\pythonw.exe" -m apps.desktop.main
```

- On first launch, Whisper downloads the `base.en` model (~145 MB). *(Note: any `hf_xet` warning during download is non-fatal; standard HTTP download proceeds automatically.)*
- Press **`Ctrl + Space`** anywhere (Notepad, browser, VS Code, Terminal) to start/stop dictation. Hold for push-to-talk, tap to toggle, or press **`Esc`** to cancel.

#### 3. Windows Automatic Startup & Disabling It

If you skipped startup during installation, you can re-run `install_windows.bat` or create a shortcut in `Win + R` → `shell:startup`:
- **Target:** `<your-vpad-path>\.venv\Scripts\pythonw.exe`
- **Arguments:** `-m apps.desktop.main`
- **Start in:** `<your-vpad-path>`

To disable automatic startup, run `uninstall_windows.bat` or delete `Vpad.lnk` from `shell:startup`.

#### 4. Windows Permissions, Updating & Uninstalling

- **Microphone permissions:** `Settings → Privacy & security → Microphone` → enable **"Microphone access"** and **"Let desktop apps access your microphone"**.
- **List microphones:** `.venv\Scripts\vpad.exe --list-devices`
- **Update Vpad:**
  ```bat
  cd vpad
  git pull
  .venv\Scripts\python.exe -m pip install -e .
  ```
- **Uninstall Vpad:** Run `uninstall_windows.bat` (removes the Startup shortcut and optionally `.venv`, while preserving `.env` and `%LOCALAPPDATA%\Vpad`).
- **Known Windows limitation:** `vpad --toggle` cannot signal an already-running background instance via `SIGUSR1` (Unix-only). Use `Ctrl + Space` to toggle the running agent.

---

### macOS (Apple Silicon & Intel)

**Compatibility & Requirements:**
- **Architectures:** Apple Silicon (`arm64`) and Intel (`x86_64`).
- **Python 3.10 – 3.13** (recommended: the official `universal2` installer from [python.org/downloads/macos](https://www.python.org/downloads/macos/), which includes Tcl/Tk for the floating HUD).
- **Git:** `xcode-select --install` if not already installed.
- *Note:* You do **not** need `brew install portaudio` — `sounddevice` wheels bundle PortAudio on macOS.

#### 1. Install Vpad

```bash
git clone https://github.com/MoAb786/vpad.git
cd vpad
chmod +x install_macos.sh
./install_macos.sh
```

The installer checks your Mac architecture (`arm64`/`x86_64`), Python version, and Tkinter availability, creates `.venv`, installs dependencies, verifies imports and `vpad --help`, and optionally sets up a per-user `LaunchAgent` (`~/Library/LaunchAgents/com.vpad.agent.plist`).

#### 2. Grant Required macOS Permissions

Before dictating, open **System Settings → Privacy & Security** and enable the host app running Vpad (e.g., **Terminal**, **iTerm**, or **VS Code**):
1. **Microphone** — required to capture audio.
2. **Input Monitoring** — required for global hotkey detection (`pynput`).
3. **Accessibility** — required to send `Cmd + V` text insertion into other apps.

> **Important:** After granting permissions, **quit and restart** Terminal/Vpad for macOS to apply them. Never run Vpad with `sudo` as a permission workaround.

#### 3. Launch Vpad

```bash
./run_vpad.sh
```

- **Default macOS hotkey:** **`Ctrl + Shift + Space`** (chosen to avoid macOS Input Source switching on `Ctrl + Space`, Spotlight on `Cmd + Space`, and non-breaking spaces from `Option + Space`).
- **Customize hotkey:** Edit `VPAD_HOTKEY` in `.env` (e.g., `VPAD_HOTKEY=ctrl+alt+space` or `VPAD_HOTKEY=f8`).
- **List microphones:** `./.venv/bin/vpad --list-devices`
- **Check Python architecture:** `./.venv/bin/python -c "import platform; print(platform.machine())"`
- **Tkinter missing (Homebrew Python):** If the HUD says Tkinter is disabled, install `brew install python-tk@3.13` (matching your Python `3.X` version) or use the Python.org `universal2` installer.

#### 4. macOS Updating, LaunchAgent & Uninstalling

- **Update Vpad:**
  ```bash
  cd vpad
  git pull
  ./.venv/bin/python -m pip install -e .
  ```
- **Disable LaunchAgent / Uninstall:**
  ```bash
  ./uninstall_macos.sh
  ```
  *(Unloads `~/Library/LaunchAgents/com.vpad.agent.plist` and optionally removes `.venv`, preserving `.env` and `~/Library/Application Support/vpad`.)*

---

### Linux (X11 / Wayland)

**Compatibility & Requirements:**
- **Python 3.10 – 3.13** (`python3-venv`, `python3-tk` for floating HUD) and **Git**.
- **System helpers:** `xdotool` + `xclip` (X11) or `wl-clipboard` + `ydotool` (Wayland), and `libportaudio2` if needed:
  ```bash
  sudo apt install python3-venv python3-tk xdotool xclip libportaudio2
  ```
  *(On Wayland, optional tools `wl-clipboard`, `wtype`, or `ydotool` are also supported.)*

#### 1. Install Vpad

```bash
git clone https://github.com/MoAb786/vpad.git
cd vpad
chmod +x install_linux.sh
./install_linux.sh
```

The installer checks Python (`3.10–3.13`), Tkinter, and clipboard/paste helpers, creates `.venv`, installs dependencies, runs `compileall`, verifies `vpad --help`, and optionally binds `Ctrl + Space` on-demand in GNOME (`./setup.sh`).

#### 2. Launch Vpad

```bash
./run_vpad.sh
```

Press **`Ctrl + Space`** anywhere to dictate (`Esc` cancels).

#### 3. Background Service, Updating & Uninstalling (Linux)

- **GNOME On-Demand Toggle (zero idle RAM/CPU, Wayland & X11):**
  ```bash
  ./setup.sh
  ```
- **systemd User Service (always-on):**
  ```bash
  mkdir -p ~/.config/systemd/user
  cp vpad.service ~/.config/systemd/user/
  systemctl --user daemon-reload
  systemctl --user enable --now vpad.service
  ```
- **Update Vpad:**
  ```bash
  cd vpad
  git pull
  ./.venv/bin/python -m pip install -e .
  ```
- **Uninstall Vpad:**
  ```bash
  ./uninstall_linux.sh
  ```

---

## Optional Cloud Sync & Configuration (`.env`)

Vpad stores all dictations locally in SQLite by default:
- **Linux:** `~/.local/share/vpad/vpad.db`
- **macOS:** `~/Library/Application Support/vpad/vpad.db`
- **Windows:** `%LOCALAPPDATA%\Vpad\vpad.db`

To enable optional cloud sync with the Vpad web app, copy `.env.example` to `.env` and configure:

```env
# Optional Cloudflare Workers KV Sync
VPAD_CLOUD_URL=https://vpad.moab.workers.dev
VPAD_SYNC_TOKEN=your-sync-token

# Speech-to-Text & Hotkey Overrides
VPAD_MODEL=base.en
VPAD_HOTKEY_MODE=hybrid
# VPAD_HOTKEY=ctrl+space
# VPAD_AUDIO_DEVICE=
```

---

## Web Application (`apps/web`)

```bash
cd apps/web
npm install
npm run dev      # Local Astro dev server
npm run build    # Production static build
```

---

## Troubleshooting

| Issue | Fix |
| :--- | :--- |
| `setuptools.backends.legacy:build` error | Pull the latest `main` (`pyproject.toml` now uses `setuptools.build_meta`). |
| No microphone detected / audio error | Run `vpad --list-devices`, set `VPAD_AUDIO_DEVICE=<index>` in `.env`, and check OS Microphone privacy settings. |
| Hotkey does nothing on macOS | Grant **Input Monitoring** and **Accessibility** to Terminal/VS Code in System Settings, then restart Vpad. |
| Text not pasting on macOS | Grant **Accessibility** permission; Vpad uses `Cmd + V` via `pynput`. |
| `hf_xet` warning on first launch | Harmless warning from Hugging Face Hub; standard HTTP model download works normally. |

---

## License

MIT
