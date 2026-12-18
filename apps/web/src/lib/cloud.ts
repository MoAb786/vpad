/**
 * cloud.ts — Local-first synchronization client backed by Cloudflare Workers KV (`/api/*`).
 *
 * Guarantees:
 * - Reads always resolve locally from IndexedDB immediately; remote sync runs with bounded timeout.
 * - Writes commit to IndexedDB first so the UI never freezes when offline or running static preview.
 * - Uses an optional personal Sync Key (`localStorage['vpad_sync_token']`) to isolate KV namespaces.
 */
import {
  cacheAIMode,
  cacheAIModes,
  cacheAudioBlob,
  cacheDictionary,
  cacheNote,
  cacheProject,
  cacheProjects,
  cacheTask,
  cacheTaskGroup,
  cacheTaskGroups,
  cacheTasks,
  cacheTranscriptions,
  clearCachedTranscriptions,
  deleteCachedAIMode,
  deleteCachedAudioBlob,
  deleteCachedNote,
  deleteCachedProject,
  deleteCachedTask,
  deleteCachedTaskGroup,
  deleteCachedTranscription,
  getCachedAIModes,
  getCachedAudioBlob,
  getCachedDictionary,
  getCachedNotes,
  getCachedProjects,
  getCachedTaskGroups,
  getCachedTasks,
  getCachedTranscriptions,
  getPendingAudioBlobs,
  type CachedAIMode,
  type CachedAudioBlob,
  type CachedDictionary,
  type CachedNote,
  type CachedProject,
  type CachedTask,
  type CachedTaskGroup,
  type CachedTranscription,
  type TaskGroupSort,
} from './idb';

const TOKEN_STORAGE_KEY = 'vpad_sync_token';
const DELETED_IDS_KEY = 'vpad_pending_deletes';
const RETENTION_STORAGE_KEY = 'vpad_retention_days';

export type RetentionPolicy = '7' | '14' | 'never';

export function getRetentionPolicy(onlineMode: boolean): RetentionPolicy {
  if (typeof window === 'undefined') return onlineMode ? '14' : 'never';
  const raw = localStorage.getItem(RETENTION_STORAGE_KEY);
  if (raw === '7' || raw === '14') return raw;
  if (raw === 'never' && !onlineMode) return 'never';
  return onlineMode ? '14' : 'never';
}

export function setRetentionPolicy(policy: RetentionPolicy, onlineMode: boolean): RetentionPolicy {
  const effective: RetentionPolicy = onlineMode && policy === 'never' ? '14' : policy;
  if (typeof window !== 'undefined') {
    localStorage.setItem(RETENTION_STORAGE_KEY, effective);
  }
  return effective;
}

export async function pruneExpiredTranscriptions(onlineMode: boolean): Promise<number> {
  const policy = getRetentionPolicy(onlineMode);
  if (policy === 'never') return 0;

  const days = policy === '7' ? 7 : 14;
  const cutoffMs = Date.now() - days * 24 * 60 * 60 * 1000;
  const all = await getCachedTranscriptions(500);
  const expired = all.filter((t) => {
    const ts = Date.parse(t.created_at);
    return Number.isFinite(ts) && ts < cutoffMs;
  });
  if (expired.length === 0) return 0;

  for (const item of expired) {
    await deleteTranscriptionLocalFirst(item.id);
  }
  return expired.length;
}

export function getSyncToken(): string {
  if (typeof window === 'undefined') return '';
  return localStorage.getItem(TOKEN_STORAGE_KEY) || '';
}

export function setSyncToken(token: string): void {
  if (typeof window === 'undefined') return;
  const clean = token.trim();
  if (clean) {
    localStorage.setItem(TOKEN_STORAGE_KEY, clean);
  } else {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export function escapeHtml(str: string): string {
  return String(str)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function getPendingDeletes(): string[] {
  try {
    const raw = localStorage.getItem(DELETED_IDS_KEY);
    return raw ? (JSON.parse(raw) as string[]) : [];
  } catch {
    return [];
  }
}

function addPendingDelete(id: string): void {
  try {
    const current = new Set(getPendingDeletes());
    current.add(id);
    localStorage.setItem(DELETED_IDS_KEY, JSON.stringify(Array.from(current)));
  } catch {}
}

function clearPendingDeletes(ids: string[]): void {
  try {
    const rm = new Set(ids);
    const remaining = getPendingDeletes().filter((id) => !rm.has(id));
    localStorage.setItem(DELETED_IDS_KEY, JSON.stringify(remaining));
  } catch {}
}

async function apiFetch<T>(path: string, init: RequestInit = {}, timeoutMs = 3500): Promise<T | null> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const token = getSyncToken();
  const headers: Record<string, string> = {
    ...(init.headers as Record<string, string> | undefined),
  };
  if (init.body && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }
  if (token) {
    headers['X-Vpad-Token'] = token;
  }

  try {
    const res = await fetch(path, { ...init, headers, signal: controller.signal });
    if (!res.ok) return null;
    const ct = res.headers.get('content-type') || '';
    if (!ct.includes('application/json')) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

export interface SyncStatusInfo {
  available: boolean;
  backend: 'cloudflare-kv' | 'local-sqlite' | 'local-only';
  desktop?: boolean;
}

export async function checkCloudHealth(): Promise<SyncStatusInfo> {
  const res = await apiFetch<{ ok?: boolean; backend?: string; desktop?: boolean }>('/api/health', {}, 2000);
  if (res?.ok && res.backend === 'cloudflare-kv') {
    return { available: true, backend: 'cloudflare-kv', desktop: Boolean(res.desktop) };
  }
  if (res?.ok && res.backend === 'local-sqlite') {
    return { available: true, backend: 'local-sqlite', desktop: Boolean(res.desktop) };
  }
  return { available: false, backend: 'local-only' };
}

/**
 * Bi-directional reconciliation with Cloudflare KV (`/api/sync`).
 * Pushes any locally pending records/deletions and pulls remote state into IndexedDB.
 */
export async function syncWithCloud(): Promise<boolean> {
  const [localTrans, localNotes, localProjects, localGroups, localTasks, localDict, localModes] = await Promise.all([
    getCachedTranscriptions(200),
    getCachedNotes(),
    getCachedProjects(),
    getCachedTaskGroups(),
    getCachedTasks(),
    getCachedDictionary(),
    getCachedAIModes(),
  ]);
  const pendingTrans = localTrans.filter((t) => t.sync_status === 'pending');
  const pendingNotes = localNotes.filter((n) => n.sync_status === 'pending');
  const pendingProjects = localProjects.filter((p) => p.sync_status === 'pending');
  const pendingGroups = localGroups.filter((g) => g.sync_status === 'pending');
  const pendingTasks = localTasks.filter((t) => t.sync_status === 'pending');
  const pendingDict = localDict && localDict.sync_status === 'pending' ? localDict : undefined;
  const pendingModes = localModes.filter((m) => m.sync_status === 'pending');
  const pendingDeletes = getPendingDeletes();

  const hasPending =
    pendingTrans.length > 0 ||
    pendingNotes.length > 0 ||
    pendingProjects.length > 0 ||
    pendingGroups.length > 0 ||
    pendingTasks.length > 0 ||
    Boolean(pendingDict) ||
    pendingModes.length > 0 ||
    pendingDeletes.length > 0;

  const remote = await apiFetch<{
    transcriptions?: CachedTranscription[];
    notes?: CachedNote[];
    projects?: CachedProject[];
    task_groups?: CachedTaskGroup[];
    tasks?: CachedTask[];
    dictionary?: CachedDictionary | null;
    ai_modes?: CachedAIMode[];
    deleted_ids?: string[];
  }>(
    '/api/sync',
    hasPending
      ? {
          method: 'POST',
          body: JSON.stringify({
            transcriptions: pendingTrans,
            notes: pendingNotes,
            projects: pendingProjects,
            task_groups: pendingGroups,
            tasks: pendingTasks,
            ...(pendingDict ? { dictionary: pendingDict } : {}),
            ai_modes: pendingModes,
            delete_ids: pendingDeletes,
          }),
        }
      : { method: 'GET' }
  );

  if (!remote) return false;

  if (pendingDeletes.length > 0) {
    clearPendingDeletes(pendingDeletes);
  }

  const remoteDeleted = new Set(remote.deleted_ids || []);
  for (const id of remoteDeleted) {
    await deleteCachedTranscription(id);
    await deleteCachedNote(id);
    await deleteCachedProject(id);
    await deleteCachedTaskGroup(id);
    await deleteCachedTask(id);
    await deleteCachedAIMode(id);
  }

  if (Array.isArray(remote.transcriptions) && remote.transcriptions.length > 0) {
    await cacheTranscriptions(
      remote.transcriptions.map((t) => ({ ...t, sync_status: 'synced' as const }))
    );
  }
  if (Array.isArray(remote.notes) && remote.notes.length > 0) {
    for (const n of remote.notes) {
      await cacheNote({ ...n, sync_status: 'synced' });
    }
  }
  if (Array.isArray(remote.projects) && remote.projects.length > 0) {
    await cacheProjects(
      remote.projects.map((p) => ({ ...p, sync_status: 'synced' as const }))
    );
  }
  if (Array.isArray(remote.task_groups) && remote.task_groups.length > 0) {
    await cacheTaskGroups(
      remote.task_groups.map((g) => ({ ...g, sync_status: 'synced' as const }))
    );
  }
  if (Array.isArray(remote.tasks) && remote.tasks.length > 0) {
    await cacheTasks(
      remote.tasks.map((t) => ({ ...t, sync_status: 'synced' as const }))
    );
  }
  if (remote.dictionary && typeof remote.dictionary === 'object') {
    await cacheDictionary({
      id: 'default',
      vocabulary: Array.isArray(remote.dictionary.vocabulary) ? remote.dictionary.vocabulary : [],
      replacements: remote.dictionary.replacements || {},
      snippets: remote.dictionary.snippets || {},
      updated_at: remote.dictionary.updated_at || new Date().toISOString(),
      sync_status: 'synced',
    });
  }
  if (Array.isArray(remote.ai_modes) && remote.ai_modes.length > 0) {
    await cacheAIModes(
      remote.ai_modes.map((m) => ({ ...m, sync_status: 'synced' as const }))
    );
  }

  // Push any pending local audio blobs
  const pendingAudio = await getPendingAudioBlobs();
  for (const entry of pendingAudio) {
    const ok = await uploadAudioBlob(entry);
    if (ok) {
      await cacheAudioBlob({ ...entry, sync_status: 'synced' });
    }
  }

  await pruneExpiredTranscriptions(true);

  return true;
}

async function uploadAudioBlob(entry: CachedAudioBlob): Promise<boolean> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 15000);
  const headers: Record<string, string> = {
    'Content-Type': entry.mime || 'audio/webm',
  };
  const token = getSyncToken();
  if (token) headers['X-Vpad-Token'] = token;

  try {
    const res = await fetch(`/api/audio/${encodeURIComponent(entry.id)}`, {
      method: 'PUT',
      headers,
      body: entry.blob,
      signal: controller.signal,
    });
    return res.ok;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}

export async function saveAudioLocalFirst(
  id: string,
  blob: Blob,
  mime: string,
  durationS: number
): Promise<CachedAudioBlob> {
  const entry: CachedAudioBlob = {
    id,
    blob,
    mime: mime || blob.type || 'audio/webm',
    duration_s: durationS,
    size_bytes: blob.size,
    sync_status: 'pending',
  };
  await cacheAudioBlob(entry);

  void uploadAudioBlob(entry).then(async (ok) => {
    if (ok) {
      await cacheAudioBlob({ ...entry, sync_status: 'synced' });
    }
  });

  return entry;
}

export async function loadAudioBlob(id: string): Promise<Blob | null> {
  const cached = await getCachedAudioBlob(id);
  if (cached?.blob) return cached.blob;

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 10000);
  const headers: Record<string, string> = {};
  const token = getSyncToken();
  if (token) headers['X-Vpad-Token'] = token;

  try {
    const res = await fetch(`/api/audio/${encodeURIComponent(id)}`, {
      headers,
      signal: controller.signal,
    });
    if (!res.ok) return null;
    const blob = await res.blob();
    const mime = res.headers.get('Content-Type') || blob.type || 'audio/webm';
    await cacheAudioBlob({
      id,
      blob,
      mime,
      duration_s: 0,
      size_bytes: blob.size,
      sync_status: 'synced',
    });
    return blob;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

export async function deleteAudioLocalFirst(id: string): Promise<void> {
  await deleteCachedAudioBlob(id);
  void apiFetch(`/api/audio/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

export async function saveNoteLocalFirst(
  note: Omit<CachedNote, 'sync_status' | 'id' | 'updated_at'> & { id?: string; updated_at?: string }
): Promise<CachedNote> {
  const fullNote: Omit<CachedNote, 'sync_status'> = {
    ...note,
    id: note.id || crypto.randomUUID(),
    updated_at: note.updated_at || new Date().toISOString(),
  };
  const pendingNote: CachedNote = { ...fullNote, sync_status: 'pending' };
  await cacheNote(pendingNote);

  // Fire-and-sync cleanly in background/bounded call
  void apiFetch('/api/notes', {
    method: 'POST',
    body: JSON.stringify(fullNote),
  }).then(async (res) => {
    if (res) {
      await cacheNote({ ...fullNote, sync_status: 'synced' });
    }
  });

  return pendingNote;
}

export async function deleteNoteLocalFirst(id: string, audioId?: string | null): Promise<void> {
  await deleteCachedNote(id);
  if (audioId) {
    await deleteCachedAudioBlob(audioId);
  }
  addPendingDelete(id);
  void apiFetch(`/api/notes/${encodeURIComponent(id)}`, { method: 'DELETE' }).then((res) => {
    if (res) clearPendingDeletes([id]);
  });
}

export async function saveProjectLocalFirst(name: string): Promise<CachedProject> {
  const project: CachedProject = {
    id: crypto.randomUUID(),
    name: name.trim(),
    created_at: new Date().toISOString(),
    sync_status: 'pending',
  };
  await cacheProject(project);

  void apiFetch('/api/projects', {
    method: 'POST',
    body: JSON.stringify(project),
  }).then(async (res) => {
    if (res) {
      await cacheProject({ ...project, sync_status: 'synced' });
    }
  });

  return project;
}

export async function deleteProjectLocalFirst(id: string): Promise<void> {
  await deleteCachedProject(id);
  addPendingDelete(id);

  // Unlink project_id in local notes and transcriptions
  const notes = await getCachedNotes();
  for (const n of notes) {
    if (n.project_id === id) {
      await cacheNote({ ...n, project_id: null });
    }
  }
  const trans = await getCachedTranscriptions(200);
  const affected = trans.filter((t) => t.project_id === id).map((t) => ({ ...t, project_id: null }));
  if (affected.length > 0) {
    await cacheTranscriptions(affected);
  }

  void apiFetch(`/api/projects/${encodeURIComponent(id)}`, { method: 'DELETE' }).then((res) => {
    if (res) clearPendingDeletes([id]);
  });
}

export async function assignTranscriptionProjectLocalFirst(
  transcriptId: string,
  projectId: string | null
): Promise<void> {
  const all = await getCachedTranscriptions(200);
  const item = all.find((t) => t.id === transcriptId);
  if (item) {
    await cacheTranscriptions([{ ...item, project_id: projectId, sync_status: 'pending' }]);
  }
  void apiFetch(`/api/transcriptions/${encodeURIComponent(transcriptId)}`, {
    method: 'PATCH',
    body: JSON.stringify({ project_id: projectId }),
  }).then(async (res) => {
    if (res && item) {
      await cacheTranscriptions([{ ...item, project_id: projectId, sync_status: 'synced' }]);
    }
  });
}

export async function deleteTranscriptionLocalFirst(id: string): Promise<void> {
  await deleteCachedTranscription(id);
  addPendingDelete(id);
  void apiFetch(`/api/transcriptions/${encodeURIComponent(id)}`, { method: 'DELETE' }).then((res) => {
    if (res) clearPendingDeletes([id]);
  });
}

export async function clearAllTranscriptionsLocalFirst(): Promise<void> {
  const items = await getCachedTranscriptions(500);
  for (const item of items) {
    addPendingDelete(item.id);
  }
  await clearCachedTranscriptions();
  void apiFetch('/api/transcriptions', { method: 'DELETE' }).then((res) => {
    if (res) clearPendingDeletes(items.map((i) => i.id));
  });
}

export async function saveTaskGroupLocalFirst(input: {
  id?: string;
  name: string;
  pinned?: boolean;
  position: number;
  sort_by?: TaskGroupSort;
  created_at?: string;
}): Promise<CachedTaskGroup> {
  const now = new Date().toISOString();
  const group: CachedTaskGroup = {
    id: input.id || crypto.randomUUID(),
    name: input.name.trim() || 'Untitled Group',
    pinned: Boolean(input.pinned),
    position: input.position,
    sort_by: input.sort_by || 'manual',
    created_at: input.created_at || now,
    updated_at: now,
    sync_status: 'pending',
  };
  await cacheTaskGroup(group);

  void apiFetch('/api/sync', {
    method: 'POST',
    body: JSON.stringify({ task_groups: [group] }),
  }).then(async (res) => {
    if (res) await cacheTaskGroup({ ...group, sync_status: 'synced' });
  });

  return group;
}

export async function saveTaskGroupsBatchLocalFirst(groups: CachedTaskGroup[]): Promise<void> {
  if (!groups.length) return;
  const now = new Date().toISOString();
  const pending = groups.map((g) => ({ ...g, updated_at: now, sync_status: 'pending' as const }));
  await cacheTaskGroups(pending);

  void apiFetch('/api/sync', {
    method: 'POST',
    body: JSON.stringify({ task_groups: pending }),
  }).then(async (res) => {
    if (res) {
      await cacheTaskGroups(pending.map((g) => ({ ...g, sync_status: 'synced' as const })));
    }
  });
}

export async function deleteTaskGroupLocalFirst(groupId: string): Promise<void> {
  await deleteCachedTaskGroup(groupId);
  addPendingDelete(groupId);

  const allTasks = await getCachedTasks();
  const childIds = allTasks.filter((t) => t.group_id === groupId).map((t) => t.id);
  for (const tid of childIds) {
    await deleteCachedTask(tid);
    addPendingDelete(tid);
  }

  const deleteIds = [groupId, ...childIds];
  void apiFetch('/api/sync', {
    method: 'POST',
    body: JSON.stringify({ delete_ids: deleteIds }),
  }).then((res) => {
    if (res) clearPendingDeletes(deleteIds);
  });
}

export async function saveTaskLocalFirst(input: {
  id?: string;
  group_id: string;
  title: string;
  description?: string;
  completed?: boolean;
  position: number;
  created_at?: string;
}): Promise<CachedTask> {
  const now = new Date().toISOString();
  const task: CachedTask = {
    id: input.id || crypto.randomUUID(),
    group_id: input.group_id,
    title: input.title.trim() || 'Untitled Task',
    description: (input.description || '').trim(),
    completed: Boolean(input.completed),
    position: input.position,
    created_at: input.created_at || now,
    updated_at: now,
    sync_status: 'pending',
  };
  await cacheTask(task);

  void apiFetch('/api/sync', {
    method: 'POST',
    body: JSON.stringify({ tasks: [task] }),
  }).then(async (res) => {
    if (res) await cacheTask({ ...task, sync_status: 'synced' });
  });

  return task;
}

export async function saveTasksBatchLocalFirst(tasks: CachedTask[]): Promise<void> {
  if (!tasks.length) return;
  const now = new Date().toISOString();
  const pending = tasks.map((t) => ({ ...t, updated_at: now, sync_status: 'pending' as const }));
  await cacheTasks(pending);

  void apiFetch('/api/sync', {
    method: 'POST',
    body: JSON.stringify({ tasks: pending }),
  }).then(async (res) => {
    if (res) {
      await cacheTasks(pending.map((t) => ({ ...t, sync_status: 'synced' as const })));
    }
  });
}

export async function deleteTaskLocalFirst(taskId: string): Promise<void> {
  await deleteCachedTask(taskId);
  addPendingDelete(taskId);
  void apiFetch('/api/sync', {
    method: 'POST',
    body: JSON.stringify({ delete_ids: [taskId] }),
  }).then((res) => {
    if (res) clearPendingDeletes([taskId]);
  });
}

export function getDefaultDictionary(): CachedDictionary {
  return {
    id: 'default',
    vocabulary: ['Vpad', 'Wispr Flow', 'Supabase', 'PostgreSQL', 'faster-whisper', 'TypeScript', 'Astro'],
    replacements: {
      'v pad': 'Vpad',
      'v-pad': 'Vpad',
      'super base': 'Supabase',
      'superbase': 'Supabase',
    },
    snippets: {},
    updated_at: new Date().toISOString(),
    sync_status: 'synced',
  };
}

export async function saveDictionaryLocalFirst(input: {
  vocabulary: string[];
  replacements: Record<string, string>;
  snippets: Record<string, string>;
}): Promise<CachedDictionary> {
  const dict: CachedDictionary = {
    id: 'default',
    vocabulary: input.vocabulary,
    replacements: input.replacements,
    snippets: input.snippets,
    updated_at: new Date().toISOString(),
    sync_status: 'pending',
  };
  await cacheDictionary(dict);

  void apiFetch('/api/sync', {
    method: 'POST',
    body: JSON.stringify({ dictionary: dict }),
  }).then(async (res) => {
    if (res) await cacheDictionary({ ...dict, sync_status: 'synced' });
  });

  return dict;
}

export function applyDictionaryToText(text: string, dict: CachedDictionary): string {
  let out = text;
  const applyMap = (map: Record<string, string>) => {
    const entries = Object.entries(map).sort((a, b) => b[0].length - a[0].length);
    for (const [trigger, replacement] of entries) {
      const clean = trigger.trim();
      if (!clean) continue;
      const escaped = clean.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      const re = new RegExp(`\\b${escaped}\\b`, 'gi');
      out = out.replace(re, replacement);
    }
  };
  applyMap(dict.snippets || {});
  applyMap(dict.replacements || {});
  return out;
}

export async function saveAIModeLocalFirst(input: {
  id?: string;
  name: string;
  description: string;
  prompt: string;
  created_at?: string;
}): Promise<CachedAIMode> {
  const now = new Date().toISOString();
  const mode: CachedAIMode = {
    id: input.id || crypto.randomUUID(),
    name: input.name.trim() || 'Custom Mode',
    description: input.description.trim(),
    prompt: input.prompt.trim(),
    created_at: input.created_at || now,
    updated_at: now,
    sync_status: 'pending',
  };
  await cacheAIMode(mode);

  void apiFetch('/api/sync', {
    method: 'POST',
    body: JSON.stringify({ ai_modes: [mode] }),
  }).then(async (res) => {
    if (res) await cacheAIMode({ ...mode, sync_status: 'synced' });
  });

  return mode;
}

export async function deleteAIModeLocalFirst(id: string): Promise<void> {
  await deleteCachedAIMode(id);
  addPendingDelete(id);
  void apiFetch('/api/sync', {
    method: 'POST',
    body: JSON.stringify({ delete_ids: [id] }),
  }).then((res) => {
    if (res) clearPendingDeletes([id]);
  });
}
