<div align="center">
  <img src="apps/web/public/icons/icon.svg" alt="Vpad Logo" width="72" height="72" />
  <h1>Vpad — Local-First Voice Dictation &amp; Prompt Workspace</h1>
  <p><strong>Offline multilingual Whisper dictation (<code>Ctrl + Space</code>), structured Prompt Mode (<code>F9</code>), and a local-first web productivity workspace.</strong></p>

  <p>
    <a href="https://vpad.moab.workers.dev"><img src="https://img.shields.io/badge/Live_Workspace-vpad.moab.workers.dev-FF5E4D?style=flat-square" alt="Live Workspace" /></a>
    <a href="https://github.com/MoAb786/vpad/releases/latest"><img src="https://img.shields.io/badge/Releases-Win%20%7C%20Linux%20%7C%20macOS-FFD23F?style=flat-square" alt="Releases" /></a>
    <img src="https://img.shields.io/badge/STT-faster--whisper%20%2B%20Moonshine-A8E6CF?style=flat-square" alt="STT Engine" />
    <img src="https://img.shields.io/badge/Frontend-Astro%20%2B%20TypeScript-orange?style=flat-square" alt="Frontend" />
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-black?style=flat-square" alt="MIT License" /></a>
  </p>
</div>

---

## 🚀 Live Deployments & Downloads
- **Web Workspace (PWA):** [https://vpad.moab.workers.dev](https://vpad.moab.workers.dev)
- **Download & Setup Page:** [https://vpad.moab.workers.dev/download](https://vpad.moab.workers.dev/download)
- **Standalone Releases (`.exe`, `.deb`, `.tar.gz`, `Vpad.app`):** [GitHub Releases](https://github.com/MoAb786/vpad/releases/latest)

---

## 📸 Visual Walkthrough

| Desktop Agent & Multilingual Overview | Vpad vs. Wispr Flow / Superwhisper / Otter.ai |
| :---: | :---: |
| ![Vpad Dashboard](docs/screenshots/hero.png) | ![Vpad Comparison](docs/screenshots/comparison.jpg) |
| *Local `faster-whisper` (`base` / `small` 99+ languages), `Ctrl + Space` dictation & `F9` Prompt Mode* | *100% free & open-source with offline STT, Tasks, Notes, Snippets, and Prompt Mode* |

| All-in-One Voice Workspace Tools |
| :---: |
| ![Vpad Workspace Tools](docs/screenshots/tools.jpg) |
| *Tasks & Groups Kanban, Audio File Transcriber, Snippets & Dictionary, AI Modes, Notes & History* |

---

## ✨ Key Features

- **100% Local Speech-to-Text (`faster-whisper`):** Runs offline on CPU (`int8`) with `base` / `small` (99+ languages) or `base.en` (~140 MB RAM). Audio never leaves your machine unless you enable optional cloud STT.
- **Dual Global Hotkeys:**
  - **`Ctrl + Space`** (`Ctrl + Shift + Space` on macOS) — Instant dictation into any app (VS Code, terminals, browsers, Slack, Notepad).
  - **`F9` (Prompt Mode)** — Speak rough, messy thoughts and paste a clean, structured AI prompt (`Task` / `Requirements` / `Output`) locally with zero API required.
- **Smart Post-Processing & Dictionary:** Strips hesitation fillers (`um`, `uh`), resolves spoken self-corrections (`scratch that`, `wait no`), expands custom voice snippets, and formats commands cleanly in terminal contexts.
- **All-in-One Web Workspace:**
  - **Audio File Transcriber (`/transcribe`):** Browser-local `Moonshine-Tiny`, multilingual `Whisper Base`, or optional BYO free Groq key (`whisper-large-v3-turbo`).
  - **AI Modes & Prompt Engineer (`/modes`):** Instant offline rules, browser-local `SmolLM2-360M-Instruct`, or optional BYO Groq/OpenAI key.
  - **Tasks (`/tasks`), Notes (`/notes`), Snippets (`/snippets`) & History (`/history`):** Stored locally in IndexedDB / SQLite with optional self-hosted Cloudflare KV sync.

---

## 📁 Project Structure

```text
vpad/
├── apps/
│   ├── desktop/              # Cross-platform Python desktop dictation & Prompt Mode agent
│   └── web/                  # Astro static PWA + Cloudflare Workers API (src/worker.ts)
├── packaging/                # PyInstaller spec, Inno Setup (.exe), and Linux .deb/.tar.gz scripts
├── docs/screenshots/         # README screenshots
├── tests/                    # Automated desktop unit tests (21 tests)
├── install_windows.bat       # Windows 10/11 1-command installer
├── install_macos.sh          # macOS (Apple Silicon & Intel) installer
├── install_linux.sh          # Linux (X11 & Wayland) installer
├── run_vpad.sh               # Launcher for macOS & Linux (.venv)
├── setup.sh                  # GNOME Wayland/X11 on-demand hotkey setup (0% idle CPU)
├── LICENSE                   # MIT License
└── THIRD_PARTY_NOTICES.md    # Open-source attributions
```

---

## 💻 Desktop Installation & Setup

### Option 1: All-in-One Standalone App (Web Workspace + Local Whisper, No Terminal Required)

Download the pre-built all-in-one app for your OS from [**GitHub Releases**](https://github.com/MoAb786/vpad/releases/latest):
- **Windows:** `Vpad-Setup-x64.exe` (one-click installer with optional Windows Startup) or `Vpad-Windows-x64.zip`
- **Linux:** `vpad_<version>_amd64.deb` (Ubuntu/Debian) or `vpad-linux-amd64.tar.gz`
- **macOS:** `Vpad-macOS-arm64.tar.gz` (`Vpad.app`)

Every standalone release bundles **both** the local **Vpad Web Workspace** (Notes, Tasks, History, Snippets, AI Modes, Audio File Transcriber, Settings) and the **Whisper dictation / Prompt Mode agent** (`Ctrl + Space` & `F9`) backed by the same local SQLite database (`vpad.db`). On launch, Vpad shows a loading splash while Whisper initializes, then opens your local workspace automatically. You can stay 100% local or add your Cloudflare Worker URL + Sync Key in **Settings → Desktop Agent & Cloud Shift** anytime.

---

### Option 2: Install from Source (1-Command Installers)

#### Windows (10 / 11)
**Requirements:** Python 3.10–3.13 (check *"Add python.exe to PATH"*) and Git for Windows.
```bat
git clone https://github.com/MoAb786/vpad.git
cd vpad
install_windows.bat
```
- **Launch:** `.venv\Scripts\python.exe -m apps.desktop.main` (or `.venv\Scripts\pythonw.exe` silently)
- **Hotkeys:** `Ctrl + Space` (Dictation), `F9` (Prompt Mode), `Esc` (Cancel)
- **Update:** `git pull && .venv\Scripts\python.exe -m pip install -e .`
- **Uninstall:** `uninstall_windows.bat`

#### Linux (X11 / Wayland)
**Requirements:** Python 3.10–3.13 (`python3-venv`, `python3-tk`), Git, and `xdotool` / `xclip` (X11) or `wl-clipboard` / `ydotool` (Wayland).
```bash
git clone https://github.com/MoAb786/vpad.git
cd vpad
chmod +x install_linux.sh
./install_linux.sh
```
- **Launch:** `./run_vpad.sh` (or `./setup.sh` for GNOME Wayland/X11 on-demand `Ctrl + Space` & `F9` with **0% idle CPU**)
- **Update:** `git pull && ./.venv/bin/python -m pip install -e .`
- **Uninstall:** `./uninstall_linux.sh`

#### macOS (Apple Silicon & Intel)
**Requirements:** Python 3.10–3.13 (`python.org` universal2 installer recommended) and Xcode CLI tools (`xcode-select --install`).
```bash
git clone https://github.com/MoAb786/vpad.git
cd vpad
chmod +x install_macos.sh
./install_macos.sh
```
- **Permissions:** Grant **Microphone**, **Input Monitoring**, and **Accessibility** to your Terminal/IDE in *System Settings → Privacy & Security*, then restart it.
- **Launch:** `./run_vpad.sh`
- **Hotkeys:** `Ctrl + Shift + Space` (Dictation), `F9` (Prompt Mode), `Esc` (Cancel)
- **Uninstall:** `./uninstall_macos.sh`

---

## ☁️ Self-Hosting Optional Cloud Sync

Vpad works **100% locally** out of the box. Public sync key creation is disabled on the demo deployment (`ALLOW_PUBLIC_SYNC_KEYS="false"`) to keep the demo free and fast. To sync across your own devices for free:
1. Create a Cloudflare KV namespace and set its ID in `apps/web/wrangler.jsonc`.
2. Set `ALLOW_PUBLIC_SYNC_KEYS="true"` in `wrangler.jsonc` and deploy:
   ```bash
   cd apps/web && npx wrangler deploy
   ```
3. Point `VPAD_CLOUD_URL` and `VPAD_SYNC_TOKEN` in `.env` (or the standalone Settings GUI) to your Worker URL.

---

## 📄 License & Attributions

Licensed under the [MIT License](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for open-source library attributions (`faster-whisper`, `CTranslate2`, `ONNX Runtime`, `sounddevice`, `pynput`, `Astro`, `Transformers.js`).
