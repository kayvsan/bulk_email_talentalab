"""Gateway simulasi: meniru alur tautkan perangkat tanpa koneksi WhatsApp sungguhan."""

import hashlib
import secrets
import time

from .gateway import GatewayError

DETIK_PINDAI = 6  # QR "dipindai" otomatis setelah sekian detik


class MockGateway:
    nama = "Simulasi"
    nyata = False

    def __init__(self, jam=time.monotonic):
        self._jam = jam
        self._terhubung = False
        self._qr = None
        self._qr_sejak = 0.0

    def _maju(self):
        if self._qr and self._jam() - self._qr_sejak >= DETIK_PINDAI:
            self._qr = None
            self._terhubung = True

    def status(self) -> dict:
        self._maju()
        return {
            "terhubung": self._terhubung,
            "menunggu_qr": self._qr is not None,
            "nomor": "6280000000000" if self._terhubung else None,
            "nama": "Perangkat Simulasi" if self._terhubung else None,
        }

    def qr(self) -> str | None:
        self._maju()
        return self._qr

    def hubungkan(self):
        if self._terhubung:
            return
        self._qr = "MOCK-" + secrets.token_hex(12)
        self._qr_sejak = self._jam()

    def putuskan(self):
        self._terhubung = False
        self._qr = None

    def kirim_teks(self, jid: str, teks: str) -> str:
        raise GatewayError("Gateway simulasi tidak mengirim pesan sungguhan.")

    def kirim_media(self, jid: str, path: str, caption: str, jenis: str) -> str:
        raise GatewayError("Gateway simulasi tidak mengirim pesan sungguhan.")


def qr_svg(data: str, ukuran: int = 25) -> str:
    """SVG pola QR dekoratif (tidak bisa dipindai) dari string data."""
    bits = "".join(f"{b:08b}" for b in hashlib.sha256(data.encode()).digest() * 3)
    sel = []

    def finder(x0, y0):
        for y in range(7):
            for x in range(7):
                tepi = x in (0, 6) or y in (0, 6)
                inti = 2 <= x <= 4 and 2 <= y <= 4
                if tepi or inti:
                    sel.append((x0 + x, y0 + y))

    for x0, y0 in ((0, 0), (ukuran - 7, 0), (0, ukuran - 7)):
        finder(x0, y0)
    i = 0
    for y in range(ukuran):
        for x in range(ukuran):
            if (x < 8 and y < 8) or (x >= ukuran - 8 and y < 8) or (x < 8 and y >= ukuran - 8):
                continue
            if bits[i % len(bits)] == "1":
                sel.append((x, y))
            i += 1
    rects = "".join(f'<rect x="{x}" y="{y}" width="1" height="1"/>' for x, y in sel)
    return (f'<svg class="wa-qr-svg" viewBox="-2 -2 {ukuran + 4} {ukuran + 4}" shape-rendering="crispEdges" '
            f'role="img" aria-label="Kode QR simulasi"><rect x="-2" y="-2" width="{ukuran + 4}" '
            f'height="{ukuran + 4}" fill="#fff"/><g fill="#0A0D0B">{rects}</g></svg>')
