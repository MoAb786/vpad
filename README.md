# VoiceFlow — Local-First Voice Dictation & Notes

> **Working name:** VoiceFlow. Check domain availability and trademarks before using this name commercially.

VoiceFlow is a proposed cross-platform voice dictation and notes product for developers and power users. On desktop, a user presses a configurable global shortcut, speaks naturally, and gets text inserted into the currently focused application. The transcription is saved locally first and synchronized to the user's cloud workspace in the background. An installable Progressive Web App (PWA) provides access to notes, projects, and transcription history across devices.

The guiding principle is **local first, cloud second**: local transcription and text insertion should not wait for a network request.

## Contents

- [Product goals](#product-goals)
- [Architecture overview](#architecture-overview)
- [Technology stack](#technology-stack)
- [Voice capture and transcription pipeline](#voice-capture-and-transcription-pipeline)
- [Concurrency and responsiveness](#concurrency-and-responsiveness)
- [Local-first storage and synchronization](#local-first-storage-and-synchronization)
- [PWA, desktop, and mobile behavior](#pwa-desktop-and-mobile-behavior)
- [Deployment](#deployment)
- [Security and privacy](#security-and-privacy)
- [Suggested data model](#suggested-data-model)
- [Repository structure](#repository-structure)
- [Development roadmap](#development-roadmap)
- [Business model and differentiation](#business-model-and-differentiation)
- [MVP acceptance criteria](#mvp-acceptance-criteria)
- [Known constraints](#known-constraints)

## Product goals

### MVP goals

- Global keyboard shortcut to start and stop desktop dictation.
- Microphone capture and local speech-to-text.
- Insert dictated text into the focused desktop application.
- Save transcriptions locally before attempting cloud synchronization.
- Retry pending synchronization automatically when connectivity returns.
- Installable Astro PWA for notes, projects, and transcription history.
- Supabase authentication and cloud data sync across signed-in devices.
- Support Windows and Linux first, with macOS planned.
- Keep infrastructure simple and inexpensive during validation.

### Later goals

- Developer-aware dictionaries and handling for technical terms, identifiers, and code vocabulary.
- Optional AI cleanup, formatting, summarization, and task extraction.
- Android Quick Settings tile for starting mobile dictation.
- Supported iOS shortcuts/App Intents entry points.
- Team features and paid plans, if user research validates demand.
- Optional Marimo workspace for Python experimentation and advanced analysis.

## Architecture overview

```text
                         VOICEFLOW
                             |
                +------------+-------------+
                |                          |
          Desktop agent                 PWA client
          Python                        Astro + TypeScript
                |                          |
      +---------+---------+                |
      |         |         |                |
    Hotkey    Audio    Transcription       |
      |      capture   Faster-Whisper      |
      |         |         |                |
      +---------+---------+                |
                |                          |
        Immediate text insertion           |
                |                          |
          Local persistence <--- IndexedDB cache (web)
                |                          |
          SQLite outbox                    |
                |                          |
                +------------+-------------+
                             |
                   Background synchronization
                             |
                         Supabase
                  Auth + PostgreSQL + APIs
                             |
                   Other signed-in devices
```

The desktop agent and PWA are two components of one product experience. The PWA handles notes and history; the desktop agent handles OS-level microphone capture, global hotkeys, local transcription, and text insertion. A browser-only PWA cannot reliably perform all system-wide desktop actions.

## Technology stack

| Layer | Recommended technology | Responsibility |
|---|---|---|
| Web interface | Astro + TypeScript | Lightweight notes and project UI |
| Styling | Tailwind CSS | Interface styling |
| PWA behavior | Web App Manifest + Service Worker | Installation and caching of the app shell |
| Browser-side cache | IndexedDB | Cache notes and support responsive offline UI |
| Frontend hosting | Cloudflare Pages | Host the deployed PWA |
| Cloud backend | Supabase | Authentication, database, and client APIs |
| Cloud database | PostgreSQL on Supabase | Shared, durable source of truth |
| Desktop runtime | Python | Dictation agent and OS integration |
| Global shortcut | `pynput` (validate per OS/session) | Hotkey detection |
| Microphone capture | `sounddevice` | Capture audio from the selected input device |
| Audio arrays | `numpy` | Store and prepare captured audio |
| Speech-to-text | `faster-whisper` | Local Whisper transcription |
| Worker coordination | `queue`, `threading` | Decouple audio, transcription, injection, and sync |
| Local desktop storage | SQLite (`sqlite3`) | Persist transcriptions and pending sync operations |
| Cloud access from Python | Supabase Python client or authenticated HTTPS requests | Sync local data with Supabase |
| Optional Python UI | Marimo | Developer notebooks and experiments, not the main app UI |
| Optional API server | FastAPI, only if needed later | Custom server-side logic not well served by Supabase |

Most of these tools are free to use, but always check current license terms, service quotas, and commercial-use conditions before release. Faster-Whisper has no per-transcription API fee when run locally, although the computer still incurs hardware, power, and maintenance costs. Optional hosted AI features may have usage costs.

## Voice capture and transcription pipeline

### Expected desktop flow

1. The user presses a configurable global shortcut, for example `Ctrl+Space` (make it configurable to avoid conflicts).
2. The agent starts microphone capture and visibly indicates that it is recording.
3. Pressing the shortcut again stops capture. A push-to-talk mode could be offered later.
4. Audio is passed to a Faster-Whisper model that is already loaded in memory.
5. The raw transcript is produced, with optional punctuation/formatting cleanup.
6. The transcript is inserted into the focused application using the best supported mechanism for that OS.
7. The transcript is persisted to SQLite immediately.
8. A background sync worker uploads the record when the network is available.

### Suggested Python modules

- `hotkey.py`: registers the global shortcut and triggers state changes.
- `recorder.py`: captures audio and hands complete buffers to the transcription worker.
- `transcriber.py`: owns the loaded Faster-Whisper model and converts audio to text.
- `processor.py`: applies lightweight formatting rules; optional AI editing stays separate from raw transcription.
- `injector.py`: clipboard/text insertion abstraction, with OS-specific implementations as necessary.
- `database.py`: SQLite schema, inserts, and pending-operation outbox.
- `sync.py`: background upload/download, retries, and conflict handling.
- `main.py`: starts and shuts down the application cleanly.
- `config.py`: model choice, audio device, shortcut, language, and privacy settings.

### Starter libraries

```bash
pip install pynput sounddevice numpy faster-whisper
```

Add a Supabase Python package if using its client SDK. Python's built-in `sqlite3`, `queue`, and `threading` do not need separate installation. A production app should pin tested dependency versions in a lockfile or requirements file.

### Faster-Whisper guidance

- Load the model once on startup; do not reload it for each utterance.
- Choose model size based on latency, accuracy, RAM, and CPU/GPU capability.
- Start by transcribing completed utterances; consider streaming/partial transcription only after the basic experience is reliable.
- Use language auto-detection or a user-selected language. Do not hard-code English for all users.
- Measure real-world latency and correction rate on modest hardware before selecting the default model.
- Handle missing microphone permissions/devices, model-download errors, and transcription failures gracefully.

## Concurrency and responsiveness

Avoid doing recording, transcription, UI updates, cloud requests, and text insertion in one blocking loop. A simple worker architecture is enough for the MVP:

```text
Hotkey controller
    |
    +--> recording callback --> audio queue --> transcription worker
                                              |
                                              v
                                         transcript result
                                          /            \
                                         v              v
                                  text injector     SQLite save
                                                        |
                                                        v
                                                  sync outbox
                                                        |
                                                        v
                                                background sync worker
```

Recommendations:

- Use a thread-safe queue to hand finished audio buffers to the transcription worker.
- Keep the microphone callback short; it should not run transcription or network requests.
- Persist the transcript locally before or alongside text insertion so a later injection failure does not lose the note.
- Keep cloud sync outside the critical path. A slow request must not delay inserting text locally.
- Use clear recording/transcribing/error indicators and a reliable shutdown sequence.
- Add retries with exponential backoff and avoid creating duplicate cloud records when a request succeeds but its response is lost.

## Local-first storage and synchronization

### Core rule

**Transcribe locally, insert immediately, save locally, then sync in the background.**

### Desktop offline flow

```text
Speak
  -> local transcription
  -> local text insertion
  -> SQLite save / pending outbox
  -> sync when online
  -> available on other devices
```

If the computer is offline, dictation and local history should continue to work. When connectivity returns, the synchronization worker sends pending changes to Supabase and downloads remote changes.

### Web/PWA offline flow

Use a service worker to cache the app shell and IndexedDB to cache appropriate user data. The interface can show previously cached notes offline and queue supported edits for later synchronization. Be explicit in the UI about what is cached and what is pending; a PWA should not promise that every browser feature works offline.

### Suggested synchronization record fields

```json
{
  "id": "uuid",
  "user_id": "uuid",
  "device_id": "uuid",
  "created_at": "timestamp",
  "updated_at": "timestamp",
  "sync_status": "pending",
  "version": 1
}
```

`sync_status` is primarily local metadata and does not necessarily need to be part of the cloud table. Use UUIDs generated before sync so retries are idempotent. Track sync cursors or a last-successful-sync timestamp for incremental downloads.

### Sync states

```text
pending -> syncing -> synced
                \-> failed -> retry when appropriate
```

### Conflict handling

For the first version:

- Give every note/transcription a stable UUID.
- Track `created_at` and `updated_at`.
- Use server-side authorization and timestamps where practical.
- Make uploads idempotent.
- Define an explicit policy for concurrent edits. Last-write-wins can be a simple MVP policy for notes, but it can overwrite a user's edit; consider keeping edit history or surfacing conflicts for important records.
- Do not treat client-supplied `user_id` as authorization. Enforce access with Supabase Row Level Security.

## PWA, desktop, and mobile behavior

### PWA

The Astro PWA is the main interface for:

- Notes and projects.
- Transcription history and search.
- Account and device settings.
- Sync status and pending changes.
- Editing and organizing synced records.

It can be installed from a supported browser on desktop and mobile. Installation does not grant the PWA unrestricted system-level permissions.

### Desktop agent

The desktop agent is required for a system-wide hotkey and inserting text into arbitrary focused desktop applications. Package a platform-specific installer for Windows, Linux, and eventually macOS. The installer can guide the user through microphone permissions, model downloads, and shortcut selection. The PWA and native agent may be presented as one product, but they are technically separate components.

Platform considerations:

- **Windows:** validate global hotkey and text-injection behavior in common applications.
- **Linux:** test both X11 and Wayland. Some global-hotkey and automation APIs are restricted or vary by desktop environment; support may require platform-specific integration.
- **macOS:** microphone and Accessibility permissions may be required for relevant integrations.
- **Dual boot:** Windows and Linux can use the same Supabase account, but local SQLite files and local model downloads are separate on each OS unless the user deliberately configures a shared data location.

### Android

The PWA provides notes, history, and basic dictation within the app. A custom Quick Settings tile requires a native Android integration (for example, using Android's `TileService` APIs). A tile cannot automatically grant permission to type into any app. Avoid relying on unrestricted volume-button or power-button interception.

### iOS

The PWA can provide the notes interface. For system entry points, investigate supported Shortcuts and App Intents integrations and current platform capabilities. A browser PWA cannot freely intercept the power or volume buttons or insert text into arbitrary apps.

## Deployment

### Recommended initial deployment

- **Cloudflare Pages:** deploy the Astro frontend from a Git repository.
- **Supabase:** host authentication, PostgreSQL, and cloud APIs.
- **Desktop:** run the Python voice agent locally; no always-on application server is needed for the core transcription flow.
- **Local storage:** SQLite outbox on desktop and IndexedDB caching in the PWA.

```text
Git repository
      |
      v
Cloudflare Pages ------> Astro PWA
                              |
                              | HTTPS, authenticated requests
                              v
                          Supabase
                      Auth + PostgreSQL
                              ^
                              |
                  background sync over HTTPS
                              |
                      Python desktop agent
                  Faster-Whisper + SQLite
```

### Do we need FastAPI, Render, or UptimeRobot?

Not for the initial MVP.

- Supabase already provides the initial database/auth/API layer.
- Cloudflare Pages can serve the PWA without a traditional always-on backend for a static Astro app.
- A separate FastAPI server may be added later for specialized server-side processing, webhooks, scheduled jobs, or AI orchestration.
- Render may be considered if that server is needed, but free services can sleep or have other limits; do not put such a service in the latency-critical dictation path.
- Uptime monitoring is optional operational tooling, not a way to guarantee that a free server stays awake.

Free-tier limits, inactivity policies, and pricing change. Confirm the current plans of Cloudflare and Supabase before relying on them for production use. A public production app may eventually need paid capacity, backups, support, and monitoring.

### Deployment checklist

1. Create the Astro app and push it to a Git repository.
2. Connect the repository to Cloudflare Pages and configure the build/output settings for the chosen Astro deployment mode.
3. Create a Supabase project and apply versioned SQL migrations.
4. Configure authentication, redirect URLs, and Row Level Security policies.
5. Put only public client configuration in the frontend; never expose a Supabase service-role key in the PWA or desktop client.
6. Configure environment variables in the hosting dashboard, not in committed source code.
7. Test sign-in, record creation, offline behavior, and synchronization using multiple devices.
8. Package desktop installers only after the Python agent is stable on each supported OS.

## Security and privacy

- Never expose Supabase service-role credentials in browser code or distributed clients.
- Use Supabase Row Level Security to ensure users can only access their own records.
- Use HTTPS for cloud requests.
- Keep transcription local by default; do not upload raw audio unless the user explicitly enables a feature that needs it.
- Explain microphone use clearly and show when recording is active.
- Provide a way to delete notes and transcripts from both local storage and the cloud.
- Store only necessary data and define an audio retention policy if audio files are ever retained.
- Consider OS-protected credential storage for desktop session tokens.
- Treat AI cleanup as a separate, opt-in processing mode and tell users when text will be sent to an external provider.
- Add export and account-deletion flows before a public commercial launch.

## Suggested data model

Initial Supabase tables:

- `profiles` — user preferences and profile metadata.
- `devices` — registered device metadata, without storing unnecessary device-identifying information.
- `projects` — project names and organization metadata.
- `notes` — user notes.
- `transcriptions` — completed speech-to-text records.

An optional `sync_events` table may be useful for audit/debugging, but the local outbox should be the desktop client's durable retry mechanism.

Suggested fields for a `transcriptions` row:

```text
id               UUID primary key
user_id          UUID references authenticated user
project_id       UUID nullable
source_device_id UUID nullable
text             TEXT
language         TEXT nullable
processing_mode  TEXT
created_at       TIMESTAMPTZ
updated_at       TIMESTAMPTZ
```

Enable Row Level Security and write policies for every user-owned table. Add indexes based on actual query patterns, for example by `user_id` and descending creation time. Avoid adding complex schema before the MVP demonstrates which fields are needed.

## Optional Marimo integration

Marimo is a Python notebook environment, not the main end-user PWA. Keep it optional and use it for:

- Evaluating transcription quality.
- Experimenting with prompts and cleanup.
- Exploring transcription datasets.
- Prototyping developer workflows.

If Marimo needs access to the same records, connect it to Supabase through the same authenticated/data-access rules. Do not make the main UI depend on Marimo.

## Suggested repository structure

```text
voiceflow/
├── apps/
│   ├── web/                  # Astro + TypeScript PWA
│   │   ├── src/
│   │   ├── public/
│   │   └── package.json
│   ├── desktop/              # Python voice agent
│   │   ├── main.py
│   │   ├── hotkey.py
│   │   ├── recorder.py
│   │   ├── transcriber.py
│   │   ├── processor.py
│   │   ├── injector.py
│   │   ├── database.py
│   │   ├── sync.py
│   │   └── config.py
│   ├── android/              # Later: native Quick Settings tile
│   └── marimo/               # Optional developer notebooks
├── supabase/
│   ├── migrations/
│   └── seed.sql
├── docs/
├── tests/
├── .env.example
├── README.md
└── LICENSE
```

Adapt the structure as the repository grows; do not create empty packages solely to match this diagram.

## Development roadmap

### Phase 1 — Desktop proof of concept

- Global hotkey.
- Microphone capture.
- Faster-Whisper loaded once.
- Transcription output to terminal or clipboard.

**Goal:** press a key, speak, and get usable text.

### Phase 2 — Desktop dictation

- Insert text into the focused app.
- Add recording/transcribing status and errors.
- Add worker queues and clean shutdown.
- Test Windows and Linux, including supported Linux display sessions.

**Goal:** dictated text reliably appears in another application.

### Phase 3 — Local-first persistence

- SQLite schema and durable outbox.
- Save each transcription locally.
- Retry pending sync operations safely.
- Test complete offline use.

**Goal:** no transcription is lost just because the network is unavailable.

### Phase 4 — Supabase synchronization

- Authentication and RLS.
- Cloud schema and migrations.
- Upload pending records and download remote changes.
- Handle token expiry, retries, duplicates, and conflicts.

**Goal:** a transcription created on one device appears on another after sync.

### Phase 5 — PWA and deployment

- Astro UI, notes, projects, history, search, account settings.
- IndexedDB cache and honest sync indicators.
- Cloudflare Pages deployment.
- Install and test on phone and desktop browsers.

### Phase 6 — Packaging and polish

- Windows and Linux installers.
- Startup/background behavior and permissions UX.
- Model download/setup experience.
- macOS support after validating OS integrations.

### Phase 7 — Mobile entry points and advanced features

- Android Quick Settings integration.
- Research supported iOS shortcuts/App Intents.
- Optional AI cleanup and developer-aware modes.
- Marimo experiments and team features if useful.

## Business model and differentiation

The broad voice-dictation category already has established competitors. A credible product needs a focused reason to exist, not just a different technology stack. Potential positioning:

- **Developer-first dictation:** better handling of code identifiers, technical vocabulary, commands, and software terminology.
- **Local-first privacy:** speech recognition runs on the user's own hardware by default.
- **Offline resilience:** dictation and local history continue without the internet, with automatic sync later.
- **One synchronized workspace:** notes, projects, and dictation history are available on the user's devices.

Potential monetization to validate with users:

- Free local dictation with basic personal notes.
- Paid plan for advanced sync, custom dictionaries, AI formatting, and productivity workflows.
- Team plan if teams value shared terminology, settings, or administration.

These are hypotheses, not validated market demand or pricing recommendations. Interview target users, ship a small MVP, measure retention and transcription correction rates, and test willingness to pay before investing in extensive AI/cloud infrastructure. Review trademarks and open-source licenses before commercial release.

## MVP acceptance criteria

The first useful release is ready for small-scale user testing when:

- The user can configure and trigger a global shortcut on supported Windows/Linux setups.
- Recording state is visible and the user can reliably stop recording.
- A transcription is produced locally without requiring an API key.
- The text can be inserted into a supported focused application.
- The transcript is saved locally before cloud sync is required.
- Offline transcriptions remain queued and sync after connectivity returns.
- The PWA supports login, notes, and transcription history.
- A signed-in user's records are isolated by Supabase RLS.
- A transcript created on one device becomes available on a second device after synchronization.
- Sync errors and pending changes are visible rather than silently discarded.
- The app does not upload raw microphone audio by default.

## Known constraints and risks

- Global shortcuts and text injection vary by OS. Linux Wayland sessions in particular may restrict global keyboard hooks or input automation.
- Local transcription latency and accuracy depend on the model, language, background noise, and the user's hardware.
- A PWA cannot replace a native desktop agent for unrestricted system-wide hotkeys and text insertion.
- Android Quick Settings and iOS system shortcuts require platform-specific capabilities and additional implementation work.
- Cloud sync requires careful authentication, RLS, retry, idempotency, and conflict handling.
- Offline web support is bounded by browser storage and service-worker behavior; show clear status and handle storage failures.
- “Free” hosting tiers have quotas and policies. They are suitable for prototyping, but sustained production usage may incur costs.

## Final principle

**Local transcription → immediate text insertion → local save → background cloud sync → available across devices.**

Keep the critical path local and make the cloud responsible for identity, persistence, and cross-device synchronization. Start with a reliable desktop dictation MVP and a small synchronized PWA, then expand only when user feedback justifies the added complexity.
