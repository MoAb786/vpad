/**
 * IndexedDB wrapper using the `idb` library.
 * True local-first cache for transcriptions, notes, and projects.
 */
import { openDB, type IDBPDatabase } from 'idb';

export interface CachedTranscription {
  id: string;
  text: string;
  language: string;
  processing_mode?: string;
  project_id?: string | null;
  created_at: string;
  updated_at?: string;
  sync_status: 'synced' | 'pending';
}

export interface CachedNote {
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
  sync_status: 'synced' | 'pending';
}

export interface CachedAudioBlob {
  id: string;
  blob: Blob;
  mime: string;
  duration_s: number;
  size_bytes: number;
  sync_status: 'synced' | 'pending';
}

export interface CachedProject {
  id: string;
  name: string;
  created_at: string;
  sync_status?: 'synced' | 'pending';
}

export type TaskGroupSort = 'manual' | 'recent' | 'oldest' | 'title';

export interface CachedTaskGroup {
  id: string;
  name: string;
  pinned?: boolean;
  position: number;
  sort_by?: TaskGroupSort;
  created_at: string;
  updated_at: string;
  sync_status: 'synced' | 'pending';
}

export interface CachedTask {
  id: string;
  group_id: string;
  title: string;
  description?: string;
  completed?: boolean;
  position: number;
  created_at: string;
  updated_at: string;
  sync_status: 'synced' | 'pending';
}

export interface CachedDictionary {
  id: string; // singleton 'default'
  vocabulary: string[];
  replacements: Record<string, string>;
  snippets: Record<string, string>;
  updated_at: string;
  sync_status: 'synced' | 'pending';
}

export interface CachedAIMode {
  id: string;
  name: string;
  description: string;
  prompt: string;
  created_at: string;
  updated_at: string;
  sync_status: 'synced' | 'pending';
}

let _db: IDBPDatabase | null = null;

export async function getDB(): Promise<IDBPDatabase> {
  if (typeof window === 'undefined') {
    throw new Error('IndexedDB is only accessible in browser environments');
  }
  if (_db) return _db;
  _db = await openDB('vpad', 6, {
    upgrade(db) {
      if (!db.objectStoreNames.contains('transcriptions')) {
        const ts = db.createObjectStore('transcriptions', { keyPath: 'id' });
        ts.createIndex('created_at', 'created_at');
      }
      if (!db.objectStoreNames.contains('notes')) {
        const ns = db.createObjectStore('notes', { keyPath: 'id' });
        ns.createIndex('updated_at', 'updated_at');
      }
      if (!db.objectStoreNames.contains('projects')) {
        const ps = db.createObjectStore('projects', { keyPath: 'id' });
        ps.createIndex('created_at', 'created_at');
      }
      if (!db.objectStoreNames.contains('audio_blobs')) {
        db.createObjectStore('audio_blobs', { keyPath: 'id' });
      }
      if (!db.objectStoreNames.contains('task_groups')) {
        const gs = db.createObjectStore('task_groups', { keyPath: 'id' });
        gs.createIndex('position', 'position');
      }
      if (!db.objectStoreNames.contains('tasks')) {
        const tks = db.createObjectStore('tasks', { keyPath: 'id' });
        tks.createIndex('group_id', 'group_id');
      }
      if (!db.objectStoreNames.contains('dictionary')) {
        db.createObjectStore('dictionary', { keyPath: 'id' });
      }
      if (!db.objectStoreNames.contains('ai_modes')) {
        db.createObjectStore('ai_modes', { keyPath: 'id' });
      }
    },
  });
  return _db;
}

export async function cacheTranscriptions(rows: CachedTranscription[]): Promise<void> {
  if (!rows.length) return;
  const db = await getDB();
  const tx = db.transaction('transcriptions', 'readwrite');
  await Promise.all(rows.map((r) => tx.store.put(r)));
  await tx.done;
}

export async function getCachedTranscriptions(limit = 50): Promise<CachedTranscription[]> {
  const db = await getDB();
  const all = await db.getAllFromIndex('transcriptions', 'created_at');
  return (all as CachedTranscription[]).reverse().slice(0, limit);
}

export async function cacheNote(note: CachedNote): Promise<void> {
  const db = await getDB();
  await db.put('notes', note);
}

export async function getCachedNotes(): Promise<CachedNote[]> {
  const db = await getDB();
  const all = await db.getAllFromIndex('notes', 'updated_at');
  return (all as CachedNote[]).reverse();
}

export async function deleteCachedNote(id: string): Promise<void> {
  const db = await getDB();
  await db.delete('notes', id);
}

export async function cacheProject(project: CachedProject): Promise<void> {
  const db = await getDB();
  await db.put('projects', project);
}

export async function cacheProjects(projects: CachedProject[]): Promise<void> {
  if (!projects.length) return;
  const db = await getDB();
  const tx = db.transaction('projects', 'readwrite');
  await Promise.all(projects.map((p) => tx.store.put(p)));
  await tx.done;
}

export async function getCachedProjects(): Promise<CachedProject[]> {
  const db = await getDB();
  const all = await db.getAllFromIndex('projects', 'created_at');
  return (all as CachedProject[]).reverse();
}

export async function deleteCachedProject(id: string): Promise<void> {
  const db = await getDB();
  await db.delete('projects', id);
}

export async function deleteCachedTranscription(id: string): Promise<void> {
  const db = await getDB();
  await db.delete('transcriptions', id);
}

export async function clearCachedTranscriptions(): Promise<void> {
  const db = await getDB();
  await db.clear('transcriptions');
}

export async function cacheAudioBlob(entry: CachedAudioBlob): Promise<void> {
  const db = await getDB();
  await db.put('audio_blobs', entry);
}

export async function getCachedAudioBlob(id: string): Promise<CachedAudioBlob | undefined> {
  const db = await getDB();
  return (await db.get('audio_blobs', id)) as CachedAudioBlob | undefined;
}

export async function deleteCachedAudioBlob(id: string): Promise<void> {
  const db = await getDB();
  await db.delete('audio_blobs', id);
}

export async function getPendingAudioBlobs(): Promise<CachedAudioBlob[]> {
  const db = await getDB();
  const all = (await db.getAll('audio_blobs')) as CachedAudioBlob[];
  return all.filter((a) => a.sync_status === 'pending');
}

export async function cacheTaskGroup(group: CachedTaskGroup): Promise<void> {
  const db = await getDB();
  await db.put('task_groups', group);
}

export async function cacheTaskGroups(groups: CachedTaskGroup[]): Promise<void> {
  if (!groups.length) return;
  const db = await getDB();
  const tx = db.transaction('task_groups', 'readwrite');
  await Promise.all(groups.map((g) => tx.store.put(g)));
  await tx.done;
}

export async function getCachedTaskGroups(): Promise<CachedTaskGroup[]> {
  const db = await getDB();
  const all = (await db.getAll('task_groups')) as CachedTaskGroup[];
  return all.sort((a, b) => {
    if (Boolean(a.pinned) !== Boolean(b.pinned)) return a.pinned ? -1 : 1;
    if (a.position !== b.position) return a.position - b.position;
    return a.created_at.localeCompare(b.created_at);
  });
}

export async function deleteCachedTaskGroup(id: string): Promise<void> {
  const db = await getDB();
  await db.delete('task_groups', id);
}

export async function cacheTask(task: CachedTask): Promise<void> {
  const db = await getDB();
  await db.put('tasks', task);
}

export async function cacheTasks(tasks: CachedTask[]): Promise<void> {
  if (!tasks.length) return;
  const db = await getDB();
  const tx = db.transaction('tasks', 'readwrite');
  await Promise.all(tasks.map((t) => tx.store.put(t)));
  await tx.done;
}

export async function getCachedTasks(): Promise<CachedTask[]> {
  const db = await getDB();
  const all = (await db.getAll('tasks')) as CachedTask[];
  return all.sort((a, b) => a.position - b.position || a.created_at.localeCompare(b.created_at));
}

export async function deleteCachedTask(id: string): Promise<void> {
  const db = await getDB();
  await db.delete('tasks', id);
}

export async function cacheDictionary(dict: CachedDictionary): Promise<void> {
  const db = await getDB();
  await db.put('dictionary', dict);
}

export async function getCachedDictionary(): Promise<CachedDictionary | undefined> {
  const db = await getDB();
  return (await db.get('dictionary', 'default')) as CachedDictionary | undefined;
}

export async function cacheAIMode(mode: CachedAIMode): Promise<void> {
  const db = await getDB();
  await db.put('ai_modes', mode);
}

export async function cacheAIModes(modes: CachedAIMode[]): Promise<void> {
  if (!modes.length) return;
  const db = await getDB();
  const tx = db.transaction('ai_modes', 'readwrite');
  await Promise.all(modes.map((m) => tx.store.put(m)));
  await tx.done;
}

export async function getCachedAIModes(): Promise<CachedAIMode[]> {
  const db = await getDB();
  const all = (await db.getAll('ai_modes')) as CachedAIMode[];
  return all.sort((a, b) => a.created_at.localeCompare(b.created_at));
}

export async function deleteCachedAIMode(id: string): Promise<void> {
  const db = await getDB();
  await db.delete('ai_modes', id);
}

export async function clearAllCaches(): Promise<void> {
  const db = await getDB();
  await db.clear('transcriptions');
  await db.clear('notes');
  await db.clear('projects');
  await db.clear('audio_blobs');
  await db.clear('task_groups');
  await db.clear('tasks');
  await db.clear('dictionary');
  await db.clear('ai_modes');
}
