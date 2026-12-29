import { useState } from 'react'
import { apiRequest } from '../../lib/api'
import { IconMeal } from '../Icons'

interface MealItem {
  name_id: string
  portions: number
  price_idr: number
  price_label?: string | null
}

interface MealGroup {
  meal_no: number
  meal_kcal: number
  items: MealItem[]
}

interface MenuResponse {
  total_kcal: number
  total_protein_g: number
  total_fat_g: number
  total_carb_g: number
  total_idr: number
  shortfall_idr: number
  meals: MealGroup[]
}

export interface MealPanelProps {
  apiBase?: string
  getAuthToken?: () => string | null
  hidden?: boolean
}

export function MealPanel({ apiBase = '/v1', getAuthToken, hidden = false }: MealPanelProps) {
  const [city, setCity] = useState('Jakarta')
  const [day, setDay] = useState(() => new Date().toISOString().slice(0, 10))
  const [menu, setMenu] = useState<MenuResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  if (hidden) {
    return null
  }

  async function generateMenu() {
    setLoading(true)
    setError(null)
    const res = await apiRequest<MenuResponse>('/menus', {
      apiBase,
      method: 'POST',
      getAuthToken,
      body: { day, city },
    })
    setLoading(false)
    if (!res.ok) {
      setError(res.error.message)
      return
    }
    setMenu(res.data)
  }

  return (
    <section className="panel" aria-labelledby="makan-heading">
      <div className="panel__header">
        <span className="panel__icon" aria-hidden="true">
          <IconMeal />
        </span>
        <div>
          <h2 id="makan-heading" className="panel__title">
            Makan harian
          </h2>
          <p className="panel__hint">Menu menyesuaikan alergi, pola makan, dan anggaran lokal.</p>
        </div>
      </div>
      {error && (
        <div role="alert" className="alert-box alert-box--danger">
          <p className="alert-box__text">{error}</p>
        </div>
      )}
      <div className="field">
        <label htmlFor="menu-city" className="field__label">
          Kota survei harga
        </label>
        <input
          id="menu-city"
          className="input"
          value={city}
          onChange={(e) => setCity(e.target.value)}
        />
      </div>
      <div className="field">
        <label htmlFor="menu-day" className="field__label">
          Tanggal menu
        </label>
        <input
          id="menu-day"
          className="input"
          type="date"
          value={day}
          onChange={(e) => setDay(e.target.value)}
        />
      </div>
      <button
        type="button"
        className="button button--primary"
        disabled={loading}
        onClick={() => void generateMenu()}
      >
        {loading ? 'Menyusun…' : 'Buat menu lain'}
      </button>

      {!menu && !loading && (
        <p className="panel__hint">
          Belum ada menu dalam filter ini. Target dan menu ditampilkan sesuai status gizi.
        </p>
      )}

      {menu && (
        <div className="stack">
          <p className="figure">
            {menu.total_kcal} kkal · P {menu.total_protein_g} · L {menu.total_fat_g} · K{' '}
            {menu.total_carb_g}
          </p>
          <p className="panel__hint">
            Total Rp{menu.total_idr.toLocaleString('id-ID')}
            {menu.shortfall_idr > 0
              ? ` (kurang Rp${menu.shortfall_idr.toLocaleString('id-ID')} dari anggaran)`
              : ''}
          </p>
          <ul className="log-list">
            {menu.meals.map((m) => (
              <li key={m.meal_no} className="explain-card">
                <span className="explain-card__title">
                  Makan {m.meal_no} ({m.meal_kcal} kkal)
                </span>
                <ul className="app__steps">
                  {m.items.map((it, idx) => (
                    <li key={`${m.meal_no}-${idx}`}>
                      {it.name_id} × {it.portions} — Rp{it.price_idr.toLocaleString('id-ID')}{' '}
                      {it.price_label && <span className="badge">{it.price_label}</span>}
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}
