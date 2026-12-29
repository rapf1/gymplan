import { useState } from 'react'
import { ExplainPanel } from './components/Explain/ExplainPanel'
import { OfflineSetLogger } from './components/OfflineLog/OfflineSetLogger'
import { SymptomsPanel, type InjuryArea } from './components/Symptoms/SymptomsPanel'

type TabId = 'hari_ini' | 'rencana' | 'makan' | 'progres' | 'profil'

const TABS: Array<{ id: TabId; label: string }> = [
  { id: 'hari_ini', label: 'Hari Ini' },
  { id: 'rencana', label: 'Rencana' },
  { id: 'makan', label: 'Makan' },
  { id: 'progres', label: 'Progres' },
  { id: 'profil', label: 'Profil' },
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
    <div className="shell">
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

        {activeTab === 'hari_ini' && (
          <>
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

            <ExplainPanel />
          </>
        )}

        {activeTab === 'rencana' && (
          <section className="panel" aria-labelledby="rencana-heading">
            <h2 id="rencana-heading" className="panel__title">
              Rencana latihan
            </h2>
            <p className="panel__hint">
              Belum ada rencana aktif. Masuk dan selesaikan skrining untuk menyusun jadwal.
            </p>
          </section>
        )}

        {activeTab === 'makan' && (
          <>
            <section className="panel" aria-labelledby="makan-heading">
              <h2 id="makan-heading" className="panel__title">
                Makan harian
              </h2>
              <p className="panel__hint">
                Belum ada menu dalam filter ini. Target dan menu ditampilkan sesuai status gizi.
              </p>
            </section>
            <ExplainPanel />
          </>
        )}

        {activeTab === 'progres' && (
          <section className="panel" aria-labelledby="progres-heading">
            <h2 id="progres-heading" className="panel__title">
              Progres
            </h2>
            <p className="panel__hint">
              Catat 2 sesi atau 3 timbang untuk melihat ringkasan progres mingguan.
            </p>
          </section>
        )}

        {activeTab === 'profil' && (
          <section className="panel" aria-labelledby="profil-heading">
            <h2 id="profil-heading" className="panel__title">
              Profil dan privasi
            </h2>
            <p className="panel__hint">
              Kelola persetujuan terpisah, unduh data JSON, ajukan keberatan, atau hapus akun.
            </p>
            <ul className="app__steps">
              <li>Persetujuan layanan &amp; lintas batas (`GET/POST /v1/consents`)</li>
              <li>Unduh data pribadi (`GET /v1/export`)</li>
              <li>Keberatan pemrosesan otomatis (`POST /v1/objections`)</li>
              <li>Hapus akun permanen (`DELETE /v1/account`)</li>
            </ul>
          </section>
        )}
      </main>

      <nav className="bottom-nav" aria-label="Navigasi utama">
        {TABS.map((tab) => {
          const active = activeTab === tab.id
          return (
            <button
              key={tab.id}
              type="button"
              className={`bottom-nav__item${active ? ' bottom-nav__item--active' : ''}`}
              aria-current={active ? 'page' : undefined}
              onClick={() => setActiveTab(tab.id)}
            >
              {tab.label}
            </button>
          )
        })}
      </nav>
    </div>
  )
}
