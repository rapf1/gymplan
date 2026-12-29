export default function App() {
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

      <p className="announcement">
        Kerangka aplikasi siap. Layar fitur dikerjakan di task berikutnya.
      </p>

      <h2 className="app__lede">Yang sudah ada</h2>
      <ol className="app__steps">
        <li>Tema terang dan gelap, warna aksen hijau tua.</li>
        <li>Target sentuh tombol minimal 48 px.</li>
        <li>Aplikasi bisa dipasang di layar utama (PWA).</li>
      </ol>

      {/* Single control so the 48px touch target (NFR-007) is exercised in tests. */}
      <button type="button" className="button button--primary" disabled>
        Kenapa segini?
      </button>
    </main>
  )
}
