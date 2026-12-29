import { useState } from 'react'
import { apiRequest } from '../../lib/api'
import { IconProgress } from '../Icons'

interface WeightPoint {
  measured_on: string
  weight_kg: number
}

export interface ProgressPanelProps {
  apiBase?: string
  getAuthToken?: () => string | null
  hiddenWeight?: boolean
}

export function ProgressPanel({
  apiBase = '/v1',
  getAuthToken,
  hiddenWeight = false,
}: ProgressPanelProps) {
  const [weights, setWeights] = useState<WeightPoint[]>([])
  const [weightInput, setWeightInput] = useState('')
  const [needsConfirm, setNeedsConfirm] = useState(false)
  const [statusNote, setStatusNote] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function loadWeights() {
    setError(null)
    const res = await apiRequest<{ items: WeightPoint[] }>('/body-metrics', {
      apiBase,
      getAuthToken,
    })
    if (!res.ok) {
      setError(res.error.message)
      return
    }
    setWeights(res.data.items)
  }

  async function saveWeight(confirmed = false) {
    const val = Number(weightInput)
    if (!weightInput.trim() || !Number.isFinite(val) || val < 35 || val > 250) {
      setError('Berat harus antara 35 sampai 250 kg.')
      return
    }
    setError(null)
    setStatusNote(null)
    const today = new Date().toISOString().slice(0, 10)
    const res = await apiRequest<WeightPoint>('/body-metrics', {
      apiBase,
      method: 'POST',
      getAuthToken,
      body: { measured_on: today, weight_kg: val, confirmed },
    })
    if (!res.ok) {
      if (res.status === 409) {
        setNeedsConfirm(true)
        setError(res.error.message)
        return
      }
      setError(res.error.message)
      return
    }
    setNeedsConfirm(false)
    setWeightInput('')
    setStatusNote('Berat hari ini berhasil disimpan.')
    await loadWeights()
  }

  async function reportAdherence(followed: boolean) {
    const today = new Date().toISOString().slice(0, 10)
    const res = await apiRequest('/adherence', {
      apiBase,
      method: 'POST',
      getAuthToken,
      body: { day: today, followed_target: followed },
    })
    if (!res.ok) {
      setError(res.error.message)
      return
    }
    setStatusNote(followed ? 'Kepatuhan tercatat: Ya.' : 'Kepatuhan tercatat: Tidak.')
  }

  const ordered = [...weights].sort((a, b) => a.measured_on.localeCompare(b.measured_on))
  const minW = ordered.length > 0 ? Math.min(...ordered.map((w) => w.weight_kg)) : 0
  const maxW = ordered.length > 0 ? Math.max(...ordered.map((w) => w.weight_kg)) : 1
  const span = Math.max(0.1, maxW - minW)

  return (
    <section className="panel" aria-labelledby="progres-heading">
      <div className="panel__header">
        <span className="panel__icon" aria-hidden="true">
          <IconProgress />
        </span>
        <div>
          <h2 id="progres-heading" className="panel__title">
            Progres
          </h2>
          <p className="panel__hint">Pantau tren berat 7 hari dan kepatuhan target harian.</p>
        </div>
      </div>
      {error && (
        <div role="alert" className="alert-box alert-box--danger">
          <p className="alert-box__text">{error}</p>
        </div>
      )}
      {statusNote && (
        <p role="status" className="announcement">
          {statusNote}
        </p>
      )}

      {!hiddenWeight && (
        <>
          <div className="field">
            <label htmlFor="progress-weight" className="field__label">
              Berat hari ini (kg)
            </label>
            <input
              id="progress-weight"
              className="input"
              type="number"
              step="0.1"
              min={35}
              max={250}
              value={weightInput}
              onChange={(e) => {
                setWeightInput(e.target.value)
                setNeedsConfirm(false)
              }}
            />
          </div>
          <div className="button-grid">
            <button type="button" className="button button--primary" onClick={() => void saveWeight(false)}>
              Simpan berat
            </button>
            {needsConfirm && (
              <button type="button" className="button button--danger" onClick={() => void saveWeight(true)}>
                Ya, berat sudah benar
              </button>
            )}
            <button type="button" className="button" onClick={() => void loadWeights()}>
              Muat grafik
            </button>
          </div>
          <div className="fieldset">
            <p className="field__label">Mengikuti target kemarin?</p>
            <div className="button-grid">
              <button type="button" className="button" onClick={() => void reportAdherence(true)}>
                Ya
              </button>
              <button type="button" className="button" onClick={() => void reportAdherence(false)}>
                Tidak
              </button>
            </div>
          </div>
        </>
      )}

      {ordered.length < 3 ? (
        <p className="panel__hint">
          Catat 2 sesi atau 3 timbang untuk melihat grafik.
        </p>
      ) : (
        <div className="explain-card">
          <svg
            viewBox="0 0 300 100"
            width="100%"
            height="100"
            role="img"
            aria-label={`Grafik tren berat badan: ${ordered[0].weight_kg} kg ke ${ordered[ordered.length - 1].weight_kg} kg`}
          >
            <polyline
              fill="none"
              stroke="var(--color-accent)"
              strokeWidth="3"
              points={ordered
                .map((w, i) => {
                  const x = (i / Math.max(1, ordered.length - 1)) * 280 + 10
                  const y = 85 - ((w.weight_kg - minW) / span) * 70
                  return `${x},${y}`
                })
                .join(' ')}
            />
          </svg>
          <p className="explain-card__meta">
            Ringkasan: {ordered.length} catatan berat, dari {ordered[0].weight_kg} kg hingga{' '}
            {ordered[ordered.length - 1].weight_kg} kg.
          </p>
        </div>
      )}
    </section>
  )
}
