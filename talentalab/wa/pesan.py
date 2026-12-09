"""Render isi pesan WA: token variabel dan format teks WhatsApp untuk preview."""

import re
from html import escape

from markupsafe import Markup

from .. import config

TOKEN = (
    ("nama", "Nama"),
    ("nama_ssb", "Nama SSB"),
    ("kota", "Kota"),
    ("provinsi", "Provinsi"),
    ("sumber", "Sumber"),
    ("website", "Website"),
)
MAKS_KARAKTER = 4096


def nilai_token(row: dict) -> dict[str, str]:
    return {
        "nama": (row.get("nama") or "").strip() or "Bapak/Ibu",
        "nama_ssb": (row.get("nama_ssb") or "").strip() or "SSB Anda",
        "kota": (row.get("kota") or "").strip(),
        "provinsi": (row.get("provinsi") or "").strip(),
        "sumber": (row.get("sumber") or "").strip(),
        "website": config.WEBSITE_URL,
    }


def render(teks: str, row: dict) -> str:
    """Ganti {token} yang dikenal; kurung kurawal lain dibiarkan apa adanya."""
    nilai = nilai_token(row)
    return re.sub(r"\{(\w+)\}", lambda m: nilai.get(m[1], m[0]), teks or "")


def token_tak_dikenal(teks: str) -> list[str]:
    dikenal = {k for k, _ in TOKEN}
    return sorted({m for m in re.findall(r"\{(\w+)\}", teks or "") if m not in dikenal})


_FORMAT = (
    (re.compile(r"```(.+?)```", re.S), r"<code>\1</code>"),
    (re.compile(r"(?<![\w*])\*(\S(?:[^*\n]*?\S)?)\*(?![\w*])"), r"<b>\1</b>"),
    (re.compile(r"(?<![\w_])_(\S(?:[^_\n]*?\S)?)_(?![\w_])"), r"<i>\1</i>"),
    (re.compile(r"(?<![\w~])~(\S(?:[^~\n]*?\S)?)~(?![\w~])"), r"<s>\1</s>"),
)
_URL = re.compile(r"(https?://[^\s<]+)")


def format_html(teks: str) -> Markup:
    """Teks WA -> HTML aman untuk bubble preview (*tebal*, _miring_, ~coret~, ```mono```)."""
    h = escape(teks or "")
    for pola, ganti in _FORMAT:
        h = pola.sub(ganti, h)
    h = _URL.sub(r'<a href="\1" target="_blank" rel="noopener">\1</a>', h)
    return Markup(h.replace("\n", "<br>"))
