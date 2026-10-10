# Vpad — Local-First Voice Dictation & Notes

**Vpad** is a cross-platform, local-first voice dictation and notes application. Speak naturally into any app with a global shortcut, watch live transcription stream on an editorial floating HUD, and have text typed into your focused window (terminal, code editor, browser). 

All transcripts are persisted locally to an offline SQLite outbox, immediately available in an IndexedDB-cached Progressive Web App (PWA), and synchronized in real time to Supabase.

- **Live Web App:** [https://vpad.moab.workers.dev](https://vpad.moab.workers.dev)
- **Architecture:** Local Python Daemon + Astro PWA + Cloudflare Workers + Supabase PostgreSQL

---

## Key Features

1. **Local-First & Offline Speech Engine**
   - Built on `faster-whisper` (`base.en` quantized model).
   - Multi-threaded CPU decoding (< 0.5s latency). Runs completely offline with zero speech API subscriptions.
   - Non-blocking audio recorder with real-time partial streaming.

2. **Everywhere Text Injection**
   - Global shortcut: `Ctrl + Space` toggles recording.
   - Types directly into the focused application via `xdotool` or clipboard fallback.
   - Intelligent terminal detection: pastes via `Ctrl + Shift + V` in terminal windows and `Ctrl + V` elsewhere.

3. **Floating Editorial HUD Indicator**
   - Non-focus-stealing floating capsule designed with an editorial aesthetic (`#f6f2e9` canvas, dark ink border, signature coral, yellow, and mint state pills).
   - Real-time live preview of words as you speak.

4. **Installable PWA Client**
   - Built with **Astro 4**, **TypeScript**, and **Tailwind CSS**.
   - Offline-resilient IndexedDB caching.
   - Full workspace management: organize dictations and personal notes into projects.
   - Note creation, inline editing, and deletion with custom backdrop-blur modal dialogs.
   - Deployed on **Cloudflare Workers Static Assets**.

5. **Cloud Synchronization & Row-Level Security**
   - Real-time Supabase PostgreSQL synchronization.
   - Dual-mode permissions: works seamlessly for guests (local desktop sync) and authenticated cloud accounts.

---

## Repository Structure

```text
vpad/
├── apps/
│   ├── desktop/              # Python voice agent & HUD
│   │   ├── main.py           # Core agent loop & real-time streaming thread
│   │   ├── hotkey.py         # Global shortcut listener (pynput)
│   │   ├── recorder.py       # Non-blocking audio capture & buffer peek
│   │   ├── transcriber.py    # Multi-core Faster-Whisper pipeline
│   │   ├── indicator.py      # Editorial HUD window (Tkinter)
│   │   ├── injector.py       # Keystroke & clipboard injector (xdotool)
│   │   ├── database.py       # Local SQLite durable outbox (~/.local/share/vpad)
│   │   ├── sync.py           # Supabase background sync worker
│   │   └── config.py         # Environment & device configuration
│   └── web/                  # Astro PWA web client
│       ├── src/
│       │   ├── pages/        # Dashboard, Notes, Workspaces, Archive, Auth, Settings
│       │   ├── layouts/      # Base HTML shell with PWA service worker
│       │   └── lib/          # Supabase client & IndexedDB cache wrapper
│       ├── dist/             # Static export artifacts
│       ├── wrangler.jsonc    # Cloudflare Workers configuration
│       └── package.json
├── supabase/
│   └── migrations/           # PostgreSQL schemas & RLS policies (001, 002, 003)
├── vpad.service              # systemd user service unit for background auto-start
├── vpad.desktop              # Linux desktop application entry
├── pyproject.toml            # Python packaging metadata
└── README.md
```

---

## Quick Start

### 1. Web Application (PWA)

The web client is hosted at [https://vpad.moab.workers.dev](https://vpad.moab.workers.dev).

To develop or deploy locally:

```bash
cd apps/web

# Install dependencies
npm install

# Start local development server
npm run dev

# Build and deploy to Cloudflare Workers
npm run deploy
```

### 2. Desktop Voice Agent

#### Prerequisites (Linux)
```bash
sudo apt install python3-tk xdotool portaudio19-dev libasound2-dev
```

#### Running the Agent

```bash
# Run desktop agent
python3 -m apps.desktop.main
```

Press **`Ctrl + Space`** anywhere. Speak, and press **`Ctrl + Space`** again to inject text into your active app.

---

## Running in Background Without Terminal (Linux)

You do not need to open a terminal to use Vpad. You can install it as a background user service:

### Option A: systemd User Service (Auto-Start on Boot)

1. Copy the service unit to your user systemd directory:
   ```bash
   mkdir -p ~/.config/systemd/user
   cp vpad.service ~/.config/systemd/user/
   ```

2. Enable and start the service:
   ```bash
   systemctl --user daemon-reload
   systemctl --user enable --now vpad.service
   ```

3. Check service status:
   ```bash
   systemctl --user status vpad.service
   ```

### Option B: Desktop Launcher Menu

1. Copy the desktop entry to your applications folder:
   ```bash
   cp vpad.desktop ~/.local/share/applications/
   ```

2. Search for **Vpad Voice Dictation** in your application launcher (GNOME, KDE, or rofi) and launch it.

---

## Configuration (`.env`)

Create a `.env` file in the project root:

```env
# Supabase Cloud Sync
PUBLIC_SUPABASE_URL="https://your-project.supabase.co"
PUBLIC_SUPABASE_ANON_KEY="your-anon-key"
SUPABASE_URL="https://your-project.supabase.co"
SUPABASE_ANON_KEY="your-anon-key"

# Desktop Agent Settings
VPAD_HOTKEY="<ctrl>+<space>"
VPAD_MODEL_SIZE="base.en"
VPAD_DEVICE="cpu"
VPAD_COMPUTE_TYPE="int8"
VPAD_LANGUAGE="en"
```

---

## Database Migrations (Supabase)

The database schema is located in `supabase/migrations/`:
- `001_initial_schema.sql`: Base tables (`profiles`, `devices`, `projects`, `notes`, `transcriptions`).
- `002_allow_unauthenticated_transcriptions.sql`: Anonymous / guest desktop sync RLS policies.
- `003_fix_projects_notes_rls.sql`: Nullable `user_id` and open policies for workspace notes and projects.

Apply these directly in the Supabase SQL Editor or via the Supabase CLI (`supabase db push`).

---

## License

MIT
