import { useCallback, useEffect, useRef, useState } from 'react'

export interface QueuedSet {
  sessionClientId: string
  clientId: string
  exerciseId: string
  exerciseName: string
  setNo: number
  loadKg: number
  reps: number
  rir: number
  performedAt: string
  synced: boolean
}

const STORAGE_KEY = 'gymplan.offline_sets'
const SESSION_KEY = 'gymplan.active_session_id'

function makeUuid(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0
    const v = c === 'x' ? r : (r & 0x3) | 0x8
    return v.toString(16)
  })
}

function readQueue(): QueuedSet[] {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY)
    return raw ? (JSON.parse(raw) as QueuedSet[]) : []
  } catch {
    return []
  }
}

function writeQueue(items: QueuedSet[]): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(items))
  } catch {
    // Ignore storage quota errors in restricted environments.
  }
}

function getOrCreateSessionId(): string {
  try {
    const existing = window.localStorage.getItem(SESSION_KEY)
    if (existing) return existing
    const fresh = makeUuid()
    window.localStorage.setItem(SESSION_KEY, fresh)
    return fresh
  } catch {
    return makeUuid()
  }
}

export interface OfflineSetLoggerProps {
  exerciseId: string
  exerciseName: string
  apiBase?: string
  getAuthToken?: () => string | null
  disabled?: boolean
}

export function OfflineSetLogger({
  exerciseId,
  exerciseName,
  apiBase = '/v1',
  getAuthToken,
  disabled = false,
}: OfflineSetLoggerProps) {
  const [sets, setSets] = useState<QueuedSet[]>(() => readQueue())
  const [loadInput, setLoadInput] = useState('20')
  const [repsInput, setRepsInput] = useState('12')
  const [rirInput, setRirInput] = useState('2')
  const [error, setError] = useState<string | null>(null)
  const [syncMessage, setSyncMessage] = useState<string>('')
  const authTokenRef = useRef(getAuthToken)
  useEffect(() => {
    authTokenRef.current = getAuthToken
  }, [getAuthToken])

  const syncPending = useCallback(async () => {
    const snapshot = readQueue()
    const pending = snapshot.filter((s) => !s.synced)
    if (pending.length === 0) {
      setSyncMessage('Semua log sudah tersinkron.')
      return
    }

    const grouped = new Map<string, QueuedSet[]>()
    for (const item of pending) {
      const group = grouped.get(item.sessionClientId) ?? []
      group.push(item)
      grouped.set(item.sessionClientId, group)
    }

    const sentIds = new Set(pending.map((p) => p.clientId))
    const sessions = Array.from(grouped.entries()).map(([sessionId, items]) => ({
      client_id: sessionId,
      plan_session_id: null,
      performed_at: items[0].performedAt,
      sets: items.map((s) => ({
        client_id: s.clientId,
        exercise_id: s.exerciseId,
        set_no: s.setNo,
        load_kg: s.loadKg,
        reps: s.reps,
        rir: s.rir,
      })),
    }))

    const headers: Record<string, string> = { 'Content-Type': 'application/json' }
    const token = authTokenRef.current?.()
    if (token) {
      headers.Authorization = `Bearer ${token}`
    }

    try {
      const res = await fetch(`${apiBase}/logs/sync`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ sessions }),
      })
      if (!res.ok) {
        setSyncMessage('Sinkronisasi tertunda — server belum menerima log.')
        return
      }
      const body = (await res.json()) as {
        errors?: Array<{ client_id?: string; message?: string }>
      }
      const failedIds = new Set((body.errors ?? []).map((e) => e.client_id).filter(Boolean))

      // Re-read the latest queue after await so sets logged mid-flight are never dropped.
      const latest = readQueue()
      const updated = latest.map((item) =>
        sentIds.has(item.clientId) && !failedIds.has(item.clientId)
          ? { ...item, synced: true }
          : item,
      )
      writeQueue(updated)
      setSets(updated)

      if (failedIds.size > 0) {
        const detail = body.errors?.[0]?.message
        setSyncMessage(
          detail
            ? `Sebagian log ditolak: ${detail}`
            : 'Sebagian log belum tersinkron. Akan dicoba ulang.',
        )
      } else {
        setSyncMessage('Semua log sudah tersinkron.')
      }
    } catch {
      setSyncMessage('Tersimpan luring — belum tersinkron.')
    }
  }, [apiBase])

  useEffect(() => {
    const onOnline = () => {
      void syncPending()
    }
    window.addEventListener('online', onOnline)
    const timer = readQueue().some((s) => !s.synced)
      ? window.setTimeout(() => {
          void syncPending()
        }, 0)
      : undefined
    return () => {
      window.removeEventListener('online', onOnline)
      if (timer !== undefined) window.clearTimeout(timer)
    }
  }, [syncPending])

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)

    if (loadInput.trim() === '' || repsInput.trim() === '' || rirInput.trim() === '') {
      setError('Beban, repetisi, dan RIR wajib diisi (FR-117).')
      return
    }

    const loadKg = Number(loadInput)
    const reps = Number(repsInput)
    const rir = Number(rirInput)

    if (
      !Number.isFinite(loadKg) ||
      loadKg < 0 ||
      loadKg > 500 ||
      Math.abs(loadKg * 10 - Math.round(loadKg * 10)) > 1e-6
    ) {
      setError('Beban harus 0 sampai 500 kg (maksimal 1 angka desimal).')
      return
    }
    if (!Number.isInteger(reps) || reps < 1 || reps > 100) {
      setError('Repetisi harus bilangan bulat 1 sampai 100.')
      return
    }
    if (!Number.isInteger(rir) || rir < 0 || rir > 10) {
      setError('RIR harus bilangan bulat 0 sampai 10.')
      return
    }

    const sessionId = getOrCreateSessionId()
    const currentQueue = readQueue()
    const nextNo =
      currentQueue.filter((s) => s.sessionClientId === sessionId && s.exerciseId === exerciseId)
        .length + 1
    const entry: QueuedSet = {
      sessionClientId: sessionId,
      clientId: makeUuid(),
      exerciseId,
      exerciseName,
      setNo: nextNo,
      loadKg,
      reps,
      rir,
      performedAt: new Date().toISOString(),
      synced: false,
    }
    const next = [...currentQueue, entry]
    writeQueue(next)
    setSets(next)
    setSyncMessage('Tersimpan luring — belum tersinkron.')
    await syncPending()
  }

  const pendingCount = sets.filter((s) => !s.synced).length

  return (
    <section className="panel" aria-labelledby="logger-heading">
      <h2 id="logger-heading" className="panel__title">
        Catat set — {exerciseName}
      </h2>

      {error && (
        <div id="logger-error" role="alert" className="alert-box alert-box--danger">
          <p className="alert-box__text">{error}</p>
        </div>
      )}

      <form className="stack" noValidate onSubmit={(e) => void handleSubmit(e)}>
        <div className="button-grid">
          <div className="field">
            <label htmlFor="log-load" className="field__label">
              Beban (kg)
            </label>
            <input
              id="log-load"
              className="input"
              type="number"
              min={0}
              max={500}
              step="0.1"
              inputMode="decimal"
              aria-invalid={Boolean(error)}
              aria-describedby={error ? 'logger-error' : undefined}
              disabled={disabled}
              value={loadInput}
              onChange={(e) => setLoadInput(e.target.value)}
            />
          </div>

          <div className="field">
            <label htmlFor="log-reps" className="field__label">
              Repetisi
            </label>
            <input
              id="log-reps"
              className="input"
              type="number"
              min={1}
              max={100}
              step="1"
              inputMode="numeric"
              aria-invalid={Boolean(error)}
              aria-describedby={error ? 'logger-error' : undefined}
              disabled={disabled}
              value={repsInput}
              onChange={(e) => setRepsInput(e.target.value)}
            />
          </div>

          <div className="field">
            <label htmlFor="log-rir" className="field__label">
              RIR (sisa repetisi)
            </label>
            <input
              id="log-rir"
              className="input"
              type="number"
              min={0}
              max={10}
              step="1"
              inputMode="numeric"
              aria-invalid={Boolean(error)}
              aria-describedby={error ? 'logger-error' : undefined}
              disabled={disabled}
              value={rirInput}
              onChange={(e) => setRirInput(e.target.value)}
            />
          </div>
        </div>

        <div className="button-grid">
          <button type="submit" className="button button--primary" disabled={disabled}>
            Simpan set
          </button>
          <button type="button" className="button" onClick={() => void syncPending()}>
            Sinkron sekarang ({pendingCount})
          </button>
        </div>
      </form>

      {syncMessage && (
        <p role="status" aria-live="polite" className="alert-box__meta">
          {syncMessage}
        </p>
      )}

      {sets.length > 0 && (
        <ul className="log-list" aria-label="Riwayat set sesi ini">
          {sets.map((s) => (
            <li key={s.clientId} className="log-list__item">
              <span>
                Set {s.setNo} · <strong className="figure">{s.loadKg} kg</strong> × {s.reps} rep (RIR {s.rir})
              </span>
              <span className="alert-box__meta">
                {s.synced ? 'Tersinkron' : 'Belum tersinkron'}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
