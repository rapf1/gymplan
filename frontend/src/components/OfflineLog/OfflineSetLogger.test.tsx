import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { OfflineSetLogger } from './OfflineSetLogger'

describe('OfflineSetLogger (FR-006, FR-117, NFR-002, NFR-003)', () => {
  beforeEach(() => {
    window.localStorage.clear()
    vi.restoreAllMocks()
  })

  it('persists a logged set offline and restores it after remount', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('offline')))

    const { unmount } = render(
      <OfflineSetLogger exerciseId="goblet_squat" exerciseName="Goblet Squat" />,
    )

    fireEvent.change(screen.getByLabelText(/beban/i), { target: { value: '20' } })
    fireEvent.change(screen.getByLabelText(/^repetisi$/i), { target: { value: '12' } })
    fireEvent.change(screen.getByLabelText(/rir/i), { target: { value: '2' } })
    fireEvent.click(screen.getByRole('button', { name: /simpan set/i }))

    expect(await screen.findByText(/20 kg/i)).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent(/belum tersinkron/i)

    // Simulate closing and reopening the app while still offline (FR-006 acceptance).
    unmount()
    render(<OfflineSetLogger exerciseId="goblet_squat" exerciseName="Goblet Squat" />)

    expect(screen.getByText(/20 kg/i)).toBeInTheDocument()
    expect(screen.getByText(/12 rep/i)).toBeInTheDocument()
  })

  it('syncs queued sets when back online using stable client_id values', async () => {
    const fetchMock = vi.fn().mockRejectedValueOnce(new TypeError('offline'))
    vi.stubGlobal('fetch', fetchMock)

    render(<OfflineSetLogger exerciseId="goblet_squat" exerciseName="Goblet Squat" />)

    fireEvent.change(screen.getByLabelText(/beban/i), { target: { value: '0' } })
    fireEvent.change(screen.getByLabelText(/^repetisi$/i), { target: { value: '10' } })
    fireEvent.change(screen.getByLabelText(/rir/i), { target: { value: '2' } })
    fireEvent.click(screen.getByRole('button', { name: /simpan set/i }))

    expect(await screen.findByText(/0 kg/i)).toBeInTheDocument()

    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ accepted: 1, duplicates: 0, errors: [] }),
    })

    fireEvent(window, new Event('online'))

    await waitFor(() => {
      expect(screen.getByText(/semua log sudah tersinkron/i)).toBeInTheDocument()
    })
    const sentBody = JSON.parse(fetchMock.mock.calls[1][1].body)
    expect(sentBody.sessions[0].sets[0].client_id).toBeTruthy()
    expect(sentBody.sessions[0].sets[0].load_kg).toBe(0)
  })

  it('rejects out-of-range values before saving (FR-117)', () => {
    render(<OfflineSetLogger exerciseId="goblet_squat" exerciseName="Goblet Squat" />)

    fireEvent.change(screen.getByLabelText(/beban/i), { target: { value: '501' } })
    fireEvent.click(screen.getByRole('button', { name: /simpan set/i }))

    expect(screen.getByRole('alert')).toHaveTextContent(/0.*500/i)
    expect(window.localStorage.getItem('gymplan.offline_sets')).toBeNull()
  })

  it('rejects blank input and preserves sets logged while a sync is in flight', async () => {
    let resolveSync!: (value: unknown) => void
    const fetchMock = vi.fn().mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveSync = resolve
        }),
    )
    vi.stubGlobal('fetch', fetchMock)

    render(
      <OfflineSetLogger
        exerciseId="goblet_squat"
        exerciseName="Goblet Squat"
        getAuthToken={() => 'sync-token-123'}
      />,
    )

    fireEvent.change(screen.getByLabelText(/beban/i), { target: { value: '' } })
    fireEvent.click(screen.getByRole('button', { name: /simpan set/i }))
    expect(screen.getByRole('alert')).toHaveTextContent(/wajib diisi/i)

    fireEvent.change(screen.getByLabelText(/beban/i), { target: { value: '20' } })
    fireEvent.click(screen.getByRole('button', { name: /simpan set/i }))
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe('Bearer sync-token-123')

    // Log a second set BEFORE the first sync resolves.
    fetchMock.mockRejectedValueOnce(new TypeError('offline'))
    fireEvent.change(screen.getByLabelText(/beban/i), { target: { value: '22.5' } })
    fireEvent.click(screen.getByRole('button', { name: /simpan set/i }))

    resolveSync({
      ok: true,
      json: async () => ({ accepted: 1, duplicates: 0, errors: [] }),
    })

    await waitFor(() => {
      const stored = JSON.parse(window.localStorage.getItem('gymplan.offline_sets') || '[]')
      expect(stored).toHaveLength(2)
      expect(stored[0].synced).toBe(true)
      expect(stored[1].synced).toBe(false)
    })
  })
})
