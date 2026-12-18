interface AssetsFetcher {
  fetch(request: Request): Promise<Response>;
}

interface KVNamespace {
  get(key: string, type: 'json'): Promise<unknown>;
  getWithMetadata(
    key: string,
    type: 'arrayBuffer'
  ): Promise<{ value: ArrayBuffer | null; metadata: { contentType?: string } | null }>;
  put(
    key: string,
    value: string | ArrayBuffer,
    options?: { metadata?: Record<string, unknown> }
  ): Promise<void>;
  delete(key: string): Promise<void>;
}

export interface Env {
  ASSETS: AssetsFetcher;
  VPAD_KV?: KVNamespace;
  ALLOW_PUBLIC_SYNC_KEYS?: string;
}

interface TranscriptionRecord {
  id: string;
  text: string;
  language?: string;
  processing_mode?: string;
  project_id?: string | null;
  created_at: string;
  updated_at: string;
}

interface NoteRecord {
  id: string;
  title: string;
  body: string;
  project_id?: string | null;
  pinned?: boolean;
  audio_id?: string | null;
  audio_mime?: string | null;
  audio_duration_s?: number | null;
  audio_size_bytes?: number | null;
  updated_at: string;
}

interface ProjectRecord {
  id: string;
  name: string;
  created_at: string;
}

interface TaskGroupRecord {
  id: string;
  name: string;
  pinned?: boolean;
  position: number;
  sort_by?: string;
  created_at: string;
  updated_at: string;
}

interface TaskRecord {
  id: string;
  group_id: string;
  title: string;
  description?: string;
  completed?: boolean;
  position: number;
  created_at: string;
  updated_at: string;
}

interface DictionaryRecord {
  id: string;
  vocabulary: string[];
  replacements: Record<string, string>;
  snippets: Record<string, string>;
  updated_at: string;
}

interface AIModeRecord {
  id: string;
  name: string;
  description: string;
  prompt: string;
  created_at: string;
  updated_at: string;
}

interface WorkspaceStore {
  transcriptions: TranscriptionRecord[];
  notes: NoteRecord[];
  projects: ProjectRecord[];
  task_groups?: TaskGroupRecord[];
  tasks?: TaskRecord[];
  dictionary?: DictionaryRecord | null;
  ai_modes?: AIModeRecord[];
  deleted_ids: string[];
  updated_at: string;
}

const EMPTY_STORE: WorkspaceStore = {
  transcriptions: [],
  notes: [],
  projects: [],
  task_groups: [],
  tasks: [],
  dictionary: null,
  ai_modes: [],
  deleted_ids: [],
  updated_at: new Date(0).toISOString(),
};

const CORS_HEADERS: Record<string, string> = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET, POST, PUT, PATCH, DELETE, OPTIONS',
  'Access-Control-Allow-Headers': 'Content-Type, Authorization, X-Vpad-Token',
};

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'no-store',
      ...CORS_HEADERS,
    },
  });
}

async function resolveNamespaceKey(request: Request): Promise<string> {
  const token =
    request.headers.get('X-Vpad-Token')?.trim() ||
    request.headers.get('Authorization')?.replace(/^Bearer\s+/i, '').trim() ||
    '';

  if (!token) {
    return 'vpad:ns:default:store';
  }
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(token));
  const hex = Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('')
    .slice(0, 24);
  return `vpad:ns:${hex}:store`;
}

function resolveAudioKey(nsKey: string, audioId: string): string {
  const prefix = nsKey.replace(/:store$/, '');
  return `${prefix}:audio:${encodeURIComponent(audioId)}`;
}

const MAX_AUDIO_BYTES = 10 * 1024 * 1024; // 10 MiB per note audio clip

async function readStore(kv: KVNamespace, key: string): Promise<WorkspaceStore> {
  const raw = await kv.get(key, 'json');
  if (!raw || typeof raw !== 'object') {
    return { ...EMPTY_STORE, transcriptions: [], notes: [], projects: [], deleted_ids: [] };
  }
  const obj = raw as Partial<WorkspaceStore>;
  return {
    transcriptions: Array.isArray(obj.transcriptions) ? obj.transcriptions : [],
    notes: Array.isArray(obj.notes) ? obj.notes : [],
    projects: Array.isArray(obj.projects) ? obj.projects : [],
    task_groups: Array.isArray(obj.task_groups) ? obj.task_groups : [],
    tasks: Array.isArray(obj.tasks) ? obj.tasks : [],
    dictionary: obj.dictionary && typeof obj.dictionary === 'object' ? obj.dictionary : null,
    ai_modes: Array.isArray(obj.ai_modes) ? obj.ai_modes : [],
    deleted_ids: Array.isArray(obj.deleted_ids) ? obj.deleted_ids : [],
    updated_at: typeof obj.updated_at === 'string' ? obj.updated_at : new Date().toISOString(),
  };
}

async function writeStore(kv: KVNamespace, key: string, store: WorkspaceStore): Promise<void> {
  store.updated_at = new Date().toISOString();
  // Keep deleted_ids bounded to last 500 tombstones
  if (store.deleted_ids.length > 500) {
    store.deleted_ids = store.deleted_ids.slice(-500);
  }
  await kv.put(key, JSON.stringify(store));
}

function upsertById<T extends { id: string }>(arr: T[], item: T): T[] {
  const idx = arr.findIndex((x) => x.id === item.id);
  if (idx >= 0) {
    const next = [...arr];
    next[idx] = { ...next[idx], ...item };
    return next;
  }
  return [item, ...arr];
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);

    if (!url.pathname.startsWith('/api/')) {
      return env.ASSETS.fetch(request);
    }

    if (request.method === 'OPTIONS') {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    if (url.pathname === '/api/health') {
      return jsonResponse({
        ok: true,
        backend: env.VPAD_KV ? 'cloudflare-kv' : 'unconfigured',
        max_value_bytes: 25 * 1024 * 1024,
      });
    }

    if (!env.VPAD_KV) {
      return jsonResponse(
        { error: 'VPAD_KV namespace is not bound in wrangler.jsonc' },
        503
      );
    }

    const kv = env.VPAD_KV;
    const nsKey = await resolveNamespaceKey(request);

    if (
      env.ALLOW_PUBLIC_SYNC_KEYS === 'false' &&
      request.method !== 'GET' &&
      request.method !== 'HEAD'
    ) {
      const existing = await kv.get(nsKey, 'json');
      if (existing === null) {
        return jsonResponse(
          {
            error:
              'Public cloud sync keys are disabled on this instance. Vpad runs 100% locally in your browser, or deploy your own free Cloudflare Worker (npx wrangler deploy) for personal sync.',
          },
          403
        );
      }
    }

    // Full state snapshot or bulk merge sync
    if (url.pathname === '/api/sync') {
      const store = await readStore(kv, nsKey);

      if (request.method === 'GET') {
        return jsonResponse(store);
      }

      if (request.method === 'POST') {
        const body = (await request.json().catch(() => ({}))) as {
          transcriptions?: TranscriptionRecord[];
          notes?: NoteRecord[];
          projects?: ProjectRecord[];
          task_groups?: TaskGroupRecord[];
          tasks?: TaskRecord[];
          dictionary?: DictionaryRecord;
          ai_modes?: AIModeRecord[];
          delete_ids?: string[];
        };

        const deletedSet = new Set(store.deleted_ids);
        if (Array.isArray(body.delete_ids)) {
          for (const id of body.delete_ids) {
            if (typeof id === 'string' && id) deletedSet.add(id);
          }
          const removedAudioIds = store.notes
            .filter((n) => deletedSet.has(n.id) && n.audio_id)
            .map((n) => n.audio_id as string);
          if (removedAudioIds.length > 0) {
            await Promise.allSettled(
              removedAudioIds.map((aid) => kv.delete(resolveAudioKey(nsKey, aid)))
            );
          }
          store.transcriptions = store.transcriptions.filter((t) => !deletedSet.has(t.id));
          store.notes = store.notes.filter((n) => !deletedSet.has(n.id));
          store.projects = store.projects.filter((p) => !deletedSet.has(p.id));
          store.task_groups = (store.task_groups || []).filter((g) => !deletedSet.has(g.id));
          store.tasks = (store.tasks || []).filter((t) => !deletedSet.has(t.id) && !deletedSet.has(t.group_id));
          store.ai_modes = (store.ai_modes || []).filter((m) => !deletedSet.has(m.id));
        }

        if (Array.isArray(body.transcriptions)) {
          for (const t of body.transcriptions) {
            if (t?.id && typeof t.text === 'string' && !deletedSet.has(t.id)) {
              store.transcriptions = upsertById(store.transcriptions, {
                id: t.id,
                text: t.text,
                language: t.language || 'en',
                processing_mode: t.processing_mode || 'local',
                project_id: t.project_id ?? null,
                created_at: t.created_at || new Date().toISOString(),
                updated_at: t.updated_at || new Date().toISOString(),
              });
            }
          }
          store.transcriptions.sort((a, b) => b.created_at.localeCompare(a.created_at));
        }

        if (Array.isArray(body.notes)) {
          for (const n of body.notes) {
            if (n?.id && !deletedSet.has(n.id)) {
              store.notes = upsertById(store.notes, {
                id: n.id,
                title: n.title || 'Untitled Note',
                body: n.body || '',
                project_id: n.project_id ?? null,
                pinned: Boolean(n.pinned),
                audio_id: n.audio_id ?? null,
                audio_mime: n.audio_mime ?? null,
                audio_duration_s: n.audio_duration_s ?? null,
                audio_size_bytes: n.audio_size_bytes ?? null,
                updated_at: n.updated_at || new Date().toISOString(),
              });
            }
          }
          store.notes.sort((a, b) => b.updated_at.localeCompare(a.updated_at));
        }

        if (Array.isArray(body.projects)) {
          for (const p of body.projects) {
            if (p?.id && p.name && !deletedSet.has(p.id)) {
              store.projects = upsertById(store.projects, {
                id: p.id,
                name: p.name,
                created_at: p.created_at || new Date().toISOString(),
              });
            }
          }
        }

        if (Array.isArray(body.task_groups)) {
          let groups = store.task_groups || [];
          for (const g of body.task_groups) {
            if (g?.id && g.name && !deletedSet.has(g.id)) {
              groups = upsertById(groups, {
                id: g.id,
                name: g.name,
                pinned: Boolean(g.pinned),
                position: typeof g.position === 'number' ? g.position : 0,
                sort_by: g.sort_by || 'manual',
                created_at: g.created_at || new Date().toISOString(),
                updated_at: g.updated_at || new Date().toISOString(),
              });
            }
          }
          store.task_groups = groups;
        }

        if (Array.isArray(body.tasks)) {
          let tasks = store.tasks || [];
          for (const t of body.tasks) {
            if (t?.id && t.group_id && typeof t.title === 'string' && !deletedSet.has(t.id) && !deletedSet.has(t.group_id)) {
              tasks = upsertById(tasks, {
                id: t.id,
                group_id: t.group_id,
                title: t.title,
                description: t.description || '',
                completed: Boolean(t.completed),
                position: typeof t.position === 'number' ? t.position : 0,
                created_at: t.created_at || new Date().toISOString(),
                updated_at: t.updated_at || new Date().toISOString(),
              });
            }
          }
          store.tasks = tasks;
        }

        if (body.dictionary && typeof body.dictionary === 'object') {
          const d = body.dictionary;
          store.dictionary = {
            id: 'default',
            vocabulary: Array.isArray(d.vocabulary) ? d.vocabulary.map(String) : [],
            replacements: d.replacements && typeof d.replacements === 'object' ? d.replacements : {},
            snippets: d.snippets && typeof d.snippets === 'object' ? d.snippets : {},
            updated_at: d.updated_at || new Date().toISOString(),
          };
        }

        if (Array.isArray(body.ai_modes)) {
          let modes = store.ai_modes || [];
          for (const m of body.ai_modes) {
            if (m?.id && m.name && !deletedSet.has(m.id)) {
              modes = upsertById(modes, {
                id: m.id,
                name: m.name,
                description: m.description || '',
                prompt: m.prompt || '',
                created_at: m.created_at || new Date().toISOString(),
                updated_at: m.updated_at || new Date().toISOString(),
              });
            }
          }
          store.ai_modes = modes;
        }

        store.deleted_ids = Array.from(deletedSet);
        await writeStore(kv, nsKey, store);
        return jsonResponse(store);
      }
    }

    // Transcriptions CRUD
    if (url.pathname === '/api/transcriptions') {
      const store = await readStore(kv, nsKey);
      if (request.method === 'GET') {
        return jsonResponse({ data: store.transcriptions });
      }
      if (request.method === 'POST') {
        const item = (await request.json()) as TranscriptionRecord;
        if (!item?.id || typeof item.text !== 'string') {
          return jsonResponse({ error: 'Invalid transcription payload' }, 400);
        }
        store.deleted_ids = store.deleted_ids.filter((id) => id !== item.id);
        store.transcriptions = upsertById(store.transcriptions, {
          ...item,
          created_at: item.created_at || new Date().toISOString(),
          updated_at: item.updated_at || new Date().toISOString(),
        });
        store.transcriptions.sort((a, b) => b.created_at.localeCompare(a.created_at));
        await writeStore(kv, nsKey, store);
        return jsonResponse({ ok: true, data: item });
      }
      if (request.method === 'DELETE') {
        store.deleted_ids.push(...store.transcriptions.map((t) => t.id));
        store.transcriptions = [];
        await writeStore(kv, nsKey, store);
        return jsonResponse({ ok: true });
      }
    }

    if (url.pathname.startsWith('/api/transcriptions/')) {
      const id = decodeURIComponent(url.pathname.slice('/api/transcriptions/'.length));
      const store = await readStore(kv, nsKey);
      if (request.method === 'PATCH') {
        const patch = (await request.json()) as Partial<TranscriptionRecord>;
        store.transcriptions = store.transcriptions.map((t) =>
          t.id === id ? { ...t, ...patch, updated_at: new Date().toISOString() } : t
        );
        await writeStore(kv, nsKey, store);
        return jsonResponse({ ok: true });
      }
      if (request.method === 'DELETE') {
        store.transcriptions = store.transcriptions.filter((t) => t.id !== id);
        if (!store.deleted_ids.includes(id)) store.deleted_ids.push(id);
        await writeStore(kv, nsKey, store);
        return jsonResponse({ ok: true });
      }
    }

    // Notes CRUD
    if (url.pathname === '/api/notes') {
      const store = await readStore(kv, nsKey);
      if (request.method === 'GET') {
        return jsonResponse({ data: store.notes });
      }
      if (request.method === 'POST') {
        const item = (await request.json()) as NoteRecord;
        if (!item?.id) {
          return jsonResponse({ error: 'Invalid note payload' }, 400);
        }
        store.deleted_ids = store.deleted_ids.filter((id) => id !== item.id);
        store.notes = upsertById(store.notes, {
          id: item.id,
          title: item.title || 'Untitled Note',
          body: item.body || '',
          project_id: item.project_id ?? null,
          audio_id: item.audio_id ?? null,
          audio_mime: item.audio_mime ?? null,
          audio_duration_s: item.audio_duration_s ?? null,
          audio_size_bytes: item.audio_size_bytes ?? null,
          pinned: Boolean(item.pinned),
          updated_at: item.updated_at || new Date().toISOString(),
        });
        store.notes.sort((a, b) => b.updated_at.localeCompare(a.updated_at));
        await writeStore(kv, nsKey, store);
        return jsonResponse({ ok: true, data: item });
      }
    }

    if (url.pathname.startsWith('/api/notes/')) {
      const id = decodeURIComponent(url.pathname.slice('/api/notes/'.length));
      const store = await readStore(kv, nsKey);
      if (request.method === 'DELETE') {
        const target = store.notes.find((n) => n.id === id);
        if (target?.audio_id) {
          await kv.delete(resolveAudioKey(nsKey, target.audio_id));
        }
        store.notes = store.notes.filter((n) => n.id !== id);
        if (!store.deleted_ids.includes(id)) store.deleted_ids.push(id);
        await writeStore(kv, nsKey, store);
        return jsonResponse({ ok: true });
      }
    }

    // Audio blob CRUD (stored as separate KV keys to keep /api/sync fast)
    if (url.pathname.startsWith('/api/audio/')) {
      const audioId = decodeURIComponent(url.pathname.slice('/api/audio/'.length));
      if (!audioId || audioId.includes('/')) {
        return jsonResponse({ error: 'Invalid audio id' }, 400);
      }
      const audioKey = resolveAudioKey(nsKey, audioId);

      if (request.method === 'GET') {
        const { value, metadata } = await kv.getWithMetadata(audioKey, 'arrayBuffer');
        if (!value) {
          return jsonResponse({ error: 'Audio not found' }, 404);
        }
        return new Response(value, {
          status: 200,
          headers: {
            'Content-Type': metadata?.contentType || 'audio/webm',
            'Cache-Control': 'private, max-age=31536000',
            ...CORS_HEADERS,
          },
        });
      }

      if (request.method === 'PUT') {
        const buf = await request.arrayBuffer();
        if (!buf.byteLength) {
          return jsonResponse({ error: 'Empty audio payload' }, 400);
        }
        if (buf.byteLength > MAX_AUDIO_BYTES) {
          return jsonResponse({ error: 'Audio exceeds 10 MiB limit' }, 413);
        }
        const contentType = request.headers.get('Content-Type') || 'audio/webm';
        await kv.put(audioKey, buf, { metadata: { contentType } });
        return jsonResponse({ ok: true, id: audioId, size_bytes: buf.byteLength });
      }

      if (request.method === 'DELETE') {
        await kv.delete(audioKey);
        return jsonResponse({ ok: true });
      }
    }

    // Projects CRUD
    if (url.pathname === '/api/projects') {
      const store = await readStore(kv, nsKey);
      if (request.method === 'GET') {
        return jsonResponse({ data: store.projects });
      }
      if (request.method === 'POST') {
        const item = (await request.json()) as ProjectRecord;
        if (!item?.id || !item.name?.trim()) {
          return jsonResponse({ error: 'Invalid project payload' }, 400);
        }
        store.deleted_ids = store.deleted_ids.filter((id) => id !== item.id);
        store.projects = upsertById(store.projects, {
          id: item.id,
          name: item.name.trim(),
          created_at: item.created_at || new Date().toISOString(),
        });
        await writeStore(kv, nsKey, store);
        return jsonResponse({ ok: true, data: item });
      }
    }

    if (url.pathname.startsWith('/api/projects/')) {
      const id = decodeURIComponent(url.pathname.slice('/api/projects/'.length));
      const store = await readStore(kv, nsKey);
      if (request.method === 'DELETE') {
        store.projects = store.projects.filter((p) => p.id !== id);
        store.notes = store.notes.map((n) => (n.project_id === id ? { ...n, project_id: null } : n));
        store.transcriptions = store.transcriptions.map((t) =>
          t.project_id === id ? { ...t, project_id: null } : t
        );
        if (!store.deleted_ids.includes(id)) store.deleted_ids.push(id);
        await writeStore(kv, nsKey, store);
        return jsonResponse({ ok: true });
      }
    }

    return jsonResponse({ error: 'Not found' }, 404);
  },
};
