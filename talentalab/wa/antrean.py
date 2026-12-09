"""Susun antrean blast WA dari data penerima yang sama dengan email."""

from .. import excel
from . import nomor as nomor_wa
from . import status_wa


def filter_target(rows: list[dict], provinsi: str = "", kota: str = "", sumber: str = "") -> list[dict]:
    for key, nilai in (("provinsi", provinsi), ("kota", kota), ("sumber", sumber)):
        nilai = (nilai or "").strip().lower()
        if nilai:
            rows = [r for r in rows if (r.get(key) or "").strip().lower() == nilai]
    return rows


def susun(rows: list[dict], riwayat: dict | None = None, **filt) -> dict:
    """Bagi penerima menjadi antrean (nomor valid, belum terkirim), tidak_valid, dan sudah.

    Nomor dobel hanya dikirim sekali. Baris hasil berisi salinan row + 'nomor' + 'riwayat'.
    """
    riwayat = status_wa.muat() if riwayat is None else riwayat
    antrean, tidak_valid, sudah = [], [], []
    dilihat = set()
    target = filter_target(rows, **filt)
    for r in target:
        n = nomor_wa.normalisasi(r.get("wa", ""))
        row = {**r, "nomor": n or "", "riwayat": riwayat.get(n) if n else None}
        if not n:
            tidak_valid.append(row)
            continue
        if n in dilihat:
            continue
        dilihat.add(n)
        if row["riwayat"]:
            sudah.append(row)
            if row["riwayat"].get("status") in ("terkirim", "simulasi"):
                continue  # yang gagal masuk antrean lagi
        antrean.append(row)
    sudah.sort(key=lambda r: r["riwayat"].get("waktu", ""), reverse=True)
    return {"antrean": antrean, "tidak_valid": tidak_valid, "sudah": sudah, "total": len(target)}


def dari_sumber(**filt) -> tuple[dict, str | None]:
    rows, error = excel.baca_penerima()
    return susun(rows, **filt), error
