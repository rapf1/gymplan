import { useState } from 'react'

export interface ExplainEntry {
  item: string
  formula: string
  value: number
  label: string
  sources: string[]
  limitation: string
}

interface TargetPayload {
  explain: ExplainEntry[]
  rule_version: string
}

const ITEM_LABELS: Record<string, string> = {
  bmr: 'Energi dasar (BMR)',
  tdee: 'Kebutuhan energi harian (TDEE)',
  energy: 'Target kalori harian',
  protein: 'Target protein (g)',
  fat: 'Target lemak (g)',
  carb: 'Target karbohidrat (g)',
}

const EVIDENCE_NOTES: Record<string, string> = {
  PAPER: 'Berdasarkan studi ilmiah',
  PEDOMAN: 'Berdasarkan pedoman resmi',
  HEURISTIK: 'Aturan praktis',
  ASUMSI: 'Perkiraan awal',
}

export interface ExplainPanelProps {
  apiBase?: string
  getAuthToken?: () => string | null
}

export function ExplainPanel({ apiBase = '/v1', getAuthToken }: ExplainPanelProps) {
  const [open, setOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [data, setData] = useState<TargetPayload | null>(null)
  const [blockedMessage, setBlockedMessage] = useState<string | null>(null)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  async function togglePanel() {
    if (open) {
      setOpen(false)
      return
    }
    setOpen(true)
    setLoading(true)
    setBlockedMessage(null)
    setErrorMessage(null)

    const headers: Record<string, string> = {}
    const token = getAuthToken?.()
    if (token) {
      headers.Authorization = `Bearer ${token}`
    }

    try {
      const res = await fetch(`${apiBase}/nutrition/target`, { headers })
      if (res.status === 403) {
        let message: string | undefined
        try {
          const body = (await res.json()) as { error?: { message?: string } }
          message = body.error?.message
        } catch {
          message = undefined
        }
        setData(null)
        setBlockedMessage(
          message ||
            'Target gizi belum bisa ditampilkan untuk status Anda saat ini.',
        )
        return
      }
      if (!res.ok) {
        setData(null)
        setErrorMessage('Penjelasan target belum bisa dimuat. Periksa koneksi lalu coba lagi.')
        return
      }
      const payload = (await res.json()) as TargetPayload
      setData(payload)
    } catch {
      setData(null)
      setErrorMessage('Tidak ada koneksi internet. Coba buka kembali saat tersambung.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <section className="panel" aria-labelledby="explain-heading">
      <h2 id="explain-heading" className="panel__title">
        Asal angka target
      </h2>
      <p className="panel__hint">
        Lihat rumus, label bukti, sumber, dan keterbatasan setiap target Anda.
      </p>

      <button
        type="button"
        className="button button--primary"
        aria-expanded={open}
        aria-controls="explain-details"
        onClick={() => void togglePanel()}
      >
        Kenapa segini?
      </button>

      {open && (
        <div id="explain-details" className="stack">
          {loading && (
            <p role="status" aria-live="polite" className="panel__hint">
              Memuat rincian perhitungan…
            </p>
          )}

          {!loading && blockedMessage && (
            <div role="status" aria-live="polite" className="notice">
              <div>
                <p className="notice__label">Target tidak ditampilkan</p>
                <p className="notice__text">{blockedMessage}</p>
              </div>
            </div>
          )}

          {!loading && errorMessage && (
            <div role="alert" className="alert-box alert-box--danger">
              <p className="alert-box__text">{errorMessage}</p>
            </div>
          )}

          {!loading && data && data.explain.length === 0 && (
            <p role="status" className="panel__hint">
              Belum ada rincian perhitungan untuk target ini.
            </p>
          )}

          {!loading && data && data.explain.length > 0 && (
            <>
              <p className="alert-box__meta">Versi aturan {data.rule_version}</p>
              <ul className="log-list" aria-label="Rincian perhitungan target">
                {data.explain.map((entry) => (
                  <li key={entry.item} className="explain-card">
                    <div className="explain-card__head">
                      <span className="explain-card__title">
                        {ITEM_LABELS[entry.item] ?? entry.item}
                      </span>
                      <span className="explain-card__value">{entry.value}</span>
                    </div>
                    <p className="explain-card__formula">
                      <code translate="no">{entry.formula}</code>
                    </p>
                    <p className="explain-card__meta">
                      <span className="badge">{entry.label}</span>{' '}
                      <span>{EVIDENCE_NOTES[entry.label] ?? 'Catatan sumber'}</span>
                    </p>
                    <p className="explain-card__meta">
                      Sumber: <span translate="no">{entry.sources.join(', ')}</span>
                    </p>
                    <p className="explain-card__limit">Batasan: {entry.limitation}</p>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}
    </section>
  )
}
