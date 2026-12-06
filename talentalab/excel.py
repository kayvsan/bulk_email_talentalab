"""Semua akses ke data penerima (API, JSON, dan Excel)."""

import json
import os
import time
from collections import Counter
from datetime import date, datetime
from pathlib import Path

try:
    from openpyxl import load_workbook
except ImportError:
    load_workbook = None

from . import api_client, config

# Status yang ditulis ke field "Status"
TERKIRIM = "TERKIRIM"
SIMULASI = "SIMULASI"
DUPLIKAT = "DUPLIKAT"
STATUS_SELESAI = ("TERKIRIM", "UNSUBSCRIBE", "BERHENTI")  # tidak akan dikirimi lagi


def get_data_path(path=None) -> Path:
    p = path or getattr(config, "DATA_FILE", config.EXCEL_FILE)
    return Path(p)


def lock_path(path=None):
    """File sementara '~$nama.xlsx' yang dibuat Microsoft Excel saat file sedang dibuka."""
    p = get_data_path(path)
    return p.with_name("~$" + p.name)


def excel_sedang_dibuka(path=None) -> bool:
    if path is None and config.DATA_SOURCE == "api":
        return False
    p = get_data_path(path)
    if p.suffix.lower() == ".json":
        return False
    return lock_path(p).exists()


# ---------------- JSON (Default Data Store) ----------------

def buka_json(path=None) -> list:
    p = get_data_path(path)
    if not p.exists():
        return []
    with open(p, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, list) else []


def simpan_json(data: list, path=None) -> bool:
    p = get_data_path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        tmp = p.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        tmp.replace(p)
        return True
    except Exception:
        return False


# ---------------- Excel (Fallback / Legacy) ----------------

def buka_sheet(path=None):
    if not load_workbook:
        raise ImportError("openpyxl belum terinstal.")
    p = get_data_path(path)
    wb = load_workbook(p)
    ws = wb[config.SHEET_NAME] if config.SHEET_NAME else wb.active
    return wb, ws


def cari_kolom(ws) -> dict:
    header = {str(c.value).strip().lower(): c.column for c in ws[1] if c.value}
    if "email" not in header:
        raise ValueError("Kolom 'Email' tidak ditemukan di baris pertama Excel.")
    for nama in ("Status", "Waktu Kirim"):
        if nama.lower() not in header:
            col = ws.max_column + 1
            ws.cell(row=1, column=col, value=nama)
            header[nama.lower()] = col
    return header


def simpan(wb, path=None) -> bool:
    try:
        p = get_data_path(path)
        wb.save(p)
        return True
    except PermissionError:
        return False


# ---------------- Baca (dipakai dashboard & sender) ----------------

_cache = {"mtime": None, "rows": [], "error": None}
_api_cache = {"fetched_at": 0.0, "rows": [], "error": None}


def hapus_cache_api():
    """Bersihkan cache API agar pembacaan berikutnya langsung fetch ulang."""
    _api_cache["fetched_at"] = 0.0


def _baca_dari_api(force_refresh: bool = False):
    now = time.monotonic()
    if (
        not force_refresh
        and _api_cache["fetched_at"] > 0
        and (now - _api_cache["fetched_at"]) < config.API_CACHE_DETIK
    ):
        return _api_cache["rows"], _api_cache["error"]

    try:
        items = api_client.list_ssb()
        rows = [api_client.ke_internal(item) for item in items if isinstance(item, dict)]
        _api_cache.update(fetched_at=now, rows=rows, error=None)
    except api_client.ApiError as e:
        _api_cache.update(fetched_at=now, error=str(e))
    except Exception as e:
        _api_cache.update(fetched_at=now, error=f"Gagal mengambil data dari API: {e}")
    return _api_cache["rows"], _api_cache["error"]


def baca_penerima(path=None, source=None, force_refresh: bool = False):
    """Kembalikan (rows, error). Mendukung sumber API, .json, dan .xlsx."""
    src = (source or config.DATA_SOURCE or "json").strip().lower()
    if path is None and src == "api":
        return _baca_dari_api(force_refresh=force_refresh)

    p = get_data_path(path)
    try:
        mtime = os.path.getmtime(p)
    except OSError as e:
        _cache["error"] = f"File data tidak ditemukan: {e}"
        return _cache["rows"], _cache["error"]

    if mtime == _cache["mtime"]:
        return _cache["rows"], _cache["error"]

    # 1. Format JSON
    if p.suffix.lower() == ".json":
        try:
            with open(p, "r", encoding="utf-8") as f:
                raw = json.load(f)
            rows = []
            if isinstance(raw, list):
                for r in raw:
                    if isinstance(r, dict):
                        low = {str(k).lower().strip(): v for k, v in r.items() if k}
                        email = str(low.get("email") or "").strip()
                        nama = str(low.get("nama") or low.get("name") or "").strip()
                        if not email and not nama:
                            continue
                        nama_ssb = str(low.get("nama_ssb") or low.get("nama ssb") or low.get("ssb") or "").strip()
                        wa = str(low.get("wa") or low.get("no_wa") or low.get("no wa") or low.get("whatsapp") or low.get("telepon") or low.get("hp") or "").strip()
                        kota = str(low.get("kota") or low.get("city") or "").strip()
                        provinsi = str(low.get("provinsi") or low.get("province") or "").strip()
                        sumber = str(low.get("sumber") or low.get("source") or "").strip()
                        status = str(low.get("status") or "").strip()
                        waktu = str(low.get("waktu") or low.get("waktu kirim") or "").strip()
                        rows.append({
                            "nama": nama,
                            "email": email,
                            "wa": wa,
                            "nama_ssb": nama_ssb,
                            "kota": kota,
                            "provinsi": provinsi,
                            "sumber": sumber,
                            "status": status,
                            "waktu": waktu
                        })
            _cache.update(mtime=mtime, rows=rows, error=None)
        except Exception as e:
            _cache["error"] = f"Gagal membaca file JSON: {e}"
        return _cache["rows"], _cache["error"]

    # 2. Format Excel (.xlsx)
    wb = None
    try:
        if not load_workbook:
            raise ImportError("openpyxl belum terinstal.")
        wb = load_workbook(p, read_only=True, data_only=True)
        ws = wb[config.SHEET_NAME] if config.SHEET_NAME else wb.active
        it = ws.iter_rows(values_only=True)
        header = [str(v).strip().lower() if v is not None else "" for v in next(it, [])]
        idx = {h: i for i, h in enumerate(header) if h}

        def ambil(row, key):
            i = idx.get(key)
            return row[i] if i is not None and i < len(row) else None

        rows = []
        for r in it:
            email = str(ambil(r, "email") or "").strip()
            nama = str(ambil(r, "nama") or "").strip()
            if not email and not nama:
                continue
            nama_ssb = str(ambil(r, "nama ssb") or ambil(r, "nama_ssb") or ambil(r, "ssb") or "").strip()
            wa = str(ambil(r, "wa") or ambil(r, "no wa") or ambil(r, "no. wa") or ambil(r, "no. whatsapp") or ambil(r, "whatsapp") or ambil(r, "telepon") or ambil(r, "hp") or "").strip()
            kota = str(ambil(r, "kota") or "").strip()
            provinsi = str(ambil(r, "provinsi") or "").strip()
            sumber = str(ambil(r, "sumber") or "").strip()
            waktu = ambil(r, "waktu kirim")
            if isinstance(waktu, datetime):
                waktu = waktu.strftime("%Y-%m-%d %H:%M:%S")
            rows.append({
                "nama": nama,
                "email": email,
                "wa": wa,
                "nama_ssb": nama_ssb,
                "kota": kota,
                "provinsi": provinsi,
                "sumber": sumber,
                "status": str(ambil(r, "status") or "").strip(),
                "waktu": str(waktu or "")
            })
        _cache.update(mtime=mtime, rows=rows, error=None)
    except Exception as e:
        _cache["error"] = f"Gagal membaca file Excel: {e}"
    finally:
        if wb is not None:
            wb.close()
    return _cache["rows"], _cache["error"]


def kategori(status: str) -> str:
    s = (status or "").strip().upper()
    if s in (TERKIRIM, "CONTACTED"):
        return "terkirim"
    if s.startswith("GAGAL") or s == "FAIL":
        return "gagal"
    if s == "PENDING":
        return "pending"
    if s == DUPLIKAT:
        return "duplikat"
    if s == SIMULASI:
        return "simulasi"
    if s in ("UNSUBSCRIBE", "BERHENTI"):
        return "berhenti"
    return "belum"


def terkirim_per_tanggal(rows) -> Counter:
    """Jumlah email terkirim per tanggal ('YYYY-MM-DD'), dari status & waktu kirim saat ini."""
    return Counter(
        str(r["waktu"])[:10] for r in rows
        if kategori(r["status"]) == "terkirim" and r.get("waktu")
    )


def ringkasan(rows, source=None) -> dict:
    c = dict(total=0, terkirim=0, gagal=0, pending=0, duplikat=0, simulasi=0, berhenti=0, belum=0,
             antrean=0, hari_ini=0, invalid=0)
    src = (source or config.DATA_SOURCE or "json").strip().lower()
    api_queue_statuses = {
        s.strip().lower() for s in (config.API_FILTER_STATUS or "new").split(",") if s.strip()
    }
    today = date.today().isoformat()
    for r in rows:
        c["total"] += 1
        k = kategori(r["status"])
        c[k] += 1
        if "@" not in r["email"]:
            c["invalid"] += 1
        elif src == "api":
            if str(r.get("status") or "").strip().lower() in api_queue_statuses:
                c["antrean"] += 1
        elif k in ("belum", "gagal", "simulasi"):
            c["antrean"] += 1
        if k == "terkirim" and str(r.get("waktu") or "").startswith(today):
            c["hari_ini"] += 1
    return c
