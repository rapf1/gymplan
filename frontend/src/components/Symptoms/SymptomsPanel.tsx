import { useCallback, useEffect, useRef, useState } from 'react'
import { apiRequest } from '../../lib/api'
import { idbSet } from '../../lib/offlineStore'
import { IconAlert } from '../Icons'

export type RedFlagSymptom =
  | 'nyeri_dada'
  | 'pingsan'
  | 'sesak_berat'
  | 'jantung_berdebar'

export type InjuryArea =
  | 'bahu'
  | 'siku'
  | 'pergelangan tangan'
  | 'punggung bawah'
  | 'pinggul'
  | 'lutut'
  | 'pergelangan kaki'
  | 'leher'

export interface PendingSymptom {
  clientId: string
  type: RedFlagSymptom | 'nyeri_sendi'
  area?: InjuryArea
  score?: number
  reportedAt: string
}

const STORAGE_KEY = 'gymplan.pending_symptoms'

const RED_FLAGS: Array<{ id: RedFlagSymptom; label: string }> = [
  { id: 'nyeri_dada', label: 'Nyeri dada' },
  { id: 'pingsan', label: 'Pingsan atau hampir pingsan' },
  { id: 'sesak_berat', label: 'Sesak berat' },
  { id: 'jantung_berdebar', label: 'Jantung berdebar tidak biasa' },
]

const INJURY_AREAS: InjuryArea[] = [
  'bahu',
  'siku',
  'pergelangan tangan',
  'punggung bawah',
  'pinggul',
  'lutut',
  'pergelangan kaki',
  'leher',
]

function makeId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `sym-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function readPendingSymptoms(): PendingSymptom[] {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY)
    return raw ? (JSON.parse(raw) as PendingSymptom[]) : []
  } catch {
    return []
  }
}

function writePendingSymptoms(list: PendingSymptom[]): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(list))
  } catch {
    // Best-effort local persistence; emergency alert must still render immediately.
  }
  void idbSet(STORAGE_KEY, list)
}

function enqueueSymptom(entry: PendingSymptom): void {
  const list = readPendingSymptoms()
  list.push(entry)
  writePendingSymptoms(list)
}

async function sendSymptom(
  entry: PendingSymptom,
  apiBase: string,
  getAuthToken?: () => string | null,
): Promise<'ok' | 'retry' | 'reject'> {
  const payload =
    entry.type === 'nyeri_sendi'
      ? {
        client_id: entry.clientId,
        type: entry.type,
        area: entry.area,
        score: entry.score,
      }
      : { client_id: entry.clientId, type: entry.type }
  const res = await apiRequest('/symptoms', {
    apiBase,
    method: 'POST',
    getAuthToken,
    body: payload,
  })
  if (res.ok) return 'ok'
  if (res.status === 400 || res.status === 422) return 'reject'
  return 'retry'
}

export interface SymptomsPanelProps {
  onStopSession: () => void
  onStopExercise: (area: InjuryArea, score: number) => void
  apiBase?: string
  getAuthToken?: () => string | null
}

export function SymptomsPanel({
  onStopSession,
  onStopExercise,
  apiBase = '/v1',
  getAuthToken,
}: SymptomsPanelProps) {
  const [area, setArea] = useState<InjuryArea>('bahu')
  const [score, setScore] = useState<string>('0')
  const [pendingCount, setPendingCount] = useState<number>(() => readPendingSymptoms().length)
  const [alertState, setAlertState] = useState<{
    kind: 'emergency' | 'joint_stop' | 'mild' | 'error'
    title: string
    detail: string
    syncNote?: string
  } | null>(null)
  const authTokenRef = useRef(getAuthToken)
  useEffect(() => {
    authTokenRef.current = getAuthToken
  }, [getAuthToken])

  const flushPending = useCallback(async () => {
    const queue = readPendingSymptoms()
    if (queue.length === 0) {
      setPendingCount(0)
      return
    }
    const removeIds = new Set<string>()
    let droppedCount = 0
    for (const entry of queue) {
      const outcome = await sendSymptom(entry, apiBase, authTokenRef.current)
      if (outcome === 'retry') {
        break
      }
      removeIds.add(entry.clientId)
      if (outcome === 'reject') {
        droppedCount += 1
      }
    }
    // Re-read after awaits so reports filed mid-flight are preserved.
    const latest = readPendingSymptoms()
    const remaining = latest.filter((item) => !removeIds.has(item.clientId))
    writePendingSymptoms(remaining)
    setPendingCount(remaining.length)
    if (remaining.length === 0) {
      setAlertState((prev) =>
        prev
          ? {
            ...prev,
            syncNote:
              droppedCount > 0
                ? 'Sebagian laporan tidak dapat diterima server dan telah dilewati.'
                : 'Semua laporan gejala berhasil disinkronkan.',
          }
          : prev,
      )
    } else if (droppedCount > 0) {
      setAlertState((prev) =>
        prev
          ? {
            ...prev,
            syncNote:
              `${droppedCount} laporan ditolak server dan dilewati; ` +
              `${remaining.length} laporan masih menunggu koneksi.`,
          }
          : prev,
      )
    }
  }, [apiBase])

  useEffect(() => {
    const onOnline = () => {
      void flushPending()
    }
    window.addEventListener('online', onOnline)
    const timer = readPendingSymptoms().length > 0
      ? window.setTimeout(() => {
        void flushPending()
      }, 0)
      : undefined
    return () => {
      window.removeEventListener('online', onOnline)
      if (timer !== undefined) window.clearTimeout(timer)
    }
  }, [flushPending])

  async function reportRedFlag(type: RedFlagSymptom) {
    // SAFE-011: stop immediately on device before any network call.
    onStopSession()
    const entry: PendingSymptom = {
      clientId: makeId(),
      type,
      reportedAt: new Date().toISOString(),
    }
    // Persist before sending so closing the tab mid-request cannot lose a red-flag report.
    enqueueSymptom(entry)
    setPendingCount(readPendingSymptoms().length)
    setAlertState({
      kind: 'emergency',
      title: 'Hentikan sesi segera — cari bantuan darurat',
      detail:
        'Latihan ditahan demi keselamatan Anda. Hubungi nomor darurat bila gejala berlanjut atau berat. GymPlan bukan pengganti tenaga kesehatan.',
      syncNote: 'Status sedang dikirim ke server…',
    })
    const synced = await sendSymptom(entry, apiBase, authTokenRef.current)
    if (synced !== 'ok') {
      setAlertState((prev) =>
        prev
          ? {
            ...prev,
            syncNote:
              synced === 'reject'
                ? 'Laporan ditolak server. Periksa kembali data.'
                : 'Tidak ada koneksi — laporan disimpan di perangkat dan akan disinkronkan saat tersambung.',
          }
          : prev,
      )
      return
    }
    const remaining = readPendingSymptoms().filter((item) => item.clientId !== entry.clientId)
    writePendingSymptoms(remaining)
    setPendingCount(remaining.length)
    setAlertState((prev) =>
      prev ? { ...prev, syncNote: 'Status berhasil disinkronkan.' } : prev,
    )
  }

  async function reportJointPain(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (score.trim() === '') {
      setAlertState({
        kind: 'error',
        title: 'Skala nyeri wajib diisi',
        detail: 'Masukkan angka bulat 0 sampai 10.',
      })
      return
    }
    const numeric = Number(score)
    if (!Number.isInteger(numeric) || numeric < 0 || numeric > 10) {
      setAlertState({
        kind: 'error',
        title: 'Skala nyeri tidak sah',
        detail: 'Masukkan angka bulat 0 sampai 10.',
      })
      return
    }

    const entry: PendingSymptom = {
      clientId: makeId(),
      type: 'nyeri_sendi',
      area,
      score: numeric,
      reportedAt: new Date().toISOString(),
    }

    if (numeric >= 4) {
      // SAFE-012: pain >= 4 stops this exercise and marks active injury immediately.
      onStopExercise(area, numeric)
      setAlertState({
        kind: 'joint_stop',
        title: `Gerakan dihentikan — ${area} ditandai nyeri aktif`,
        detail:
          'Jangan paksakan gerakan pada area ini. Pertimbangkan konsultasi ke fisioterapis atau dokter. GymPlan bukan pengganti tenaga kesehatan.',
        syncNote: 'Status sedang dikirim ke server…',
      })
    } else {
      setAlertState({
        kind: 'mild',
        title: 'Nyeri ringan tercatat',
        detail:
          'Pantau kenyamanan sendi Anda selama latihan. Bila nyeri mencapai 4/10 atau lebih, hentikan gerakan.',
        syncNote: 'Status sedang dikirim ke server…',
      })
    }

    const synced = await sendSymptom(entry, apiBase, authTokenRef.current)
    if (synced === 'retry') {
      enqueueSymptom(entry)
      setPendingCount(readPendingSymptoms().length)
      setAlertState((prev) =>
        prev
          ? {
            ...prev,
            syncNote:
              'Laporan disimpan luring dan akan disinkronkan saat koneksi kembali.',
          }
          : prev,
      )
      return
    }
    if (synced === 'reject') {
      setAlertState((prev) =>
        prev
          ? {
            ...prev,
            syncNote: 'Laporan ditolak server. Periksa kembali data.',
          }
          : prev,
      )
      return
    }
    setAlertState((prev) =>
      prev ? { ...prev, syncNote: 'Laporan berhasil disinkronkan.' } : prev,
    )
  }

  return (
    <section className="panel" aria-labelledby="symptoms-heading">
      <div className="panel__header">
        <span className="panel__icon panel__icon--danger" aria-hidden="true">
          <IconAlert />
        </span>
        <div>
          <h2 id="symptoms-heading" className="panel__title">
            Lapor gejala atau nyeri
          </h2>
          <p className="panel__hint">
            Berjalan bahkan tanpa koneksi internet. Keselamatan selalu didahulukan.
          </p>
        </div>
      </div>

      {alertState && (alertState.kind === 'emergency' || alertState.kind === 'joint_stop') && (
        <div role="alert" className="alert-box alert-box--danger">
          <p className="alert-box__title">{alertState.title}</p>
          <p className="alert-box__text">{alertState.detail}</p>
          {alertState.kind === 'emergency' && (
            <div className="button-grid">
              <a className="button button--danger" href="tel:112">
                Hubungi 112
              </a>
              <a className="button button--danger" href="tel:119">
                Hubungi 119
              </a>
            </div>
          )}
          {alertState.syncNote && (
            <p className="alert-box__meta">{alertState.syncNote}</p>
          )}
        </div>
      )}

      {alertState && (alertState.kind === 'mild' || alertState.kind === 'error') && (
        <div
          id={alertState.kind === 'error' ? 'symptom-error' : undefined}
          role={alertState.kind === 'error' ? 'alert' : 'status'}
          aria-live="polite"
          className="notice"
        >
          <div>
            <p className="notice__label">{alertState.title}</p>
            <p className="notice__text">{alertState.detail}</p>
            {alertState.syncNote && (
              <p className="alert-box__meta">{alertState.syncNote}</p>
            )}
          </div>
        </div>
      )}

      {pendingCount > 0 && (
        <button type="button" className="button" onClick={() => void flushPending()}>
          Kirim ulang laporan gejala ({pendingCount})
        </button>
      )}

      <fieldset className="fieldset fieldset--danger">
        <legend className="fieldset__legend">Tanda bahaya — hentikan sesi (112 / 119)</legend>
        <div className="stack">
          {RED_FLAGS.map((item) => (
            <button
              key={item.id}
              type="button"
              className="button button--danger"
              onClick={() => void reportRedFlag(item.id)}
            >
              {item.label}
            </button>
          ))}
        </div>
      </fieldset>

      <form className="stack" noValidate onSubmit={(e) => void reportJointPain(e)}>
        <div className="field">
          <label htmlFor="symptom-area" className="field__label">
            Area sendi
          </label>
          <select
            id="symptom-area"
            className="input"
            value={area}
            onChange={(e) => setArea(e.target.value as InjuryArea)}
          >
            {INJURY_AREAS.map((item) => (
              <option key={item} value={item}>
                {item}
              </option>
            ))}
          </select>
        </div>

        <div className="field">
          <label htmlFor="symptom-score" className="field__label">
            Skala nyeri (0–10)
          </label>
          <input
            id="symptom-score"
            className="input"
            type="number"
            min={0}
            max={10}
            step={1}
            inputMode="numeric"
            aria-invalid={alertState?.kind === 'error'}
            aria-describedby={
              alertState?.kind === 'error' ? 'symptom-error symptom-scale-hint' : 'symptom-scale-hint'
            }
            value={score}
            onChange={(e) => setScore(e.target.value)}
          />
          <p id="symptom-scale-hint" className="field__hint">
            Skala 0–3: nyeri ringan (pantau). Skala 4–10: gerakan langsung dihentikan.
          </p>
        </div>

        <button type="submit" className="button">
          Lapor nyeri sendi
        </button>
      </form>
    </section>
  )
}
