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


ROLLING_SEMUA = "*"  # nilai wa_template jadwal: semua template dipakai bergiliran


def pastikan_ada(tid: str) -> str:
    if not tid:
        raise ConfigError("Pilih template WA untuk jadwal ini.")
    if tid == ROLLING_SEMUA:
        if len(daftar()) < 2:
            raise ConfigError("Rolling butuh minimal 2 template WA.")
        return tid
    muat(tid)
    return tid


def nama_untuk_jadwal(tid: str) -> str:
    if tid == ROLLING_SEMUA:
        return f"Rolling semua template ({len(daftar())})"
    return nama_template(tid)


# ---------- Import / format Excel ----------

MAKS_BARIS_IMPOR = 200
MAKS_BYTE_IMPOR = 1024 * 1024
_KOLOM_NAMA = ("nama", "nama template", "nama_template", "judul")
_KOLOM_TEKS = ("pesan", "teks", "isi", "isi pesan", "template")


def buat_format_excel() -> bytes:
    """File .xlsx contoh: kolom 'nama' dan 'pesan', satu template per baris."""
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Template WA"
    ws.append(["nama", "pesan"])
    ws.append(["Promo Kota Batu", "Halo {nama}, kami dari TalentaLab.\n\n"
               "Ada program baru untuk *{nama_ssb}* di {kota}. Info lengkap: {website}"])
    ws.append(["Follow up trial", "Halo {nama}, bagaimana pengalaman {nama_ssb} selama mencoba TalentaLab?"])
    for c in ws[1]:
        c.font = Font(bold=True)
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 90
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _cari_kolom(header: list[str], calon: tuple[str, ...]) -> int | None:
    for i, h in enumerate(header):
        if h in calon:
            return i
    return None


def impor_excel(data: bytes) -> dict:
    """Simpan setiap baris (nama, pesan) sebagai template WA.

    Nama yang sudah ada diperbarui teksnya (lampiran tetap); nama baru dibuat.
    Hasil: {"baru": [...], "diperbarui": [...], "gagal": [(baris, alasan), ...]}.
    """
    from io import BytesIO
    from openpyxl import load_workbook

    if len(data) > MAKS_BYTE_IMPOR:
        raise ConfigError("File terlalu besar (maks 1 MB).")
    try:
        wb = load_workbook(BytesIO(data), read_only=True, data_only=True)
    except Exception as e:
        raise ConfigError(f"File bukan Excel (.xlsx) yang valid: {e}") from e
    try:
        baris = [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    finally:
        wb.close()
    baris = [r for r in baris if any(v not in (None, "") for v in r)]
    if not baris:
        raise ConfigError("File Excel kosong.")

    header = [str(v or "").strip().lower() for v in baris[0]]
    i_nama, i_teks = _cari_kolom(header, _KOLOM_NAMA), _cari_kolom(header, _KOLOM_TEKS)
    if i_nama is None or i_teks is None:
        raise ConfigError("Baris pertama harus berisi judul kolom 'nama' dan 'pesan'.")
    isi = baris[1:]
    if not isi:
        raise ConfigError("Belum ada template di bawah baris judul.")
    if len(isi) > MAKS_BARIS_IMPOR:
        raise ConfigError(f"Terlalu banyak baris (maks {MAKS_BARIS_IMPOR}).")

    ada = {t["nama"].strip().lower(): t["id"] for t in daftar()}
    hasil = {"baru": [], "diperbarui": [], "gagal": []}
    dilihat = set()
    for no, r in enumerate(isi, start=2):  # nomor baris seperti di Excel
        sel = lambda i: str(r[i] if i < len(r) and r[i] is not None else "")
        nama, teks = sel(i_nama).strip(), sel(i_teks)
        kunci = nama.lower()
        if kunci and kunci in dilihat:
            hasil["gagal"].append((no, f'Nama "{nama}" dobel di file.'))
            continue
        try:
            tid = ada.get(kunci, "")
            lampiran = muat(tid)["lampiran"] if tid else ""
            validasi(nama, teks, lampiran)  # cek dulu sebelum menulis
            if tid:
                simpan(tid, nama, teks, lampiran)
                hasil["diperbarui"].append(nama)
            else:
                ada[kunci] = simpan("", nama, teks)
                hasil["baru"].append(nama)
            dilihat.add(kunci)
        except ConfigError as e:
            hasil["gagal"].append((no, str(e)))
    return hasil
