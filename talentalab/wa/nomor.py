"""Normalisasi nomor WhatsApp Indonesia ke format internasional tanpa '+' (62812...)."""

import re


def normalisasi(nomor: str) -> str | None:
    """'0812-3456-7890' / '+62 812...' / '812...' -> '628123456789'. Tidak valid -> None."""
    s = re.sub(r"[\s\-\.\(\)]", "", str(nomor or ""))
    if s.startswith("+"):
        s = s[1:]
    if not s.isdigit():
        return None
    if s.startswith("0"):
        s = "62" + s[1:]
    elif s.startswith("8"):
        s = "62" + s
    if not s.startswith("628") or not 10 <= len(s) <= 15:
        return None
    return s


def ke_jid(nomor: str) -> str:
    return f"{nomor}@s.whatsapp.net"


def tampil(nomor: str) -> str:
    """'628123456789' -> '+62 812-3456-789' (hanya untuk tampilan)."""
    if not nomor:
        return ""
    lokal = nomor[2:]
    bagian = [lokal[:3], lokal[3:7], lokal[7:]]
    return "+62 " + "-".join(b for b in bagian if b)
