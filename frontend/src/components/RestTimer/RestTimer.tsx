import { useEffect, useState } from 'react'
import { IconTimer } from '../Icons'

const PRESETS = [60, 90, 150, 180] as const

function formatSeconds(total: number): string {
  const m = Math.floor(total / 60)
  const s = total % 60
  return `${m}:${String(s).padStart(2, '0')}`
}

export function RestTimer() {
  const [duration, setDuration] = useState<number>(90)
  const [remaining, setRemaining] = useState<number>(90)
  const [running, setRunning] = useState(false)
  const [vibrate, setVibrate] = useState(true)
  const [done, setDone] = useState(false)

  useEffect(() => {
    if (!running) return
    const id = window.setInterval(() => {
      setRemaining((prev) => {
        if (prev <= 1) {
          window.clearInterval(id)
          setRunning(false)
          setDone(true)
          if (vibrate && typeof navigator !== 'undefined' && typeof navigator.vibrate === 'function') {
            navigator.vibrate([180, 100, 180])
          }
          return 0
        }
        return prev - 1
      })
    }, 1000)
    return () => window.clearInterval(id)
  }, [running, vibrate])

  function selectPreset(sec: number) {
    setRunning(false)
    setDone(false)
    setDuration(sec)
    setRemaining(sec)
  }

  function toggleRun() {
    if (remaining === 0) {
      setRemaining(duration)
      setDone(false)
    }
    setRunning((r) => !r)
  }

  function reset() {
    setRunning(false)
    setDone(false)
    setRemaining(duration)
  }

  const ratio = duration > 0 ? remaining / duration : 0
  const circumference = 2 * Math.PI * 44
  const dashOffset = circumference * (1 - ratio)

  return (
    <section className="panel" aria-labelledby="timer-heading">
      <div className="panel__header">
        <span className="panel__icon" aria-hidden="true">
          <IconTimer />
        </span>
        <div>
          <h2 id="timer-heading" className="panel__title">
            Timer istirahat
          </h2>
          <p className="panel__hint">Tanda visual dan getar opsional di antara set.</p>
        </div>
      </div>

      <div className="timer">
        <div className="timer__ring-wrap">
          <svg
            viewBox="0 0 112 112"
            width="112"
            height="112"
            className="timer__ring"
            aria-hidden="true"
          >
            <circle cx="56" cy="56" r="44" fill="none" stroke="var(--color-border)" strokeWidth="8" className="timer__track" />
            <circle
              cx="56"
              cy="56"
              r="44"
              fill="none"
              stroke="var(--color-accent)"
              strokeWidth="8"
              strokeLinecap="round"
              className="timer__progress"
              strokeDasharray={circumference}
              strokeDashoffset={dashOffset}
            />
          </svg>
          <span className="timer__value" aria-live="polite">
            {formatSeconds(remaining)}
          </span>
        </div>

        <div className="timer__controls">
          <div className="preset-grid" role="group" aria-label="Pilih durasi istirahat">
            {PRESETS.map((sec) => (
              <button
                key={sec}
                type="button"
                className={`button chip${duration === sec ? ' chip--active' : ''}`}
                aria-pressed={duration === sec}
                onClick={() => selectPreset(sec)}
              >
                {sec} dtk
              </button>
            ))}
          </div>

          <div className="button-grid--2col">
            <button type="button" className="button button--primary" onClick={toggleRun}>
              {running ? 'Jeda' : remaining === 0 ? 'Ulangi' : 'Mulai'}
            </button>
            <button type="button" className="button" onClick={reset}>
              Reset
            </button>
          </div>

          <label className="checkbox-row" htmlFor="timer-vibrate">
            <input
              id="timer-vibrate"
              type="checkbox"
              checked={vibrate}
              onChange={(e) => setVibrate(e.target.checked)}
            />
            <span>Getar saat selesai</span>
          </label>
        </div>
      </div>

      {done && (
        <p role="status" className="announcement">
          Waktu istirahat selesai — lanjutkan set berikutnya jika sudah siap.
        </p>
      )}
    </section>
  )
}
