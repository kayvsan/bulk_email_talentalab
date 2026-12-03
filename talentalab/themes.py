"""Palet warna email. Semua tema wajib punya kunci yang sama.

Dark dan Light tetap. Custom dihitung dari empat warna pilihan pengguna (WARNA_CUSTOM).

`kartu` berisi pasangan (latar, garis) yang dipakai bergilir oleh kartu fitur yang tidak disorot.
"""

import re

TEMA_DEFAULT = "dark"

# Warna yang bisa diatur pada tema Custom, beserta nilai awalnya
LABEL_WARNA = {"latar": "Latar", "teks": "Teks", "aksen": "Aksen (tombol & sorotan)", "kartu": "Kartu"}
WARNA_CUSTOM = {"latar": "#FFF8EC", "teks": "#2B1B5E", "aksen": "#C2185B", "kartu": "#FFE89A"}
_HEX_RE = re.compile(r"#[0-9A-F]{6}")

TEMA: dict[str, dict] = {
    "dark": {
        "label": "Dark",
        "color_scheme": "dark",
        "latar": "#0A0D0B",
        "teks": "#FFFFFF",
        "isi": "#C3CBC5",
        "redup": "#7C857E",
        "garis": "#252B26",
        "badge_latar": "#141A0F",
        "badge_garis": "#3A4A1A",
        "badge_teks": "#E4F7B0",
        "aksen": "#C8FF2E",
        "aksen_latar": "#C8FF2E",
        "di_aksen": "#0A0D0B",
        "di_aksen_isi": "#1F2A0A",
        "kartu": [("#141815", "#252B26")],
        "kartu_teks": "#FFFFFF",
        "kartu_isi": "#C3CBC5",
        "kartu_label": "#C8FF2E",
        "tombol2_latar": "#151916",
        "tombol2_teks": "#FFFFFF",
        "tombol2_garis": "#2A302B",
    },
    "light": {
        "label": "Light",
        "color_scheme": "light",
        "latar": "#FFFFFF",
        "teks": "#0A0D0B",
        "isi": "#3F4742",
        "redup": "#5F6861",
        "garis": "#DDE2DC",
        "badge_latar": "#F2FAD9",
        "badge_garis": "#C9DD8A",
        "badge_teks": "#2F4200",
        # Lime tidak terbaca di putih, jadi teks aksen memakai hijau tua
        "aksen": "#4D6B00",
        "aksen_latar": "#C8FF2E",
        "di_aksen": "#0A0D0B",
        "di_aksen_isi": "#1F2A0A",
        "kartu": [("#F5F7F4", "#DDE2DC")],
        "kartu_teks": "#0A0D0B",
        "kartu_isi": "#3F4742",
        "kartu_label": "#4D6B00",
        "tombol2_latar": "#FFFFFF",
        "tombol2_teks": "#0A0D0B",
        "tombol2_garis": "#BFC6BE",
    },
}


def rapikan_warna(warna) -> dict[str, str]:
    """Empat warna custom dalam bentuk #RRGGBB. Yang kosong atau tidak valid memakai nilai awal.

    Hanya hex yang lolos, karena nilainya disisipkan ke atribut HTML email.
    """
    warna = warna if isinstance(warna, dict) else {}
    hasil = {}
    for kunci, awal in WARNA_CUSTOM.items():
        nilai = str(warna.get(kunci) or "").strip().upper()
        hasil[kunci] = nilai if _HEX_RE.fullmatch(nilai) else awal
    return hasil


def _campur(a: str, b: str, porsi_a: float) -> str:
    return "#" + "".join(
        f"{round(int(a[i:i + 2], 16) * porsi_a + int(b[i:i + 2], 16) * (1 - porsi_a)):02X}"
        for i in (1, 3, 5)
    )


def _terang(warna: str) -> float:
    """Luminans relatif (rumus kontras WCAG)."""
    def kanal(i):
        c = int(warna[i:i + 2], 16) / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * kanal(1) + 0.7152 * kanal(3) + 0.0722 * kanal(5)


def kontras(a: str, b: str) -> float:
    tinggi, rendah = sorted((_terang(a), _terang(b)), reverse=True)
    return (tinggi + 0.05) / (rendah + 0.05)


def _hitam_atau_putih(latar: str) -> str:
    return max(("#000000", "#FFFFFF"), key=lambda w: kontras(w, latar))


def _terbaca(warna: str, latar: str, minimal: float = 3.0) -> str:
    """`warna` apa adanya kalau cukup kontras di atas `latar`, selain itu hitam/putih."""
    return warna if kontras(warna, latar) >= minimal else _hitam_atau_putih(latar)


def palet_custom(warna=None) -> dict:
    w = rapikan_warna(warna)
    latar, teks, aksen, kartu = w["latar"], w["teks"], w["aksen"], w["kartu"]
    # Warna pilihan dipakai utuh; hanya teks di atas kartu/aksen yang disesuaikan agar terbaca
    kartu_teks = _terbaca(teks, kartu)
    badge_latar = _campur(aksen, latar, 0.14)
    return {
        "label": "Custom",
        "color_scheme": "light" if _hitam_atau_putih(latar) == "#000000" else "dark",
        "latar": latar,
        "teks": teks,
        "isi": _campur(teks, latar, 0.85),
        "redup": _campur(teks, latar, 0.70),
        "garis": _campur(teks, latar, 0.14),
        "badge_latar": badge_latar,
        "badge_garis": _campur(aksen, latar, 0.40),
        "badge_teks": _terbaca(teks, badge_latar),
        "aksen": _terbaca(aksen, latar),
        "aksen_latar": aksen,
        "di_aksen": _hitam_atau_putih(aksen),
        "di_aksen_isi": _hitam_atau_putih(aksen),
        "kartu": [(kartu, _campur(kartu_teks, kartu, 0.14))],
        "kartu_teks": kartu_teks,
        "kartu_isi": _campur(kartu_teks, kartu, 0.85),
        "kartu_label": _terbaca(aksen, kartu),
        "tombol2_latar": latar,
        "tombol2_teks": teks,
        "tombol2_garis": _campur(teks, latar, 0.30),
    }


TEMA["custom"] = palet_custom()


def palet(tema: str, warna=None) -> dict:
    return palet_custom(warna) if tema == "custom" else TEMA[tema]
