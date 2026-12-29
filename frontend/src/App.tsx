import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { ExplainPanel } from './components/Explain/ExplainPanel'
import {
  IconMeal,
  IconPlan,
  IconProfile,
  IconProgress,
  IconShield,
  IconToday,
} from './components/Icons'
import { MealPanel } from './components/Meal/MealPanel'
import { OfflineSetLogger } from './components/OfflineLog/OfflineSetLogger'
import { OnboardingFlow, type OnboardingState } from './components/Onboarding/OnboardingFlow'
import { PlanPanel } from './components/Plan/PlanPanel'
import { ProfilePanel } from './components/Profile/ProfilePanel'
import { ProgressPanel } from './components/Progress/ProgressPanel'
import { RestTimer } from './components/RestTimer/RestTimer'
import { SymptomsPanel, type InjuryArea } from './components/Symptoms/SymptomsPanel'
import { extractHashAccessToken } from './lib/auth'

type TabId = 'hari_ini' | 'rencana' | 'makan' | 'progres' | 'profil'

const TABS: Array<{ id: TabId; label: string; icon: () => ReactNode }> = [
  { id: 'hari_ini', label: 'Hari Ini', icon: () => <IconToday /> },
  { id: 'rencana', label: 'Rencana', icon: () => <IconPlan /> },
  { id: 'makan', label: 'Makan', icon: () => <IconMeal /> },
  { id: 'progres', label: 'Progres', icon: () => <IconProgress /> },
  { id: 'profil', label: 'Profil', icon: () => <IconProfile /> },
]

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
  const [activeTab, setActiveTab] = useState<TabId>('hari_ini')
  const [showOnboarding, setShowOnboarding] = useState(false)
  const [onboardingState, setOnboardingState] = useState<OnboardingState | null>(null)
  const [accessToken, setAccessToken] = useState<string | null>(() =>
    typeof window !== 'undefined' ? extractHashAccessToken(window.location.hash) : null,
  )
  const [sessionStopped, setSessionStopped] = useState<boolean>(() => readStopped())
  const [blockedAreas, setBlockedAreas] = useState<InjuryArea[]>(() => readBlocked())

  const getAuthToken = useCallback(() => accessToken, [accessToken])

  useEffect(() => {
    if (typeof window !== 'undefined' && window.location.hash.includes('access_token=')) {
      // Strip OAuth token fragment from URL immediately after reading into memory.
      window.history.replaceState(null, '', window.location.pathname + window.location.search)
    }
  }, [])

  const hiddenNutrition = onboardingState?.nutritionStatus === 'tersembunyi'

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
    <div className="shell">
      <header className="topbar">
        <div className="topbar__inner">
          <div className="topbar__brand">
            <span className="brand-mark" aria-hidden="true">G</span>
            <div>
              <h1 className="app__title">GymPlan</h1>
              <p className="app__lede">Latihan beban &amp; gizi · 19–60 tahun</p>
            </div>
          </div>
          <span className={`badge${accessToken ? ' badge--ok' : ''}`}>
            {accessToken ? 'Masuk' : 'Mode luring'}
          </span>
        </div>
      </header>

      <main className="app">
        {/* SAFE-015 (PRD.md:204): disclaimer must show on onboarding & referral screens. */}
        <section className="notice" aria-labelledby="safe-015-label">
          <span className="notice__icon" aria-hidden="true">
            <IconShield />
          </span>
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

        {showOnboarding ? (
          <OnboardingFlow
            getAuthToken={getAuthToken}
            onComplete={(state) => {
              setOnboardingState(state)
              setShowOnboarding(false)
              setActiveTab('hari_ini')
            }}
            onCancel={() => setShowOnboarding(false)}
          />
        ) : (
          <>
            {activeTab === 'hari_ini' && (
              <>
                <section className="hero" aria-label="Ringkasan hari ini">
                  <div className="hero__meta">
                    <span className="badge">Sesi aktif</span>
                    <span className="alert-box__meta">
                      {sessionStopped ? 'Ditahan keselamatan' : 'Siap dijalankan'}
                    </span>
                  </div>
                  <p className="hero__title">Full Body A · Goblet Squat</p>
                  <p className="hero__sub">
                    Catat set satu tangan, pantau istirahat, dan lapor gejala kapan saja bahkan tanpa sinyal.
                  </p>
                  <div className="button-grid--2col">
                    <button
                      type="button"
                      className="button button--primary"
                      onClick={() => setShowOnboarding(true)}
                    >
                      Atur profil
                    </button>
                    <button
                      type="button"
                      className="button"
                      onClick={() => setActiveTab('rencana')}
                    >
                      Lihat rencana
                    </button>
                  </div>
                </section>

                <OfflineSetLogger
                  exerciseId="goblet_squat"
                  exerciseName="Goblet Squat"
                  disabled={sessionStopped}
                  getAuthToken={getAuthToken}
                />

                <RestTimer />

                {blockedAreas.length > 0 && (
                  <p role="status" className="announcement">
                    Area nyeri aktif tercatat: {blockedAreas.join(', ')}. Gerakan pada area ini dihentikan.
                  </p>
                )}

                <SymptomsPanel
                  onStopSession={handleStopSession}
                  onStopExercise={handleStopExercise}
                  getAuthToken={getAuthToken}
                />

                {!hiddenNutrition && <ExplainPanel getAuthToken={getAuthToken} />}
              </>
            )}

            {activeTab === 'rencana' && <PlanPanel getAuthToken={getAuthToken} />}

            {activeTab === 'makan' && (
              <>
                <MealPanel hidden={hiddenNutrition} getAuthToken={getAuthToken} />
                {!hiddenNutrition ? (
                  <ExplainPanel getAuthToken={getAuthToken} />
                ) : (
                  <section className="panel" aria-labelledby="makan-hidden-heading">
                    <h2 id="makan-hidden-heading" className="panel__title">
                      Makan harian
                    </h2>
                    <p className="panel__hint">
                      Target kalori dan menu disembunyikan demi kenyamanan dan keselamatan Anda.
                    </p>
                  </section>
                )}
              </>
            )}

            {activeTab === 'progres' && (
              <ProgressPanel hiddenWeight={hiddenNutrition} getAuthToken={getAuthToken} />
            )}

            {activeTab === 'profil' && (
              <ProfilePanel
                getAuthToken={getAuthToken}
                signedIn={accessToken !== null}
                onAuthToken={setAccessToken}
                onStartOnboarding={() => setShowOnboarding(true)}
              />
            )}
          </>
        )}
      </main>

      <nav className="bottom-nav" aria-label="Navigasi utama">
        {TABS.map((tab) => {
          const active = !showOnboarding && activeTab === tab.id
          return (
            <button
              key={tab.id}
              type="button"
              className={`bottom-nav__item${active ? ' bottom-nav__item--active' : ''}`}
              aria-current={active ? 'page' : undefined}
              onClick={() => {
                setShowOnboarding(false)
                setActiveTab(tab.id)
              }}
            >
              <span className="bottom-nav__icon" aria-hidden="true">
                {tab.icon()}
              </span>
              <span>{tab.label}</span>
            </button>
          )
        })}
      </nav>
    </div>
  )
}
