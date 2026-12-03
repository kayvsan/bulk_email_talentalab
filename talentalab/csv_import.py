"""Import daftar penerima SSB dari file CSV & pembuatan template format_penerima.csv."""

import csv
import io
import re
from typing import Any

from . import wilayah

KOLOM = (
    "nama_ssb",
    "kota_kab",
    "provinsi",
    "email",
    "nama_pemilik",
    "nama_pelatih",
    "wa",
    "sumber_data",
)
KOLOM_WAJIB = ("nama_ssb", "kota_kab", "provinsi")

MAX_BYTES = 1_048_576  # 1 MB
MAX_ROWS = 500

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def buat_format() -> bytes:
    """Hasilkan file format_penerima.csv (UTF-8 BOM, pemisah ';', + 1 baris contoh @example.com)."""
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    writer.writerow(KOLOM)
    writer.writerow([
        "SSB Contoh Garuda",
        "Kota Bandung",
        "Jawa Barat",
        "contoh@example.com",
        "Budi Santoso",
        "Andi Permana",
        "081234567890",
        "instagram",
    ])
    return buf.getvalue().encode("utf-8-sig")


def _deteksi_pemisah(text: str) -> str:
    """Deteksi pemisah ';' atau ',' dari baris header pertama yang tidak kosong."""
    for line in text.splitlines():
        s = line.strip()
        if s:
            if ";" in s and s.count(";") >= s.count(","):
                return ";"
            return ","
    return ";"


def _normalisasi_wa(wa: str) -> str:
    """Perbaiki nomor WA yang kehilangan angka 0 di depan karena Excel (8... -> 08...)."""
    s = str(wa or "").strip()
    if not s:
        return ""
    compact = re.sub(r"[\s\-\.]", "", s)
    if compact.isdigit() and compact.startswith("8") and 9 <= len(compact) <= 14:
        return "0" + compact
    return s


def baca_csv(raw_bytes: bytes) -> list[tuple[int, dict[str, str]]]:
    """Baca bytes file CSV menjadi list (nomor_baris, dict_kolom).

    Mendukung encoding UTF-8 (dengan/tanpa BOM) dengan cadangan cp1252,
    pemisah ';' maupun ',', batas 1 MB dan 500 baris data.
    """
    if not raw_bytes:
        raise ValueError("File CSV kosong.")
    if len(raw_bytes) > MAX_BYTES:
        raise ValueError("Ukuran file melebihi batas maksimal 1 MB.")

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw_bytes.decode("cp1252")

    delimiter = _deteksi_pemisah(text)
    try:
        # Ukuran file sudah dibatasi, jadi aman dibaca sekaligus
        semua = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    except csv.Error as e:
        raise ValueError(
            "File CSV rusak atau tidak bisa dibaca. Periksa tanda kutip, lalu simpan ulang sebagai CSV."
        ) from e

    header_raw = semua[0] if semua else None
    if not header_raw:
        raise ValueError("File CSV tidak memiliki baris header.")

    header = [str(h or "").strip().lower().lstrip("\ufeff") for h in header_raw]
    idx_map = {h: i for i, h in enumerate(header) if h in KOLOM}

    hilang = [k for k in KOLOM_WAJIB if k not in idx_map]
    if hilang:
        raise ValueError(
            f"Kolom wajib tidak ditemukan di header CSV: {', '.join(hilang)}. "
            "Gunakan file dari tombol Download Format."
        )

    rows: list[tuple[int, dict[str, str]]] = []
    for line_no, raw_row in enumerate(semua[1:], start=2):
        row_dict: dict[str, str] = {}
        for k in KOLOM:
            i = idx_map.get(k)
            val = raw_row[i] if i is not None and i < len(raw_row) else ""
            row_dict[k] = str(val or "").strip()
        if all(not v for v in row_dict.values()):
            continue
        rows.append((line_no, row_dict))
        if len(rows) > MAX_ROWS:
            raise ValueError(f"Jumlah baris data melebihi batas maksimal {MAX_ROWS} baris.")

    if not rows:
        raise ValueError("File CSV tidak berisi baris data.")
    return rows


def periksa(rows: list[tuple[int, dict[str, str]]], existing: list[dict[str, Any]]) -> dict[str, Any]:
    """Validasi & cek duplikat baris CSV terhadap data API yang ada dan antar-baris di file."""
    existing_emails = {
        str(r.get("email") or "").strip().lower()
        for r in existing
        if str(r.get("email") or "").strip()
    }
    # Data lama bisa ditulis tidak baku ("Bandung"), jadi dibakukan dulu untuk pembanding
    existing_ssb_kota: set[tuple[str, str]] = set()
    existing_tanpa_awalan: set[tuple[str, str]] = set()
    for r in existing:
        nama = str(r.get("nama_ssb") or "").strip().lower()
        if not nama:
            continue
        kota = str(r.get("kota") or r.get("kota_kab") or "").strip()
        try:
            kota = wilayah.normalisasi(r.get("provinsi") or "", kota)[1]
        except ValueError:
            if not wilayah.pisah_awalan(kota)[0]:
                existing_tanpa_awalan.add((nama, kota.lower()))
        existing_ssb_kota.add((nama, kota.lower()))

    seen_emails: set[str] = set()
    seen_ssb_kota: set[tuple[str, str]] = set()

    siap: list[dict[str, str]] = []
    dilewati: list[dict[str, Any]] = []
    bermasalah: list[dict[str, Any]] = []

    for line_no, raw in rows:
        nama_ssb = str(raw.get("nama_ssb") or "").strip()
        kota_kab = str(raw.get("kota_kab") or "").strip()
        provinsi = str(raw.get("provinsi") or "").strip()
        email = str(raw.get("email") or "").strip()
        nama_pemilik = str(raw.get("nama_pemilik") or "").strip()
        nama_pelatih = str(raw.get("nama_pelatih") or "").strip()
        wa = _normalisasi_wa(raw.get("wa") or "")
        sumber_data = str(raw.get("sumber_data") or "").strip()

        # Baris contoh (@example.com) selalu dilewati
        if email and email.lower().endswith("@example.com"):
            dilewati.append({
                "baris": line_no,
                "nama_ssb": nama_ssb or "—",
                "email": email,
                "alasan": "Baris contoh (@example.com)",
            })
            continue

        # Validasi kolom wajib
        kosong = [k for k, v in (("nama_ssb", nama_ssb), ("kota_kab", kota_kab), ("provinsi", provinsi)) if not v]
        if kosong:
            bermasalah.append({
                "baris": line_no,
                "nama_ssb": nama_ssb or "—",
                "alasan": f"Kolom wajib kosong: {', '.join(kosong)}",
            })
            continue

        # Validasi format email jika diisi
        if email and not _EMAIL_RE.match(email):
            bermasalah.append({
                "baris": line_no,
                "nama_ssb": nama_ssb,
                "alasan": f"Format email tidak valid: {email}",
            })
            continue

        try:
            provinsi, kota_kab = wilayah.normalisasi(provinsi, kota_kab)
        except ValueError as e:
            bermasalah.append({"baris": line_no, "nama_ssb": nama_ssb, "alasan": str(e)})
            continue

        # Cek duplikat: berdasarkan email; jika email kosong, nama_ssb + kota_kab
        if email:
            ek = email.lower()
            if ek in existing_emails:
                dilewati.append({
                    "baris": line_no,
                    "nama_ssb": nama_ssb,
                    "email": email,
                    "alasan": "Email sudah terdaftar di API",
                })
                continue
            if ek in seen_emails:
                dilewati.append({
                    "baris": line_no,
                    "nama_ssb": nama_ssb,
                    "email": email,
                    "alasan": "Email duplikat di dalam file CSV",
                })
                continue
            seen_emails.add(ek)
        else:
            sk = (nama_ssb.lower(), kota_kab.lower())
            if sk in existing_ssb_kota or (sk[0], wilayah.pisah_awalan(kota_kab)[1].lower()) in existing_tanpa_awalan:
                dilewati.append({
                    "baris": line_no,
                    "nama_ssb": nama_ssb,
                    "email": "—",
                    "alasan": "Nama SSB & kota sudah terdaftar di API",
                })
                continue
            if sk in seen_ssb_kota:
                dilewati.append({
                    "baris": line_no,
                    "nama_ssb": nama_ssb,
                    "email": "—",
                    "alasan": "Nama SSB & kota duplikat di dalam file CSV",
                })
                continue
            seen_ssb_kota.add(sk)

        siap.append({
            "nama_ssb": nama_ssb,
            "kota_kab": kota_kab,
            "provinsi": provinsi,
            "email": email,
            "nama_pemilik": nama_pemilik,
            "nama_pelatih": nama_pelatih,
            "wa": wa,
            "sumber_data": sumber_data,
        })

    return {
        "siap": siap,
        "dilewati": dilewati,
        "bermasalah": bermasalah,
        "total": len(rows),
    }
