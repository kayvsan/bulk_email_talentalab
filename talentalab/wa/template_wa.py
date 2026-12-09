"""Template pesan WA: satu file JSON per template di data/wa_templates/<id>.json."""

import json
import os
import re
import secrets
from datetime import datetime
from pathlib import Path

from .. import config
from ..config import ConfigError
from .pesan import MAKS_KARAKTER

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


def _dir() -> Path:
    return config.WA_TEMPLATE_DIR


def path_template(tid: str) -> Path:
    if not _ID_RE.match(tid or ""):
        raise ConfigError("ID template WA tidak valid.")
    return _dir() / f"{tid}.json"


def _slug(nama: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", nama.lower()).strip("-")[:30] or "template"
    return f"{s}-{secrets.token_hex(2)}"


def daftar() -> list[dict]:
    d = _dir()
    if not d.exists():
        return []
    hasil = []
    for p in sorted(d.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        hasil.append({"id": p.stem, "nama": data.get("nama") or p.stem, "diubah": data.get("diubah", "")})
    return sorted(hasil, key=lambda t: t["nama"].lower())


def muat(tid: str) -> dict:
    p = path_template(tid)
    if not p.exists():
        raise ConfigError("Template WA tidak ditemukan.")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        raise ConfigError(f"Template WA rusak ({p.name}): {e}") from e
    return {"id": tid, "nama": data.get("nama") or tid, "teks": data.get("teks") or "",
            "lampiran": data.get("lampiran") or ""}


def nama_template(tid: str) -> str:
    try:
        return muat(tid)["nama"]
    except ConfigError:
        return "(template WA hilang)"


def validasi(nama: str, teks: str, lampiran: str = "") -> tuple[str, str, str]:
    nama = (nama or "").strip()
    teks = (teks or "").replace("\r\n", "\n").strip()
    if not 1 <= len(nama) <= 60:
        raise ConfigError("Nama template WA harus diisi (1–60 karakter).")
    if not teks and not lampiran:
        raise ConfigError("Isi pesan masih kosong.")
    if len(teks) > MAKS_KARAKTER:
        raise ConfigError(f"Pesan terlalu panjang (maks {MAKS_KARAKTER} karakter).")
    return nama, teks, (lampiran or "").strip()


def simpan(tid: str, nama: str, teks: str, lampiran: str = "") -> str:
    """Simpan template. tid kosong -> template baru. Mengembalikan ID."""
    nama, teks, lampiran = validasi(nama, teks, lampiran)
    if tid:
        p = path_template(tid)
        if not p.exists():
            raise ConfigError("Template WA tidak ditemukan.")
    else:
        tid = _slug(nama)
        p = path_template(tid)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    data = {"nama": nama, "teks": teks, "lampiran": lampiran, "diubah": f"{datetime.now():%Y-%m-%d %H:%M}"}
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)
    return tid


def hapus(tid: str):
    p = path_template(tid)
    if not p.exists():
        raise ConfigError("Template WA tidak ditemukan.")
    p.unlink()


def pastikan_ada(tid: str) -> str:
    if not tid:
        raise ConfigError("Pilih template WA untuk jadwal ini.")
    muat(tid)
    return tid
