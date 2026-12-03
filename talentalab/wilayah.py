"""Daftar resmi provinsi dan kabupaten/kota, serta pembakuan tulisan pengguna.

Nama baku: "Jawa Barat", "DKI Jakarta"; daerah "Kota Bandung", "Kabupaten Bandung".
Datanya di wilayah.json (sumber tercatat di dalamnya).
"""

import json
import re
from functools import lru_cache
from pathlib import Path

FILE = Path(__file__).resolve().parent / "wilayah.json"

_SINGKATAN_PROVINSI = {
    "jabar": "Jawa Barat",
    "jateng": "Jawa Tengah",
    "jatim": "Jawa Timur",
    "diy": "DI Yogyakarta",
    "yogyakarta": "DI Yogyakarta",
    "daerahistimewayogyakarta": "DI Yogyakarta",
    "dki": "DKI Jakarta",
    "jakarta": "DKI Jakarta",
    "daerahkhususibukotajakarta": "DKI Jakarta",
    "daerahkhususjakarta": "DKI Jakarta",
    "bangkabelitung": "Kepulauan Bangka Belitung",
    "kepri": "Kepulauan Riau",
}
_AWALAN_RE = re.compile(r"^(kabupaten|kab|kota)\b\.?\s*", re.IGNORECASE)
_ADM_RE = re.compile(r"^(administrasi\b|adm\b\.?)\s*", re.IGNORECASE)


@lru_cache(maxsize=1)
def daftar() -> dict[str, list[str]]:
    """{provinsi: [kabupaten/kota, ...]}."""
    return json.loads(FILE.read_text(encoding="utf-8"))["provinsi"]


def _kunci(teks: str) -> str:
    """Pembanding yang mengabaikan huruf besar-kecil, spasi, titik, dan tanda hubung."""
    return re.sub(r"[\s.\-]+", "", str(teks or "")).casefold()


def pisah_awalan(teks: str) -> tuple[str, str]:
    """('Kota' | 'Kabupaten' | '', nama tanpa awalan)."""
    s = " ".join(str(teks or "").split())
    m = _AWALAN_RE.match(s)
    # "Kotabaru" bukan awalan: setelah "kota" wajib ada spasi
    if not m or (m[1].lower() == "kota" and not s[4:5].isspace()):
        return "", s
    jenis = "Kota" if m[1].lower() == "kota" else "Kabupaten"
    return jenis, _ADM_RE.sub("", s[m.end():])


def cari_provinsi(teks: str) -> str:
    k = _kunci(teks)
    if not k:
        raise ValueError("Pilih provinsi.")
    if k.startswith("provinsi"):
        k = k[len("provinsi"):]
    for nama in daftar():
        if _kunci(nama) == k:
            return nama
    if k in _SINGKATAN_PROVINSI:
        return _SINGKATAN_PROVINSI[k]
    raise ValueError(f"Provinsi '{str(teks).strip()}' tidak dikenal.")


def cari_daerah(teks: str, provinsi: str) -> str:
    """Nama baku kabupaten/kota di `provinsi` (sudah baku). ValueError jika tidak pasti."""
    pilihan = daftar()[provinsi]
    if not _kunci(teks):
        raise ValueError("Pilih kota/kabupaten.")
    jenis, sisa = pisah_awalan(teks)
    if jenis:
        for nama in pilihan:
            if _kunci(nama) == _kunci(f"{jenis} {sisa}"):
                return nama

    # Tanpa awalan, atau awalan itu sebenarnya bagian nama (mis. "Kota Waringin Barat")
    utuh = _kunci(teks)
    cocok = [n for n in pilihan if _kunci(pisah_awalan(n)[1]) == utuh]
    if len(cocok) == 1:
        return cocok[0]
    tulisan = str(teks).strip()
    if cocok:
        raise ValueError(f"'{tulisan}' ada dua di {provinsi}: tulis {' atau '.join(cocok)}.")
    mirip = [n for n in pilihan if _kunci(pisah_awalan(n)[1]) == _kunci(sisa)]
    saran = f" Maksud Anda {' atau '.join(mirip)}?" if mirip else ""
    raise ValueError(f"Kota/Kab '{tulisan}' tidak ada di provinsi {provinsi}.{saran}")


def normalisasi(provinsi: str, kota: str) -> tuple[str, str]:
    p = cari_provinsi(provinsi)
    return p, cari_daerah(kota, p)
