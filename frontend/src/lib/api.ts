/**
 * Typed API client for GymPlan /v1 endpoints.
 * Enforces the 10-second timeout rule (PRD K3) and uniform I7 error envelope.
 */

export const API_TIMEOUT_MS = 10_000

export interface ApiErrorBody {
  code: string
  message: string
  field: string | null
}

export type ApiResult<T> =
  | { ok: true; status: number; data: T }
  | { ok: false; status: number; error: ApiErrorBody }

export interface ApiRequestOptions {
  apiBase?: string
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  getAuthToken?: () => string | null
  timeoutMs?: number
}

export async function apiRequest<T>(
  path: string,
  options: ApiRequestOptions = {},
): Promise<ApiResult<T>> {
  const {
    apiBase = '/v1',
    method = 'GET',
    body,
    getAuthToken,
    timeoutMs = API_TIMEOUT_MS,
  } = options

  const headers: Record<string, string> = {}
  const token = getAuthToken?.()
  if (token) {
    headers.Authorization = `Bearer ${token}`
  }
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
  }

  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), timeoutMs)

  try {
    const res = await fetch(`${apiBase}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    })

    let parsed: unknown = null
    try {
      parsed = await res.json()
    } catch {
      parsed = null
    }

    if (res.ok) {
      return { ok: true, status: res.status, data: parsed as T }
    }

    const envelope = (parsed as { error?: Partial<ApiErrorBody> } | null)?.error
    return {
      ok: false,
      status: res.status,
      error: {
        code: typeof envelope?.code === 'string' ? envelope.code : 'INTERNAL',
        message:
          typeof envelope?.message === 'string'
            ? envelope.message
            : 'Permintaan gagal diproses. Coba lagi.',
        field: typeof envelope?.field === 'string' ? envelope.field : null,
      },
    }
  } catch (err) {
    const isTimeout = err instanceof DOMException && err.name === 'AbortError'
    return {
      ok: false,
      status: 0,
      error: {
        code: isTimeout ? 'TIMEOUT' : 'NETWORK_ERROR',
        message: isTimeout
          ? 'Permintaan melebihi 10 detik. Periksa koneksi lalu coba lagi.'
          : 'Tidak ada koneksi internet. Data tetap aman di perangkat.',
        field: null,
      },
    }
  } finally {
    window.clearTimeout(timer)
  }
}
