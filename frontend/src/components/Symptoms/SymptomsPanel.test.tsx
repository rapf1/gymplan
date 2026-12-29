import { fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { SymptomsPanel } from './SymptomsPanel'

describe('SymptomsPanel (SAFE-011, SAFE-012, SAFE-015)', () => {
  beforeEach(() => {
    window.localStorage.clear()
    vi.restoreAllMocks()
  })

  it('stops the session and shows 112/119 plus disclaimer even when offline', async () => {
    const onStopSession = vi.fn()
    const onStopExercise = vi.fn()
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))

    render(
      <SymptomsPanel
        onStopSession={onStopSession}
        onStopExercise={onStopExercise}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: /nyeri dada/i }))

    expect(onStopSession).toHaveBeenCalledTimes(1)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('112')
    expect(alert).toHaveTextContent('119')
    expect(alert).toHaveTextContent(/bukan pengganti tenaga kesehatan/i)
    expect(alert).toHaveTextContent(/akan disinkronkan/i)

    const queued = JSON.parse(window.localStorage.getItem('gymplan.pending_symptoms') || '[]')
    expect(queued).toHaveLength(1)
    expect(queued[0].type).toBe('nyeri_dada')
  })

  it('stops the exercise and marks area active when joint pain is 4 or higher', async () => {
    const onStopSession = vi.fn()
    const onStopExercise = vi.fn()
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('offline')))

    render(
      <SymptomsPanel
        onStopSession={onStopSession}
        onStopExercise={onStopExercise}
      />,
    )

    fireEvent.change(screen.getByLabelText(/area sendi/i), { target: { value: 'bahu' } })
    fireEvent.change(screen.getByLabelText(/skala nyeri/i), { target: { value: '4' } })
    fireEvent.click(screen.getByRole('button', { name: /lapor nyeri sendi/i }))

    expect(onStopExercise).toHaveBeenCalledWith('bahu', 4)
    expect(onStopSession).not.toHaveBeenCalled()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(/nyeri aktif/i)
    expect(alert).toHaveTextContent(/bukan pengganti tenaga kesehatan/i)
  })

  it('does not stop the exercise when joint pain is 3', async () => {
    const onStopExercise = vi.fn()
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('offline')))

    render(
      <SymptomsPanel
        onStopSession={vi.fn()}
        onStopExercise={onStopExercise}
      />,
    )

    fireEvent.change(screen.getByLabelText(/area sendi/i), { target: { value: 'lutut' } })
    fireEvent.change(screen.getByLabelText(/skala nyeri/i), { target: { value: '3' } })
    fireEvent.click(screen.getByRole('button', { name: /lapor nyeri sendi/i }))

    expect(onStopExercise).not.toHaveBeenCalled()
    expect(await screen.findByRole('status')).toHaveTextContent(/ringan/i)
  })

  it('rejects blank pain score and flushes queued reports on reconnect with auth header', async () => {
    const fetchMock = vi.fn().mockRejectedValueOnce(new TypeError('offline'))
    vi.stubGlobal('fetch', fetchMock)

    render(
      <SymptomsPanel
        onStopSession={vi.fn()}
        onStopExercise={vi.fn()}
        getAuthToken={() => 'jwt-token-test'}
      />,
    )

    fireEvent.change(screen.getByLabelText(/skala nyeri/i), { target: { value: '' } })
    fireEvent.click(screen.getByRole('button', { name: /lapor nyeri sendi/i }))
    expect(screen.getByRole('alert')).toHaveTextContent(/wajib diisi/i)

    fireEvent.click(screen.getByRole('button', { name: /nyeri dada/i }))
    expect(await screen.findByRole('link', { name: /112/i })).toHaveAttribute('href', 'tel:112')
    expect(screen.getByRole('link', { name: /119/i })).toHaveAttribute('href', 'tel:119')
    expect(await screen.findByRole('button', { name: /kirim ulang laporan gejala \(1\)/i })).toBeInTheDocument()

    fetchMock.mockResolvedValueOnce({ ok: true, json: async () => ({}) })
    fireEvent(window, new Event('online'))

    await screen.findByText(/semua laporan gejala berhasil disinkronkan/i)
    expect(fetchMock.mock.calls[1][1].headers.Authorization).toBe('Bearer jwt-token-test')
    expect(JSON.parse(window.localStorage.getItem('gymplan.pending_symptoms') || '[]')).toHaveLength(0)
  })

  it('skips permanent 400 errors so later pending red-flag reports still flush', async () => {
    window.localStorage.setItem(
      'gymplan.pending_symptoms',
      JSON.stringify([
        { clientId: 'bad-1', type: 'nyeri_sendi', reportedAt: '2026-12-29T10:00:00Z' },
        { clientId: 'ok-2', type: 'nyeri_dada', reportedAt: '2026-12-29T10:01:00Z' },
      ]),
    )
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: false, status: 400, json: async () => ({}) })
      .mockResolvedValueOnce({ ok: true, status: 201, json: async () => ({}) })
    vi.stubGlobal('fetch', fetchMock)

    render(<SymptomsPanel onStopSession={vi.fn()} onStopExercise={vi.fn()} />)

    await vi.waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(2)
      expect(screen.queryByRole('button', { name: /kirim ulang laporan gejala/i })).toBeNull()
      expect(JSON.parse(window.localStorage.getItem('gymplan.pending_symptoms') || '[]')).toHaveLength(0)
    })
  })

  it('does not enqueue permanently rejected 400 joint pain reports', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValueOnce({ ok: false, status: 400, json: async () => ({}) }),
    )

    render(<SymptomsPanel onStopSession={vi.fn()} onStopExercise={vi.fn()} />)
    fireEvent.change(screen.getByLabelText(/skala nyeri/i), { target: { value: '5' } })
    fireEvent.click(screen.getByRole('button', { name: /lapor nyeri sendi/i }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(/ditolak server/i)
    expect(JSON.parse(window.localStorage.getItem('gymplan.pending_symptoms') || '[]')).toHaveLength(0)
  })
})
