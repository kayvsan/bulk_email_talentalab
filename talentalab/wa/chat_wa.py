"""Penyimpanan chat WA (runtime/wa_chat.sqlite3) untuk halaman Kotak Masuk.

Berisi pesan masuk dari penerima blast dan pesan keluar (blast, kirim uji, balasan dari
dashboard). Callback neonize datang dari thread Go, jadi semua akses lewat satu lock.
"""

import sqlite3
import threading
import uuid
from datetime import datetime

from .. import config

_LOCK = threading.Lock()
_SKEMA = """
CREATE TABLE IF NOT EXISTS pesan (
    id     TEXT PRIMARY KEY,
    nomor  TEXT NOT NULL,
    arah   TEXT NOT NULL,          -- masuk | keluar
    teks   TEXT NOT NULL DEFAULT '',
    jenis  TEXT NOT NULL DEFAULT 'teks',  -- teks | gambar | dokumen | lainnya
    waktu  TEXT NOT NULL,          -- YYYY-MM-DD HH:MM:SS (waktu lokal)
    dibaca INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS pesan_nomor_waktu ON pesan (nomor, waktu);
"""


def _konek() -> sqlite3.Connection:
    p = config.WA_CHAT_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(p, timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript(_SKEMA)
    return db


def _jalankan(fungsi):
    with _LOCK:
        db = _konek()
        try:
            with db:
                return fungsi(db)
        finally:
            db.close()


def simpan(nomor: str, arah: str, teks: str, jenis: str = "teks", id_pesan: str | None = None,
           waktu: datetime | None = None, dibaca: bool | None = None) -> bool:
    """Simpan satu pesan. ID pesan WA yang sama diabaikan (True = baris baru)."""
    if arah not in ("masuk", "keluar"):
        raise ValueError(f"arah tidak dikenal: {arah!r}")
    dibaca = arah == "keluar" if dibaca is None else dibaca
    baris = (id_pesan or f"lokal-{uuid.uuid4().hex}", nomor, arah, teks or "", jenis,
             f"{waktu or datetime.now():%Y-%m-%d %H:%M:%S}", int(dibaca))
    return _jalankan(lambda db: db.execute(
        "INSERT OR IGNORE INTO pesan (id, nomor, arah, teks, jenis, waktu, dibaca) VALUES (?,?,?,?,?,?,?)",
        baris).rowcount == 1)


def daftar_percakapan() -> list[dict]:
    """Satu baris per nomor yang punya pesan masuk, terbaru di atas."""
    return _jalankan(lambda db: [dict(r) for r in db.execute("""
        SELECT p.nomor, p.teks, p.jenis, p.arah, p.waktu,
               (SELECT COUNT(*) FROM pesan b WHERE b.nomor = p.nomor AND b.arah = 'masuk' AND b.dibaca = 0) AS belum
        FROM pesan p
        WHERE p.rowid = (SELECT q.rowid FROM pesan q WHERE q.nomor = p.nomor
                         ORDER BY q.waktu DESC, q.rowid DESC LIMIT 1)
          AND EXISTS (SELECT 1 FROM pesan m WHERE m.nomor = p.nomor AND m.arah = 'masuk')
        ORDER BY p.waktu DESC, p.rowid DESC
    """)])


def percakapan(nomor: str, batas: int = 200) -> list[dict]:
    """Pesan satu nomor, urut lama -> baru (maksimal `batas` terakhir)."""
    rows = _jalankan(lambda db: [dict(r) for r in db.execute(
        "SELECT * FROM pesan WHERE nomor = ? ORDER BY waktu DESC, rowid DESC LIMIT ?", (nomor, batas))])
    return rows[::-1]


def pernah_dikirimi(nomor: str) -> bool:
    return _jalankan(lambda db: db.execute(
        "SELECT 1 FROM pesan WHERE nomor = ? AND arah = 'keluar' LIMIT 1", (nomor,)).fetchone() is not None)


def tandai_dibaca(nomor: str) -> int:
    return _jalankan(lambda db: db.execute(
        "UPDATE pesan SET dibaca = 1 WHERE nomor = ? AND arah = 'masuk' AND dibaca = 0", (nomor,)).rowcount)


def jumlah_belum_dibaca() -> int:
    if not config.WA_CHAT_FILE.exists():
        return 0
    return _jalankan(lambda db: db.execute(
        "SELECT COUNT(*) FROM pesan WHERE arah = 'masuk' AND dibaca = 0").fetchone()[0])


def penerima_blast(nomor: str) -> bool:
    """Nomor yang pernah kita kirimi (blast terkirim, kirim uji, atau balasan): hanya chat ini yang disimpan."""
    from . import status_wa

    if (status_wa.muat().get(nomor) or {}).get("status") == "terkirim":
        return True
    return pernah_dikirimi(nomor)
