import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiRequest } from './api'
import { idbGet, idbRemove, idbSet } from './offlineStore'

describe('offlineStore & api client (PRD I1, I7, K3)', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    vi.useRealTimers()
    window.localStorage.clear()
  })

  it('persists, reads, and removes values via fallback storage', async () => {
    await idbSet('gymplan.test', { count: 3 })
    expect(await idbGet<{ count: number }>('gymplan.test')).toEqual({ count: 3 })
    await idbRemove('gymplan.test')
    expect(await idbGet('gymplan.test')).toBeNull()
  })

  it('parses I7 error envelopes cleanly and passes bearer token', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce({
      ok: false,
      status: 403,
      json: async () => ({
        error: { code: 'STATUS_BLOCKED', message: 'Diblokir', field: null },
      }),
    })
    vi.stubGlobal('fetch', fetchMock)

    const result = await apiRequest('/nutrition/target', {
      getAuthToken: () => 'tok-123',
    })
    expect(result).toEqual({
      ok: false,
      status: 403,
      error: { code: 'STATUS_BLOCKED', message: 'Diblokir', field: null },
    })
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe('Bearer tok-123')
  })

  it('times out requests after 10 seconds per PRD K3', async () => {
    vi.useFakeTimers()
    vi.stubGlobal(
      'fetch',
      vi.fn((_url, init: RequestInit) => {
        return new Promise((_resolve, reject) => {
          init.signal?.addEventListener('abort', () => {
            reject(new DOMException('Aborted', 'AbortError'))
          })
        })
      }),
    )

    const pending = apiRequest('/plans', { timeoutMs: 10_000 })
    await vi.advanceTimersByTimeAsync(10_000)
    const result = await pending
    expect(result.ok).toBe(false)
    if (!result.ok) {
      expect(result.error.code).toBe('TIMEOUT')
    }
  })
})
