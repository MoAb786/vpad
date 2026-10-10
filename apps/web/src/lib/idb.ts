/**
 * IndexedDB wrapper using the `idb` library.
 * Caches transcriptions and notes locally for offline access.
 */
import { openDB, type IDBPDatabase } from 'idb';

export interface CachedTranscription {
  id: string;
  text: string;
  language: string;
  project_id?: string;
  created_at: string;
  sync_status: 'synced' | 'pending';
}

export interface CachedNote {
  id: string;
  title: string;
  body: string;
  project_id?: string;
  updated_at: string;
  sync_status: 'synced' | 'pending';
}

let _db: IDBPDatabase | null = null;

export async function getDB(): Promise<IDBPDatabase> {
  if (typeof window === 'undefined') {
    throw new Error('IndexedDB is only accessible in browser environments');
  }
  if (_db) return _db;
  _db = await openDB('vpad', 1, {
    upgrade(db) {
      if (!db.objectStoreNames.contains('transcriptions')) {
        const ts = db.createObjectStore('transcriptions', { keyPath: 'id' });
        ts.createIndex('created_at', 'created_at');
      }
      if (!db.objectStoreNames.contains('notes')) {
        const ns = db.createObjectStore('notes', { keyPath: 'id' });
        ns.createIndex('updated_at', 'updated_at');
      }
    },
  });
  return _db;
}

export async function cacheTranscriptions(rows: CachedTranscription[]): Promise<void> {
  const db = await getDB();
  const tx = db.transaction('transcriptions', 'readwrite');
  await Promise.all(rows.map(r => tx.store.put(r)));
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

export async function deleteCachedTranscription(id: string): Promise<void> {
  const db = await getDB();
  await db.delete('transcriptions', id);
}

export async function clearCachedTranscriptions(): Promise<void> {
  const db = await getDB();
  await db.clear('transcriptions');
}

