import { useState } from 'react'
import {
  buildGoogleOAuthUrl,
  readAuthConfig,
  requestEmailOtp,
  verifyEmailOtp,
} from '../../lib/auth'

export interface AuthPanelProps {
  signedIn: boolean
  onToken: (token: string | null) => void
}

export function AuthPanel({ signedIn, onToken }: AuthPanelProps) {
  const config = readAuthConfig()
  const [email, setEmail] = useState('')
  const [otp, setOtp] = useState('')
  const [otpSent, setOtpSent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  if (signedIn) {
    return (
      <div className="fieldset">
        <p className="field__label">Sesi aktif</p>
        <button
          type="button"
          className="button"
          onClick={() => {
            onToken(null)
            setOtpSent(false)
            setOtp('')
          }}
        >
          Keluar akun
        </button>
      </div>
    )
  }

  async function handleSendOtp() {
    if (!config) {
      setError('Konfigurasi Supabase Auth (VITE_SUPABASE_URL / VITE_SUPABASE_ANON_KEY) belum diisi.')
      return
    }
    if (!email.trim() || !email.includes('@')) {
      setError('Masukkan alamat email yang valid.')
      return
    }
    setBusy(true)
    setError(null)
    const res = await requestEmailOtp(email.trim(), config)
    setBusy(false)
    if (!res.ok) {
      setError(res.message)
      return
    }
    setOtpSent(true)
    setNote('Kode OTP telah dikirim ke email Anda.')
  }

  async function handleVerifyOtp() {
    if (!config) return
    if (!otp.trim()) {
      setError('Masukkan kode OTP dari email.')
      return
    }
    setBusy(true)
    setError(null)
    const res = await verifyEmailOtp(email.trim(), otp.trim(), config)
    setBusy(false)
    if (!res.ok) {
      setError(res.message)
      return
    }
    onToken(res.accessToken)
    setNote('Berhasil masuk.')
  }

  function handleGoogleLogin() {
    if (!config) {
      setError('Konfigurasi Supabase Auth (VITE_SUPABASE_URL / VITE_SUPABASE_ANON_KEY) belum diisi.')
      return
    }
    window.location.assign(buildGoogleOAuthUrl(config, window.location.origin))
  }

  return (
    <div className="fieldset" role="region" aria-label="Masuk akun">
      <h3 className="panel__title">Masuk (OTP email / Google)</h3>
      {error && (
        <div role="alert" className="alert-box alert-box--danger">
          <p className="alert-box__text">{error}</p>
        </div>
      )}
      {note && (
        <p role="status" className="announcement">
          {note}
        </p>
      )}
      <div className="field">
        <label htmlFor="auth-email" className="field__label">
          Email
        </label>
        <input
          id="auth-email"
          className="input"
          type="email"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
      </div>
      {!otpSent ? (
        <div className="button-grid">
          <button
            type="button"
            className="button button--primary"
            disabled={busy}
            onClick={() => void handleSendOtp()}
          >
            {busy ? 'Mengirim…' : 'Kirim kode OTP'}
          </button>
          <button type="button" className="button" onClick={handleGoogleLogin}>
            Masuk dengan Google
          </button>
        </div>
      ) : (
        <div className="stack">
          <div className="field">
            <label htmlFor="auth-otp" className="field__label">
              Kode OTP
            </label>
            <input
              id="auth-otp"
              className="input"
              inputMode="numeric"
              autoComplete="one-time-code"
              value={otp}
              onChange={(e) => setOtp(e.target.value)}
            />
          </div>
          <button
            type="button"
            className="button button--primary"
            disabled={busy}
            onClick={() => void handleVerifyOtp()}
          >
            {busy ? 'Memverifikasi…' : 'Verifikasi & Masuk'}
          </button>
        </div>
      )}
    </div>
  )
}
