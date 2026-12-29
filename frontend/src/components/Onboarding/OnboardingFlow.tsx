import { useState } from 'react'
import { apiRequest } from '../../lib/api'

export type ScreeningAnswer = 'ya' | 'tidak' | 'tidak_ingin_menjawab'
export type TrainingStatus = 'aktif' | 'ditahan' | 'nonaktif'
export type NutritionStatus = 'target' | 'tanpa_target' | 'tersembunyi'

export interface OnboardingState {
  trainingStatus: TrainingStatus
  nutritionStatus: NutritionStatus
  referral?: string | null
  screeningId?: string
}

const SCREENING_QUESTIONS: Array<{ id: string; text: string }> = [
  { id: 'q1', text: 'Pernah diberi tahu dokter memiliki masalah jantung?' },
  { id: 'q2', text: 'Pernah merasa nyeri dada saat istirahat atau beraktivitas?' },
  { id: 'q3', text: 'Pernah kehilangan keseimbangan karena pusing atau hampir pingsan?' },
  { id: 'q4', text: 'Memiliki kondisi kronis atau cedera yang memengaruhi latihan?' },
  { id: 'q5', text: 'Sedang hamil atau baru melahirkan kurang dari 6 bulan?' },
  { id: 'q6', text: 'Mengonsumsi obat rutin yang memengaruhi detak jantung atau tekanan darah?' },
  { id: 'q7', text: 'Pernah atau sedang mengalami kesulitan terkait pola makan atau citra tubuh?' },
  { id: 'q8', text: 'Pernah pingsan saat atau setelah olahraga dalam 12 bulan terakhir?' },
  { id: 'q9', text: 'Memiliki nyeri sendi aktif yang memburuk saat digerakkan?' },
  { id: 'q10', text: 'Ada alasan kesehatan lain yang membuat Anda ragu berolahraga?' },
]

const DAY_LABELS = [
  { id: 0, label: 'Sn' },
  { id: 1, label: 'Sl' },
  { id: 2, label: 'Rb' },
  { id: 3, label: 'Km' },
  { id: 4, label: 'Jm' },
  { id: 5, label: 'Sb' },
  { id: 6, label: 'Mg' },
]

const EQUIPMENT_OPTIONS = ['barbell', 'dumbbell', 'mesin', 'kabel', 'kettlebell', 'bodyweight']
const ALLERGY_OPTIONS = ['tidak ada', 'kacang', 'susu', 'telur', 'udang', 'ikan', 'kedelai', 'gluten', 'lainnya']
const INJURY_AREAS = [
  'bahu',
  'siku',
  'pergelangan tangan',
  'punggung bawah',
  'pinggul',
  'lutut',
  'pergelangan kaki',
  'leher',
] as const
type InjuryStatusOption = 'tidak' | 'nyeri' | 'riwayat'

export interface OnboardingFlowProps {
  apiBase?: string
  getAuthToken?: () => string | null
  onComplete: (state: OnboardingState) => void
  onCancel?: () => void
}

export function OnboardingFlow({
  apiBase = '/v1',
  getAuthToken,
  onComplete,
  onCancel,
}: OnboardingFlowProps) {
  const [step, setStep] = useState<'scr01' | 'scr02' | 'scr03' | 'scr04' | 'scr05' | 'scr06'>('scr01')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [showPrivacy, setShowPrivacy] = useState(false)

  // SCR-01
  const [consentService, setConsentService] = useState(false)
  const [consentCrossBorder, setConsentCrossBorder] = useState(false)

  // SCR-02
  const [birthDate, setBirthDate] = useState('')

  // SCR-03 & SCR-04
  const [qIndex, setQIndex] = useState(0)
  const [answers, setAnswers] = useState<Record<string, ScreeningAnswer>>({})
  const [screeningId, setScreeningId] = useState<string | undefined>()
  const [trainingStatus, setTrainingStatus] = useState<TrainingStatus>('aktif')
  const [nutritionStatus, setNutritionStatus] = useState<NutritionStatus>('target')
  const [referral, setReferral] = useState<string | null>(null)
  const [clearedOn, setClearedOn] = useState('')

  // SCR-05
  const [sexBmr, setSexBmr] = useState<'pria' | 'wanita'>('wanita')
  const [heightCm, setHeightCm] = useState('160')
  const [weightKg, setWeightKg] = useState('70')
  const [workActivity, setWorkActivity] = useState<'duduk' | 'berdiri' | 'fisik'>('duduk')

  // SCR-06
  const [goal, setGoal] = useState<'naik_otot' | 'turun_lemak' | 'kekuatan'>('turun_lemak')
  const [experienceMonths, setExperienceMonths] = useState('0')
  const [recentlyActive, setRecentlyActive] = useState(true)
  const [trainingDays, setTrainingDays] = useState<number[]>([1, 3, 5])
  const [sessionMinutes, setSessionMinutes] = useState<30 | 45 | 60 | 75 | 90>(60)
  const [equipment, setEquipment] = useState<string[]>(['dumbbell'])
  const [injuries, setInjuries] = useState<Record<string, InjuryStatusOption>>({})
  const [allergies, setAllergies] = useState<string[]>([])
  const [dietPattern, setDietPattern] = useState<'bebas' | 'vegetarian' | 'vegan'>('bebas')
  const [foodBudgetIdr, setFoodBudgetIdr] = useState('35000')

  const isHiddenNutrition = nutritionStatus === 'tersembunyi'

  async function submitConsents() {
    if (!consentService || !consentCrossBorder) {
      setError('Kedua persetujuan layanan kesehatan dan lintas batas wajib dicentang untuk lanjut.')
      return
    }
    setBusy(true)
    setError(null)
    for (const purpose of ['service', 'cross_border'] as const) {
      const res = await apiRequest('/consents', {
        apiBase,
        method: 'POST',
        getAuthToken,
        body: { purpose, doc_version: '2026-12-01' },
      })
      if (!res.ok) {
        setError(res.error.message)
        setBusy(false)
        return
      }
    }
    setBusy(false)
    setStep('scr02')
  }

  async function submitAge() {
    if (!birthDate) {
      setError('Tanggal lahir wajib diisi.')
      return
    }
    setBusy(true)
    setError(null)
    const res = await apiRequest<{ eligible: boolean }>('/age-check', {
      apiBase,
      method: 'POST',
      getAuthToken,
      body: { birth_date: birthDate },
    })
    setBusy(false)
    if (!res.ok) {
      setError(res.error.message)
      return
    }
    if (!res.data.eligible) {
      setError('Layanan ini hanya untuk usia 19–60 tahun. Data Anda tidak disimpan.')
      return
    }
    setStep('scr03')
  }

  async function answerQuestion(value: ScreeningAnswer) {
    const current = SCREENING_QUESTIONS[qIndex]
    const nextAnswers = { ...answers, [current.id]: value }
    setAnswers(nextAnswers)
    setError(null)

    if (qIndex < SCREENING_QUESTIONS.length - 1) {
      setQIndex((i) => i + 1)
      return
    }

    setBusy(true)
    const res = await apiRequest<{
      id: string
      training_status: TrainingStatus
      nutrition_status: NutritionStatus
      referral: string | null
    }>('/screenings', {
      apiBase,
      method: 'POST',
      getAuthToken,
      body: { answers: nextAnswers },
    })
    setBusy(false)
    if (!res.ok) {
      setError(res.error.message)
      return
    }
    setScreeningId(res.data.id)
    setTrainingStatus(res.data.training_status)
    setNutritionStatus(res.data.nutrition_status)
    setReferral(res.data.referral)
    if (res.data.training_status === 'aktif') {
      setStep('scr05')
    } else {
      setStep('scr04')
    }
  }

  async function submitClearance() {
    if (!screeningId || !clearedOn) {
      setError('Tanggal izin tenaga kesehatan wajib diisi.')
      return
    }
    setBusy(true)
    setError(null)
    const res = await apiRequest<{ training_status: TrainingStatus; nutrition_status: NutritionStatus }>(
      '/clearances',
      {
        apiBase,
        method: 'POST',
        getAuthToken,
        body: { screening_id: screeningId, cleared_on: clearedOn },
      },
    )
    setBusy(false)
    if (!res.ok) {
      setError(res.error.message)
      return
    }
    setTrainingStatus(res.data.training_status)
    setNutritionStatus(res.data.nutrition_status)
    setStep('scr05')
  }

  function toggleDay(day: number) {
    setTrainingDays((prev) =>
      prev.includes(day) ? prev.filter((d) => d !== day) : [...prev, day].sort((a, b) => a - b),
    )
  }

  function toggleItem(list: string[], value: string, setter: (next: string[]) => void) {
    setter(list.includes(value) ? list.filter((i) => i !== value) : [...list, value])
  }

  async function submitProfileAndPlan() {
    if (trainingDays.length < 2 || trainingDays.length > 6) {
      setError('Pilih 2 sampai 6 hari latihan.')
      return
    }
    if (equipment.length === 0) {
      setError('Pilih minimal satu alat yang tersedia.')
      return
    }
    setBusy(true)
    setError(null)
    const body: Record<string, unknown> = {
      sex_bmr: sexBmr,
      work_activity: workActivity,
      recently_active: recentlyActive,
      experience_months: Number(experienceMonths),
      goal,
      training_days: trainingDays,
      session_minutes: sessionMinutes,
      equipment,
      injuries: Object.entries(injuries)
        .filter(([, status]) => status === 'nyeri' || status === 'riwayat')
        .map(([area, status]) => ({ area, status })),
      allergies,
      diet_pattern: dietPattern,
      food_budget_idr: isHiddenNutrition ? null : Number(foodBudgetIdr),
    }
    if (!isHiddenNutrition) {
      body.height_cm = Number(heightCm)
      body.weight_kg = Number(weightKg)
    }

    const profRes = await apiRequest('/profile', {
      apiBase,
      method: 'PUT',
      getAuthToken,
      body,
    })
    if (!profRes.ok) {
      setError(profRes.error.message)
      setBusy(false)
      return
    }

    if (trainingStatus === 'aktif') {
      await apiRequest('/plans', { apiBase, method: 'POST', getAuthToken })
    }
    setBusy(false)
    onComplete({ trainingStatus, nutritionStatus, referral, screeningId })
  }

  return (
    <section className="panel" aria-labelledby="onboarding-heading">
      {error && (
        <div role="alert" className="alert-box alert-box--danger">
          <p className="alert-box__text">{error}</p>
        </div>
      )}

      {step === 'scr01' && (
        <div className="stack">
          <h2 id="onboarding-heading" className="panel__title">
            Persetujuan (SCR-01)
          </h2>
          <p className="panel__hint">
            Kami memproses data kesehatanmu untuk menyusun rencana. Bukan pengganti tenaga kesehatan.
          </p>
          <button type="button" className="button" onClick={() => setShowPrivacy((v) => !v)}>
            {showPrivacy ? 'Tutup pemberitahuan privasi' : 'Baca pemberitahuan privasi'}
          </button>
          {showPrivacy && (
            <p className="notice__text">
              Data digunakan hanya untuk menyusun rencana latihan/gizi sesuai UU 27/2022 dan
              dapat diunduh atau dihapus kapan saja di tab Profil.
            </p>
          )}
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={consentService}
              onChange={(e) => setConsentService(e.target.checked)}
            />
            <span>Saya setuju pemrosesan data untuk layanan</span>
          </label>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={consentCrossBorder}
              onChange={(e) => setConsentCrossBorder(e.target.checked)}
            />
            <span>Saya setuju data diproses di Singapura</span>
          </label>
          <div className="button-grid">
            <button
              type="button"
              className="button button--primary"
              disabled={busy}
              onClick={() => void submitConsents()}
            >
              {busy ? 'Menyimpan' : 'Lanjut'}
            </button>
            <button type="button" className="button" onClick={onCancel}>
              Tidak setuju
            </button>
          </div>
        </div>
      )}

      {step === 'scr02' && (
        <div className="stack">
          <h2 id="onboarding-heading" className="panel__title">
            Usia (SCR-02)
          </h2>
          <div className="field">
            <label htmlFor="birth-date" className="field__label">
              Tanggal lahir
            </label>
            <input
              id="birth-date"
              className="input"
              type="date"
              value={birthDate}
              onChange={(e) => setBirthDate(e.target.value)}
            />
          </div>
          <button
            type="button"
            className="button button--primary"
            disabled={busy}
            onClick={() => void submitAge()}
          >
            {busy ? 'Menyimpan' : 'Lanjut'}
          </button>
        </div>
      )}

      {step === 'scr03' && (
        <div className="stack">
          <h2 id="onboarding-heading" className="panel__title">
            Skrining ({qIndex + 1} dari {SCREENING_QUESTIONS.length})
          </h2>
          <p>{SCREENING_QUESTIONS[qIndex].text}</p>
          <div className="button-grid">
            <button type="button" className="button" disabled={busy} onClick={() => void answerQuestion('ya')}>
              Ya
            </button>
            <button type="button" className="button button--primary" disabled={busy} onClick={() => void answerQuestion('tidak')}>
              Tidak
            </button>
            <button
              type="button"
              className="button"
              disabled={busy}
              onClick={() => void answerQuestion('tidak_ingin_menjawab')}
            >
              Tidak ingin menjawab
            </button>
          </div>
        </div>
      )}

      {step === 'scr04' && (
        <div className="stack">
          <h2 id="onboarding-heading" className="panel__title">
            Rujukan (SCR-04)
          </h2>
          <p className="panel__hint">
            Rencana latihan ditahan dulu. Konsultasikan ke {referral ?? 'tenaga kesehatan'}.
          </p>
          {trainingStatus === 'ditahan' && (
            <>
              <div className="field">
                <label htmlFor="cleared-on" className="field__label">
                  Tanggal izin tenaga kesehatan
                </label>
                <input
                  id="cleared-on"
                  className="input"
                  type="date"
                  value={clearedOn}
                  onChange={(e) => setClearedOn(e.target.value)}
                />
              </div>
              <button
                type="button"
                className="button button--primary"
                disabled={busy}
                onClick={() => void submitClearance()}
              >
                {busy ? 'Menyimpan' : 'Saya sudah mendapat izin'}
              </button>
            </>
          )}
          <button
            type="button"
            className="button"
            onClick={() => onComplete({ trainingStatus, nutritionStatus, referral, screeningId })}
          >
            Lanjut tanpa rencana
          </button>
        </div>
      )}

      {step === 'scr05' && (
        <div className="stack">
          <h2 id="onboarding-heading" className="panel__title">
            Data tubuh (SCR-05)
          </h2>
          <div className="field">
            <label htmlFor="sex-bmr" className="field__label">
              Jenis kelamin untuk rumus
            </label>
            <select
              id="sex-bmr"
              className="input"
              value={sexBmr}
              onChange={(e) => setSexBmr(e.target.value as 'pria' | 'wanita')}
            >
              <option value="wanita">Wanita</option>
              <option value="pria">Pria</option>
            </select>
          </div>
          {!isHiddenNutrition && (
            <>
              <div className="field">
                <label htmlFor="height-cm" className="field__label">
                  Tinggi (cm)
                </label>
                <input
                  id="height-cm"
                  className="input"
                  type="number"
                  min={130}
                  max={220}
                  value={heightCm}
                  onChange={(e) => setHeightCm(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="weight-kg" className="field__label">
                  Berat (kg)
                </label>
                <input
                  id="weight-kg"
                  className="input"
                  type="number"
                  step="0.1"
                  min={35}
                  max={250}
                  value={weightKg}
                  onChange={(e) => setWeightKg(e.target.value)}
                />
              </div>
            </>
          )}
          <div className="field">
            <label htmlFor="work-activity" className="field__label">
              Aktivitas kerja
            </label>
            <select
              id="work-activity"
              className="input"
              value={workActivity}
              onChange={(e) => setWorkActivity(e.target.value as 'duduk' | 'berdiri' | 'fisik')}
            >
              <option value="duduk">Duduk</option>
              <option value="berdiri">Berdiri</option>
              <option value="fisik">Fisik</option>
            </select>
          </div>
          <button type="button" className="button button--primary" onClick={() => setStep('scr06')}>
            Lanjut
          </button>
        </div>
      )}

      {step === 'scr06' && (
        <div className="stack">
          <h2 id="onboarding-heading" className="panel__title">
            Preferensi (SCR-06)
          </h2>
          <div className="field">
            <label htmlFor="goal" className="field__label">
              Target
            </label>
            <select
              id="goal"
              className="input"
              value={goal}
              onChange={(e) => setGoal(e.target.value as 'naik_otot' | 'turun_lemak' | 'kekuatan')}
            >
              <option value="naik_otot">Otot</option>
              <option value="turun_lemak">Turun lemak</option>
              <option value="kekuatan">Kekuatan</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="exp-months" className="field__label">
              Pengalaman (bulan)
            </label>
            <input
              id="exp-months"
              className="input"
              type="number"
              min={0}
              max={600}
              value={experienceMonths}
              onChange={(e) => setExperienceMonths(e.target.value)}
            />
          </div>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={recentlyActive}
              onChange={(e) => setRecentlyActive(e.target.checked)}
            />
            <span>Sudah aktif 3 bulan terakhir</span>
          </label>
          <fieldset className="fieldset">
            <legend className="fieldset__legend">Hari latihan</legend>
            <div className="button-grid">
              {DAY_LABELS.map((d) => (
                <button
                  key={d.id}
                  type="button"
                  aria-pressed={trainingDays.includes(d.id)}
                  className={`button${trainingDays.includes(d.id) ? ' button--primary' : ''}`}
                  onClick={() => toggleDay(d.id)}
                >
                  {d.label}
                </button>
              ))}
            </div>
          </fieldset>
          <div className="field">
            <label htmlFor="session-min" className="field__label">
              Durasi (menit)
            </label>
            <select
              id="session-min"
              className="input"
              value={sessionMinutes}
              onChange={(e) => setSessionMinutes(Number(e.target.value) as 30 | 45 | 60 | 75 | 90)}
            >
              {[30, 45, 60, 75, 90].map((m) => (
                <option key={m} value={m}>
                  {m} menit
                </option>
              ))}
            </select>
          </div>
          <fieldset className="fieldset">
            <legend className="fieldset__legend">Alat tersedia</legend>
            <div className="button-grid">
              {EQUIPMENT_OPTIONS.map((item) => (
                <label key={item} className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={equipment.includes(item)}
                    onChange={() => toggleItem(equipment, item, setEquipment)}
                  />
                  <span>{item}</span>
                </label>
              ))}
            </div>
          </fieldset>
          <fieldset className="fieldset">
            <legend className="fieldset__legend">Daftar cedera (8 area)</legend>
            <div className="button-grid">
              {INJURY_AREAS.map((area) => (
                <div key={area} className="field">
                  <label htmlFor={`injury-${area}`} className="field__label">
                    {area}
                  </label>
                  <select
                    id={`injury-${area}`}
                    className="input"
                    value={injuries[area] ?? 'tidak'}
                    onChange={(e) =>
                      setInjuries((prev) => ({
                        ...prev,
                        [area]: e.target.value as InjuryStatusOption,
                      }))
                    }
                  >
                    <option value="tidak">Tidak ada</option>
                    <option value="nyeri">Nyeri aktif</option>
                    <option value="riwayat">Riwayat</option>
                  </select>
                </div>
              ))}
            </div>
          </fieldset>
          <fieldset className="fieldset">
            <legend className="fieldset__legend">Alergi makanan</legend>
            <div className="button-grid">
              {ALLERGY_OPTIONS.map((item) => (
                <label key={item} className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={allergies.includes(item)}
                    onChange={() => toggleItem(allergies, item, setAllergies)}
                  />
                  <span>{item}</span>
                </label>
              ))}
            </div>
          </fieldset>
          <div className="field">
            <label htmlFor="diet-pattern" className="field__label">
              Pola makan
            </label>
            <select
              id="diet-pattern"
              className="input"
              value={dietPattern}
              onChange={(e) => setDietPattern(e.target.value as 'bebas' | 'vegetarian' | 'vegan')}
            >
              <option value="bebas">Bebas</option>
              <option value="vegetarian">Vegetarian</option>
              <option value="vegan">Vegan</option>
            </select>
          </div>
          {!isHiddenNutrition && (
            <div className="field">
              <label htmlFor="budget-idr" className="field__label">
                Anggaran makan per hari (Rp)
              </label>
              <input
                id="budget-idr"
                className="input"
                type="number"
                min={15000}
                max={500000}
                value={foodBudgetIdr}
                onChange={(e) => setFoodBudgetIdr(e.target.value)}
              />
            </div>
          )}
          <button
            type="button"
            className="button button--primary"
            disabled={busy}
            onClick={() => void submitProfileAndPlan()}
          >
            {busy ? 'Menyimpan' : 'Buat rencana'}
          </button>
        </div>
      )}
    </section>
  )
}
