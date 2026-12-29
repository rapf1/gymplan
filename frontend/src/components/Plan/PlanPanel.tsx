import { useCallback, useEffect, useRef, useState } from 'react'
import { apiRequest } from '../../lib/api'
import { IconPlan } from '../Icons'

interface PlanItem {
  id?: string
  pattern: string
  exercise_id: string | null
  sets: number
}

interface PlanSession {
  id: string
  template: string
  items: PlanItem[]
}

interface CurrentPlan {
  id: string
  status: string
  sessions: PlanSession[]
  warnings: string[]
}

interface SubstituteOption {
  id: string
  name_id: string
  equipment: string
}

export interface PlanPanelProps {
  apiBase?: string
  getAuthToken?: () => string | null
}

export function PlanPanel({ apiBase = '/v1', getAuthToken }: PlanPanelProps) {
  const [plan, setPlan] = useState<CurrentPlan | null>(null)
  const [loading, setLoading] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [subItemId, setSubItemId] = useState<string | null>(null)
  const [subReason, setSubReason] = useState<'alat' | 'nyeri' | 'tidak_suka'>('alat')
  const [substitutes, setSubstitutes] = useState<SubstituteOption[]>([])
  const authRef = useRef(getAuthToken)
  useEffect(() => {
    authRef.current = getAuthToken
  }, [getAuthToken])

  const loadPlan = useCallback(async () => {
    setLoading(true)
    setError(null)
    const res = await apiRequest<CurrentPlan>('/plans/current', {
      apiBase,
      getAuthToken: authRef.current,
    })
    setLoading(false)
    if (!res.ok) {
      if (res.status !== 404) {
        setError(res.error.message)
      }
      setPlan(null)
      return
    }
    setPlan(res.data)
  }, [apiBase])

  async function reorganize() {
    setLoading(true)
    setError(null)
    setMessage(null)
    const res = await apiRequest<CurrentPlan>('/plans/reorganize', {
      apiBase,
      method: 'POST',
      getAuthToken: authRef.current,
      body: {},
    })
    setLoading(false)
    if (!res.ok) {
      setError(res.error.message)
      return
    }
    setPlan(res.data)
    setMessage('Rencana berhasil diatur ulang.')
  }

  async function openSubstitutes(itemId: string) {
    setSubItemId(itemId)
    setError(null)
    const res = await apiRequest<{ items: SubstituteOption[] }>(
      `/plan-items/${itemId}/substitutes`,
      { apiBase, getAuthToken: authRef.current },
    )
    if (!res.ok) {
      setError(res.error.message)
      setSubstitutes([])
      return
    }
    setSubstitutes(res.data.items.slice(0, 5))
  }

  async function applySubstitute(exerciseId: string) {
    if (!subItemId) return
    const res = await apiRequest(`/plan-items/${subItemId}`, {
      apiBase,
      method: 'PATCH',
      getAuthToken: authRef.current,
      body: { exercise_id: exerciseId },
    })
    if (!res.ok) {
      setError(res.error.message)
      return
    }
    setSubItemId(null)
    setSubstitutes([])
    setMessage('Gerakan berhasil diganti.')
    await loadPlan()
  }

  return (
    <section className="panel" aria-labelledby="rencana-heading">
      <div className="panel__header">
        <span className="panel__icon" aria-hidden="true">
          <IconPlan />
        </span>
        <div>
          <h2 id="rencana-heading" className="panel__title">
            Rencana latihan
          </h2>
          <p className="panel__hint">Antrean sesi, volume per otot, dan ganti gerakan.</p>
        </div>
      </div>

      {error && (
        <div role="alert" className="alert-box alert-box--danger">
          <p className="alert-box__text">{error}</p>
        </div>
      )}
      {message && (
        <p role="status" className="announcement">
          {message}
        </p>
      )}

      <div className="button-grid">
        <button type="button" className="button button--primary" disabled={loading} onClick={() => void loadPlan()}>
          {loading ? 'Memuat…' : 'Muat rencana'}
        </button>
        <button type="button" className="button" disabled={loading || !plan} onClick={() => void reorganize()}>
          Atur ulang jadwal
        </button>
      </div>

      {!plan && !loading && (
        <p className="panel__hint">
          Belum ada rencana aktif. Masuk dan selesaikan skrining untuk menyusun jadwal.
        </p>
      )}

      {plan && (
        <div className="stack">
          {plan.warnings.length > 0 && (
            <p role="status" className="announcement">
              Peringatan volume rendah: {plan.warnings.join(', ')}
            </p>
          )}
          <ul className="log-list" aria-label="Antrean sesi latihan">
            {plan.sessions.map((s) => (
              <li key={s.id} className="explain-card">
                <span className="explain-card__title">{s.template}</span>
                <ul className="app__steps">
                  {s.items.map((it, idx) => (
                    <li key={`${s.id}-${idx}`}>
                      {it.exercise_id ?? it.pattern} — {it.sets} set{' '}
                      {it.id && (
                        <button
                          type="button"
                          className="button"
                          onClick={() => void openSubstitutes(it.id!)}
                        >
                          Ganti gerakan
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </div>
      )}

      {subItemId && (
        <div className="fieldset" role="region" aria-label="Ganti gerakan (SCR-09)">
          <h3 className="panel__title">Ganti gerakan (SCR-09)</h3>
          <div className="field">
            <label htmlFor="sub-reason" className="field__label">
              Alasan
            </label>
            <select
              id="sub-reason"
              className="input"
              value={subReason}
              onChange={(e) => setSubReason(e.target.value as 'alat' | 'nyeri' | 'tidak_suka')}
            >
              <option value="alat">Alat tidak ada</option>
              <option value="nyeri">Nyeri</option>
              <option value="tidak_suka">Tidak suka</option>
            </select>
          </div>
          {substitutes.length === 0 ? (
            <p className="panel__hint">Tidak ada pengganti yang sesuai.</p>
          ) : (
            <ul className="log-list">
              {substitutes.map((opt) => (
                <li key={opt.id} className="log-list__item">
                  <span>
                    {opt.name_id} ({opt.equipment})
                  </span>
                  <button
                    type="button"
                    className="button button--primary"
                    onClick={() => void applySubstitute(opt.id)}
                  >
                    Pilih
                  </button>
                </li>
              ))}
            </ul>
          )}
          <button type="button" className="button" onClick={() => setSubItemId(null)}>
            Tutup
          </button>
        </div>
      )}
    </section>
  )
}
