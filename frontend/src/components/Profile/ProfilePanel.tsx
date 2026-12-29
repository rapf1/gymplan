import { useState } from 'react'
import { apiRequest } from '../../lib/api'
import { AuthPanel } from '../Auth/AuthPanel'
import { IconProfile } from '../Icons'

interface ConsentRecord {
  id: string
  purpose: string
  doc_version: string
  granted_at: string
  withdrawn_at: string | null
}

export interface ProfilePanelProps {
  apiBase?: string
  getAuthToken?: () => string | null
  signedIn?: boolean
  onAuthToken?: (token: string | null) => void
  onStartOnboarding?: () => void
}

export function ProfilePanel({
  apiBase = '/v1',
  getAuthToken,
  signedIn = false,
  onAuthToken,
  onStartOnboarding,
}: ProfilePanelProps) {
  const [consents, setConsents] = useState<ConsentRecord[]>([])
  const [objSubject, setObjSubject] = useState('')
  const [objReason, setObjReason] = useState('')
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [statusNote, setStatusNote] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function loadConsents() {
    setError(null)
    const res = await apiRequest<{ consents: ConsentRecord[] }>('/consents', {
      apiBase,
      getAuthToken,
    })
    if (!res.ok) {
      setError(res.error.message)
      return
    }
    setConsents(res.data.consents)
  }

  async function withdraw(consentId: string) {
    setError(null)
    const res = await apiRequest(`/consents/${consentId}/withdraw`, {
      apiBase,
      method: 'POST',
      getAuthToken,
    })
    if (!res.ok) {
      setError(res.error.message)
      return
    }
    setStatusNote('Persetujuan berhasil dicabut.')
    await loadConsents()
  }

  async function downloadExport() {
    setError(null)
    const res = await apiRequest<Record<string, unknown>>('/export', {
      apiBase,
      getAuthToken,
    })
    if (!res.ok) {
      setError(res.error.message)
      return
    }
    const blob = new Blob([JSON.stringify(res.data, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'gymplan-export.json'
    a.click()
    URL.revokeObjectURL(url)
    setStatusNote('Data JSON berhasil disiapkan untuk diunduh.')
  }

  async function submitObjection(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setError(null)
    const res = await apiRequest('/objections', {
      apiBase,
      method: 'POST',
      getAuthToken,
      body: { subject: objSubject, reason: objReason },
    })
    if (!res.ok) {
      setError(res.error.message)
      return
    }
    setObjSubject('')
    setObjReason('')
    setStatusNote('Keberatan Anda berhasil dicatat untuk ditinjau manusia.')
  }

  async function deleteAccount() {
    setError(null)
    const res = await apiRequest('/account', {
      apiBase,
      method: 'DELETE',
      getAuthToken,
      body: { confirm: true },
    })
    if (!res.ok) {
      setError(res.error.message)
      return
    }
    setConfirmDelete(false)
    setStatusNote('Akun dan data aktif Anda telah dihapus.')
  }

  return (
    <section className="panel" aria-labelledby="profil-heading">
      <div className="panel__header">
        <span className="panel__icon" aria-hidden="true">
          <IconProfile />
        </span>
        <div>
          <h2 id="profil-heading" className="panel__title">
            Profil dan privasi
          </h2>
          <p className="panel__hint">Kelola akun, persetujuan, ekspor data, dan hak keberatan.</p>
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

      {onAuthToken && <AuthPanel signedIn={signedIn} onToken={onAuthToken} />}

      <div className="button-grid">
        <button type="button" className="button button--primary" onClick={onStartOnboarding}>
          Skrining ulang / Ubah data
        </button>
        <button type="button" className="button" onClick={() => void loadConsents()}>
          Persetujuan
        </button>
        <button type="button" className="button" onClick={() => void downloadExport()}>
          Unduh data
        </button>
      </div>

      {consents.length > 0 && (
        <ul className="log-list" aria-label="Daftar persetujuan">
          {consents.map((c) => (
            <li key={c.id} className="log-list__item">
              <span>
                {c.purpose} ({c.doc_version}) — {c.withdrawn_at ? 'dicabut' : 'aktif'}
              </span>
              {!c.withdrawn_at && (
                <button type="button" className="button" onClick={() => void withdraw(c.id)}>
                  Cabut
                </button>
              )}
            </li>
          ))}
        </ul>
      )}

      <form className="fieldset" onSubmit={(e) => void submitObjection(e)}>
        <legend className="fieldset__legend">Ajukan keberatan</legend>
        <div className="field">
          <label htmlFor="obj-subject" className="field__label">
            Subjek
          </label>
          <input
            id="obj-subject"
            className="input"
            value={objSubject}
            onChange={(e) => setObjSubject(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="obj-reason" className="field__label">
            Alasan
          </label>
          <input
            id="obj-reason"
            className="input"
            value={objReason}
            onChange={(e) => setObjReason(e.target.value)}
          />
        </div>
        <button type="submit" className="button">
          Kirim keberatan
        </button>
      </form>

      <div className="fieldset">
        <legend className="fieldset__legend">Hapus akun</legend>
        {!confirmDelete ? (
          <button
            type="button"
            className="button button--danger"
            onClick={() => setConfirmDelete(true)}
          >
            Hapus akun
          </button>
        ) : (
          <div className="button-grid">
            <button
              type="button"
              className="button button--danger"
              onClick={() => void deleteAccount()}
            >
              Konfirmasi hapus permanen
            </button>
            <button type="button" className="button" onClick={() => setConfirmDelete(false)}>
              Batal
            </button>
          </div>
        )}
      </div>
    </section>
  )
}
