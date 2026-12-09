"""Kontrak gateway WhatsApp.

Halaman /wa dan RunnerWA hanya bicara lewat kontrak ini. WA_GATEWAY=mock memakai
MockGateway (simulasi); WA_GATEWAY=neonize memakai NeonizeGateway (kirim sungguhan).
"""

import threading
from typing import Protocol

from .. import config
from ..config import ConfigError


class GatewayError(Exception):
    """Gagal berkomunikasi dengan WhatsApp (koneksi putus, nomor tidak terdaftar, dll)."""


class WAGateway(Protocol):
    nama: str
    nyata: bool  # False = simulasi; mode kirim sungguhan ditolak

    def status(self) -> dict:
        """{"terhubung": bool, "menunggu_qr": bool, "nomor": str|None, "nama": str|None}"""

    def qr(self) -> str | None:
        """String QR untuk ditautkan, atau None jika tidak sedang menunggu pindai."""

    def hubungkan(self) -> None: ...

    def putuskan(self) -> None: ...

    def kirim_teks(self, jid: str, teks: str) -> str:
        """Kirim teks, kembalikan ID pesan. Gagal -> GatewayError."""

    def kirim_media(self, jid: str, path: str, caption: str, jenis: str) -> str:
        """Kirim gambar/dokumen dengan caption, kembalikan ID pesan. Gagal -> GatewayError."""


_gateway = None
_lock = threading.Lock()


def get_gateway() -> WAGateway:
    """Gateway tunggal per proses dashboard (koneksi WA harus tetap hidup)."""
    global _gateway
    with _lock:
        if _gateway is None:
            if config.WA_GATEWAY == "mock":
                from .mock import MockGateway
                _gateway = MockGateway()
            elif config.WA_GATEWAY == "neonize":
                try:
                    from .neonize_gw import NeonizeGateway
                    import neonize  # noqa: F401  (cek library terpasang)
                except ImportError as e:
                    raise ConfigError(f"neonize belum terpasang ({e}). Jalankan: pip install -r requirements.txt") from e
                _gateway = NeonizeGateway()
            else:
                raise ConfigError(f"WA_GATEWAY tidak dikenal: {config.WA_GATEWAY!r}.")
        return _gateway


def set_gateway(gw):
    """Untuk tes: suntikkan gateway palsu (None = reset)."""
    global _gateway
    with _lock:
        _gateway = gw
