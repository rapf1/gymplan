"""Privacy notice content (PDP-003).

Kept as data, separate from the API: the wording must be reviewable by a lawyer
(PRD Lampiran 5) and versioned, so a change here is a version bump rather than a
code change. ``PRIVACY_NOTICE_VERSION`` is the value clients send back as
``doc_version`` -- storing it on every consent is what PDP-004 requires.
"""

from __future__ import annotations

PRIVACY_NOTICE_VERSION = "2026-12-01"

PRIVACY_NOTICE: dict[str, object] = {
    # PDP-003: dasar pemrosesan
    "legal_basis": (
        "Persetujuan eksplisit pengguna untuk pemrosesan data kesehatan "
        "(UU 27/2022 tentang Pelindungan Data Pribadi)."
    ),
    # PDP-003: tujuan
    "purposes": {
        "service": "Menyusun rencana latihan, target gizi, dan menu harian.",
        "research": "Menganalisis data untuk studi kelayakan. Menolak tidak "
        "mengurangi fungsi aplikasi.",
        "llm": "Menjelaskan keluaran rule engine lewat model bahasa. Menolak tidak "
        "mengurangi fungsi aplikasi.",
        "cross_border": "Memproses dan menyimpan data di pusat data Singapura.",
    },
    # PDP-003: jenis data
    "data_kinds": {
        "health": [
            "jawaban skrining Q1-Q10",
            "riwayat cedera",
            "berat badan dan tinggi badan",
            "catatan set latihan",
        ],
        "non_health": ["tanggal lahir", "preferensi latihan", "preferensi makan"],
        "never_collected": ["nomor kartu pembayaran", "biometrik", "lokasi presisi"],
    },
    # PDP-003: masa retensi
    "retention": {
        "active_account": "Selama akun aktif.",
        "after_deletion": "Data aktif dihapus dalam 24 jam (PDP-005).",
        "backups": "Cadangan kedaluwarsa dalam 7 hari (PDP-006).",
        "research": "Data riset anonim disimpan 5 tahun (PDP-008).",
        "inactive": "Akun tanpa aktivitas 24 bulan diberi tahu lalu dihapus "
        "setelah 30 hari (PDP-009).",
    },
    # PDP-003: rincian informasi yang dikumpulkan
    "collected_items": [
        "tanggal lahir dan jenis kelamin untuk rumus energi",
        "tinggi dan berat badan",
        "aktivitas kerja dan pengalaman latihan",
        "jawaban skrining keselamatan",
        "alat yang tersedia dan area cedera",
        "alergi, pola makan, dan anggaran makan",
    ],
    # PDP-003: jangka waktu pemrosesan
    "processing_period": (
        "Diproses terus-menerus selama izin aktif dan selama akun ada, lalu "
        "berhenti saat persetujuan dicabut atau akun dihapus."
    ),
    # PDP-003: hak pengguna
    "user_rights": [
        "melihat data yang disimpan",
        "memperbaiki data yang tidak akurat (PDP-012)",
        "mengekspor data dalam format JSON (FR-014)",
        "menghapus akun dan seluruh data (FR-013)",
        "mencabut persetujuan kapan saja (PDP-013)",
        "mengajukan keberatan atas pemrosesan otomatis (PDP-014)",
    ],
}
