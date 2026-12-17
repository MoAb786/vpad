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

let _db: IDBPDatabase | null = null;

export async function getDB(): Promise<IDBPDatabase> {
  if (typeof window === 'undefined') {
    throw new Error('IndexedDB is only accessible in browser environments');
  }
  if (_db) return _db;
  _db = await openDB('vpad', 3, {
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

export async function clearAllCaches(): Promise<void> {
  const db = await getDB();
  await db.clear('transcriptions');
  await db.clear('notes');
  await db.clear('projects');
  await db.clear('audio_blobs');
}
