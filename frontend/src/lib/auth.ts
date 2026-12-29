/**
 * Supabase Auth helpers (email OTP + Google OAuth) configured strictly through
 * public runtime env vars (VITE_SUPABASE_URL, VITE_SUPABASE_ANON_KEY).
 * Never store service_role keys or secrets here, and keep the access token in
 * memory only (never localStorage) to reduce XSS exposure.
 */

export interface AuthConfig {
  url: string
  anonKey: string
}

export function readAuthConfig(): AuthConfig | null {
  const url = (import.meta.env.VITE_SUPABASE_URL as string | undefined)?.trim()
  const anonKey = (import.meta.env.VITE_SUPABASE_ANON_KEY as string | undefined)?.trim()
  if (!url || !anonKey) return null
  return { url: url.replace(/\/+$/, ''), anonKey }
}

export async function requestEmailOtp(
  email: string,
  config: AuthConfig,
): Promise<{ ok: true } | { ok: false; message: string }> {
  try {
    const res = await fetch(`${config.url}/auth/v1/otp`, {
      method: 'POST',
      headers: {
        apikey: config.anonKey,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ email, create_user: true }),
    })
    if (!res.ok) {
      return { ok: false, message: 'Gagal mengirim kode OTP email. Periksa alamat email.' }
    }
    return { ok: true }
  } catch {
    return { ok: false, message: 'Tidak ada koneksi internet.' }
  }
}

export async function verifyEmailOtp(
  email: string,
  token: string,
  config: AuthConfig,
): Promise<{ ok: true; accessToken: string } | { ok: false; message: string }> {
  try {
    const res = await fetch(`${config.url}/auth/v1/verify`, {
      method: 'POST',
      headers: {
        apikey: config.anonKey,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ email, token, type: 'email' }),
    })
    if (!res.ok) {
      return { ok: false, message: 'Kode OTP tidak valid atau sudah kedaluwarsa.' }
    }
    const data = (await res.json()) as { access_token?: string }
    if (!data.access_token) {
      return { ok: false, message: 'Respons autentikasi tidak lengkap.' }
    }
    return { ok: true, accessToken: data.access_token }
  } catch {
    return { ok: false, message: 'Tidak ada koneksi internet.' }
  }
}

export function buildGoogleOAuthUrl(config: AuthConfig, redirectTo: string): string {
  const params = new URLSearchParams({ provider: 'google', redirect_to: redirectTo })
  return `${config.url}/auth/v1/authorize?${params.toString()}`
}

export function extractHashAccessToken(hash: string): string | null {
  if (!hash || !hash.includes('access_token=')) return null
  const params = new URLSearchParams(hash.replace(/^#/, ''))
  const token = params.get('access_token')
  return token && token.trim() ? token : null
}
