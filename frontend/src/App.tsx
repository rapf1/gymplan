import { useState } from 'react'
import { OfflineSetLogger } from './components/OfflineLog/OfflineSetLogger'
import { SymptomsPanel, type InjuryArea } from './components/Symptoms/SymptomsPanel'

const STOP_KEY = 'gymplan.session_stopped'
const BLOCKED_KEY = 'gymplan.blocked_areas'

function readStopped(): boolean {
  try {
    return window.localStorage.getItem(STOP_KEY) === '1'
  } catch {
    return false
  }
}

function readBlocked(): InjuryArea[] {
  try {
    const raw = window.localStorage.getItem(BLOCKED_KEY)
    const parsed: unknown = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? (parsed as InjuryArea[]) : []
  } catch {
    return []
  }
}

export default function App() {
  const [sessionStopped, setSessionStopped] = useState<boolean>(() => readStopped())
  const [blockedAreas, setBlockedAreas] = useState<InjuryArea[]>(() => readBlocked())

  function handleStopSession() {
    setSessionStopped(true)
    try {
      window.localStorage.setItem(STOP_KEY, '1')
    } catch {
      // Ignore storage restrictions.
    }
  }

  function handleStopExercise(area: InjuryArea) {
    setBlockedAreas((prev) => {
      if (prev.includes(area)) return prev
      const next = [...prev, area]
      try {
        window.localStorage.setItem(BLOCKED_KEY, JSON.stringify(next))
      } catch {
        // Ignore storage restrictions.
      }
      return next
    })
  }

  return (
    <main className="app">
      <h1 className="app__title">GymPlan</h1>
      <p className="app__lede">
        Perencana latihan beban dan makan untuk dewasa 19–60 tahun.
      </p>

      {/* SAFE-015 (PRD.md:204): disclaimer must show on onboarding & referral screens. */}
      <section className="notice" aria-labelledby="safe-015-label">
        <div>
          <p className="notice__label" id="safe-015-label">
            Bukan pengganti tenaga kesehatan
          </p>
          <p className="notice__text">
            GymPlan membantu menyusun rencana, bukan mendiagnosis atau mengobati.
            Kalau ada keluhan, konsultasikan ke tenaga kesehatan.
          </p>
        </div>
      </section>

      <OfflineSetLogger
        exerciseId="goblet_squat"
        exerciseName="Goblet Squat"
        disabled={sessionStopped}
      />

      {blockedAreas.length > 0 && (
        <p role="status" className="announcement">
          Area nyeri aktif tercatat: {blockedAreas.join(', ')}. Gerakan pada area ini dihentikan.
        </p>
      )}

      <SymptomsPanel
        onStopSession={handleStopSession}
        onStopExercise={handleStopExercise}
      />

      {/* Single control so the 48px touch target (NFR-007) is exercised in tests. */}
      <button type="button" className="button button--primary" disabled>
        Kenapa segini?
      </button>
    </main>
  )
}
