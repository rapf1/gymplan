/**
 * Offline key-value persistence using IndexedDB (PRD I1) with transparent
 * localStorage fallback when IndexedDB is unavailable (e.g. strict privacy
 * modes or test environments).
 */

const DB_NAME = 'gymplan-db'
const DB_VERSION = 1
const STORE_NAME = 'kv'

function hasIndexedDb(): boolean {
  return typeof indexedDB !== 'undefined' && typeof indexedDB.open === 'function'
}

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION)
    req.onupgradeneeded = () => {
      const db = req.result
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        db.createObjectStore(STORE_NAME)
      }
    }
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error ?? new Error('indexedDB open failed'))
  })
}

export async function idbGet<T>(key: string): Promise<T | null> {
  if (hasIndexedDb()) {
    try {
      const db = await openDb()
      return await new Promise<T | null>((resolve, reject) => {
        const tx = db.transaction(STORE_NAME, 'readonly')
        const req = tx.objectStore(STORE_NAME).get(key)
        req.onsuccess = () => {
          db.close()
          resolve((req.result as T | undefined) ?? null)
        }
        req.onerror = () => {
          db.close()
          reject(req.error ?? new Error('indexedDB get failed'))
        }
      })
    } catch {
      // Fall through to localStorage fallback.
    }
  }
  try {
    const raw = window.localStorage.getItem(key)
    return raw ? (JSON.parse(raw) as T) : null
  } catch {
    return null
  }
}

export async function idbSet<T>(key: string, value: T): Promise<void> {
  if (hasIndexedDb()) {
    try {
      const db = await openDb()
      await new Promise<void>((resolve, reject) => {
        const tx = db.transaction(STORE_NAME, 'readwrite')
        tx.objectStore(STORE_NAME).put(value, key)
        tx.oncomplete = () => {
          db.close()
          resolve()
        }
        tx.onerror = () => {
          db.close()
          reject(tx.error ?? new Error('indexedDB put failed'))
        }
      })
      return
    } catch {
      // Fall through to localStorage fallback.
    }
  }
  try {
    window.localStorage.setItem(key, JSON.stringify(value))
  } catch {
    // Best effort only.
  }
}

export async function idbRemove(key: string): Promise<void> {
  if (hasIndexedDb()) {
    try {
      const db = await openDb()
      await new Promise<void>((resolve, reject) => {
        const tx = db.transaction(STORE_NAME, 'readwrite')
        tx.objectStore(STORE_NAME).delete(key)
        tx.oncomplete = () => {
          db.close()
          resolve()
        }
        tx.onerror = () => {
          db.close()
          reject(tx.error ?? new Error('indexedDB delete failed'))
        }
      })
      return
    } catch {
      // Fall through to localStorage fallback.
    }
  }
  try {
    window.localStorage.removeItem(key)
  } catch {
    // Best effort only.
  }
}
