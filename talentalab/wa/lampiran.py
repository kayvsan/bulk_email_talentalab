"""Lampiran pesan WA (gambar / dokumen) yang disimpan di data/wa_lampiran/."""

import re
import secrets
from pathlib import Path

from werkzeug.utils import secure_filename

from .. import config
from ..config import ConfigError

EKSTENSI = {"jpg": "gambar", "jpeg": "gambar", "png": "gambar", "webp": "gambar", "pdf": "dokumen"}
_NAMA_RE = re.compile(r"^[a-f0-9]{8}-[\w.\-]{1,120}$")


def jenis(nama: str) -> str:
    return EKSTENSI.get(nama.rsplit(".", 1)[-1].lower(), "dokumen") if "." in nama else "dokumen"


def path(nama: str) -> Path:
    if not _NAMA_RE.match(nama or ""):
        raise ConfigError("Nama lampiran tidak valid.")
    return config.WA_LAMPIRAN_DIR / nama


def info(nama: str) -> dict | None:
    """Info lampiran untuk tampilan, atau None jika kosong/hilang."""
    if not nama:
        return None
    try:
        p = path(nama)
    except ConfigError:
        return None
    if not p.exists():
        return None
    ukuran = p.stat().st_size
    return {
        "nama": nama,
        "label": nama.split("-", 1)[1],
        "jenis": jenis(nama),
        "ukuran": f"{ukuran / 1024:.0f} KB" if ukuran < 1024 * 1024 else f"{ukuran / 1024 / 1024:.1f} MB",
    }


def simpan(file_storage) -> str:
    """Simpan FileStorage hasil upload. Mengembalikan nama file tersimpan."""
    asli = secure_filename(file_storage.filename or "")
    ext = asli.rsplit(".", 1)[-1].lower() if "." in asli else ""
    if ext not in EKSTENSI:
        raise ConfigError("Format lampiran harus JPG, PNG, WEBP, atau PDF.")
    data = file_storage.read(config.WA_LAMPIRAN_MAKS_MB * 1024 * 1024 + 1)
    if not data:
        raise ConfigError("File lampiran kosong.")
    if len(data) > config.WA_LAMPIRAN_MAKS_MB * 1024 * 1024:
        raise ConfigError(f"Lampiran maksimal {config.WA_LAMPIRAN_MAKS_MB} MB.")
    nama = f"{secrets.token_hex(4)}-{asli[-120:]}"
    p = path(nama)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return nama
