"""Pustaka template tersimpan: satu file JSON per template di data/templates/.

ID kosong berarti "Utama", yaitu konten di data/konten.json (atau default bawaan).
Isi file template sama dengan dokumen konten, ditambah field "nama".
"""

import json
import os
import re
from pathlib import Path
from typing import Any

from . import config, content
from .config import ConfigError

NAMA_UTAMA = "Utama"
MAX_NAMA = 60
_ID_RE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


def path_template(tid: str) -> Path:
    """Lokasi file untuk ID template. ID kosong = konten utama."""
    if not tid:
        return config.CONTENT_FILE
    if not _ID_RE.fullmatch(tid):
        raise ConfigError(f"ID template tidak valid: {tid!r}.")
    return config.TEMPLATE_KONTEN_DIR / f"{tid}.json"


def pastikan_ada(tid: str) -> Path:
    """Seperti path_template, tapi template yang sudah dihapus dianggap error.

    Penting: content.muat() memberi konten default kalau file tidak ada, sehingga tanpa cek ini
    template yang hilang akan diam-diam terkirim sebagai email default.
    """
    p = path_template(tid)
    if tid and not p.exists():
        raise ConfigError(f"Template '{tid}' tidak ditemukan. Mungkin sudah dihapus.")
    return p


def nama_template(tid: str) -> str:
    if not tid:
        return NAMA_UTAMA
    try:
        with open(path_template(tid), "r", encoding="utf-8") as f:
            return str(json.load(f).get("nama") or tid)
    except Exception:
        # File rusak tetap muncul di daftar supaya bisa dibuka lalu dihapus
        return tid


def daftar() -> list[dict[str, str]]:
    """Semua template tersimpan (tanpa Utama), urut nama."""
    if not config.TEMPLATE_KONTEN_DIR.is_dir():
        return []
    hasil = [
        {"id": p.stem, "nama": nama_template(p.stem)}
        for p in config.TEMPLATE_KONTEN_DIR.glob("*.json")
        if _ID_RE.fullmatch(p.stem)
    ]
    return sorted(hasil, key=lambda t: t["nama"].lower())


def muat(tid: str = "") -> dict[str, Any]:
    return content.muat(pastikan_ada(tid))


def _tulis(path: Path, nama: str, doc: dict[str, Any]):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"nama": nama, **doc}, f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception as e:
        tmp.unlink(missing_ok=True)
        raise ConfigError(f"Gagal menyimpan template: {e}") from e


def buat(nama: str, doc: dict[str, Any]) -> str:
    """Simpan dokumen sebagai template baru dan kembalikan ID-nya."""
    nama = " ".join(str(nama or "").split())
    if not 1 <= len(nama) <= MAX_NAMA:
        raise ConfigError(f"Nama template harus diisi (1–{MAX_NAMA} karakter).")
    if nama.lower() in [NAMA_UTAMA.lower()] + [t["nama"].lower() for t in daftar()]:
        raise ConfigError(f"Nama template '{nama}' sudah dipakai.")
    tid = re.sub(r"[^a-z0-9]+", "-", nama.lower()).strip("-")
    if not tid:
        raise ConfigError("Nama template harus memuat huruf atau angka.")
    dasar, n = tid, 2
    while path_template(tid).exists():
        tid, n = f"{dasar}-{n}", n + 1
    _tulis(path_template(tid), nama, content.validasi_dokumen(doc))
    return tid


def simpan(tid: str, doc: dict[str, Any]):
    """Simpan perubahan ke konten utama (ID kosong) atau ke template yang sudah ada."""
    if not tid:
        content.simpan(doc)
        return
    path = pastikan_ada(tid)
    _tulis(path, nama_template(tid), content.validasi_dokumen(doc))


def hapus(tid: str):
    if not tid:
        raise ConfigError("Konten Utama tidak bisa dihapus.")
    pastikan_ada(tid).unlink()
