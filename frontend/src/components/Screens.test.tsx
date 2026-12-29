import { fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { MealPanel } from './Meal/MealPanel'
import { OnboardingFlow } from './Onboarding/OnboardingFlow'
import { PlanPanel } from './Plan/PlanPanel'
import { ProfilePanel } from './Profile/ProfilePanel'
import { ProgressPanel } from './Progress/ProgressPanel'
import { RestTimer } from './RestTimer/RestTimer'

describe('Interactive SCR-01..SCR-14 screens', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('walks SCR-01 consents and rejects unchecked continuation', async () => {
    render(<OnboardingFlow onComplete={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'Lanjut' }))
    expect(screen.getByRole('alert')).toHaveTextContent(/wajib dicentang/i)

    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({ ok: true, status: 201, json: async () => ({}) }),
    )
    const checks = screen.getAllByRole('checkbox')
    fireEvent.click(checks[0])
    fireEvent.click(checks[1])
    fireEvent.click(screen.getByRole('button', { name: 'Lanjut' }))

    expect(await screen.findByRole('heading', { name: /usia \(scr-02\)/i })).toBeInTheDocument()
  })

  it('hides MealPanel when nutrition status is tersembunyi (SAFE-014)', () => {
    const { container } = render(<MealPanel hidden />)
    expect(container).toBeEmptyDOMElement()
  })

  it('renders ProgressPanel empty state and hides weight input on SAFE-014', () => {
    render(<ProgressPanel hiddenWeight />)
    expect(screen.getByText(/catat 2 sesi atau 3 timbang/i)).toBeInTheDocument()
    expect(screen.queryByLabelText(/berat hari ini/i)).toBeNull()
  })

  it('loads PlanPanel and opens SCR-09 substitute selector', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({
          id: 'p1',
          status: 'aktif',
          warnings: [],
          sessions: [
            {
              id: 's1',
              template: 'full_a',
              items: [{ id: 'it1', pattern: 'squat', exercise_id: 'goblet', sets: 3 }],
            },
          ],
        }),
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({
          items: [{ id: 'front_squat', name_id: 'Front Squat', equipment: 'barbell' }],
        }),
      })
    vi.stubGlobal('fetch', fetchMock)

    render(<PlanPanel />)
    fireEvent.click(screen.getByRole('button', { name: 'Muat rencana' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Ganti gerakan' }))
    expect(await screen.findByText(/front squat/i)).toBeInTheDocument()
  })

  it('requires double confirmation before account deletion in ProfilePanel', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce({
      ok: true,
      status: 202,
      json: async () => ({ status: 'deleted' }),
    })
    vi.stubGlobal('fetch', fetchMock)

    render(<ProfilePanel />)
    fireEvent.click(screen.getByRole('button', { name: 'Hapus akun' }))
    expect(fetchMock).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Konfirmasi hapus permanen' }))
    expect(await screen.findByText(/telah dihapus/i)).toBeInTheDocument()
  })

  it('shows AuthPanel OTP/Google login and sign-out in ProfilePanel', () => {
    const onAuthToken = vi.fn()
    const { rerender } = render(<ProfilePanel signedIn={false} onAuthToken={onAuthToken} />)
    expect(screen.getByRole('button', { name: 'Kirim kode OTP' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Masuk dengan Google' })).toBeInTheDocument()

    rerender(<ProfilePanel signedIn={true} onAuthToken={onAuthToken} />)
    fireEvent.click(screen.getByRole('button', { name: 'Keluar akun' }))
    expect(onAuthToken).toHaveBeenCalledWith(null)
  })

  it('switches RestTimer presets and toggles run state', () => {
    render(<RestTimer />)
    expect(screen.getByText('1:30')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '150 dtk' }))
    expect(screen.getByText('2:30')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Mulai' }))
    expect(screen.getByRole('button', { name: 'Jeda' })).toBeInTheDocument()
  })
})
