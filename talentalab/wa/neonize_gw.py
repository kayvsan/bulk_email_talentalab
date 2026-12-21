"""Gateway WhatsApp sungguhan lewat neonize (WhatsApp multi-device / whatsmeow).

Login tersimpan di config.WA_SESI_FILE (SQLite). Siapa pun yang memegang file ini bisa
mengirim pesan atas nama nomor tertaut: jangan dibagikan atau di-commit.

`neonize` hanya di-import saat client dibuat, supaya mode mock dan tes tetap jalan
tanpa library native-nya.
"""

import logging
import mimetypes
import threading
from datetime import datetime
from pathlib import Path

from .. import config
from . import chat_wa
from .gateway import GatewayError
from .nomor import normalisasi

log = logging.getLogger(__name__)

TIDAK_DIDUKUNG = "[pesan tidak didukung — buka di HP]"
# Pembungkus yang isinya pesan biasa di field .message
_PEMBUNGKUS = ("ephemeralMessage", "viewOnceMessage", "viewOnceMessageV2", "documentWithCaptionMessage")
# Bukan pesan percakapan: tanda baca, reaksi, edit/hapus, distribusi kunci
_ABAIKAN = ("protocolMessage", "reactionMessage", "senderKeyDistributionMessage", "pollUpdateMessage")


class NeonizeGateway:
    nama = "WhatsApp"
    nyata = True

    def __init__(self, sesi: Path | str | None = None, buat_client=None):
        self._sesi = Path(sesi or config.WA_SESI_FILE)
        self._buat_client = buat_client or self._client_neonize
        self._lock = threading.RLock()
        self._client = None
        self._thread = None
        self._reset()

    def _reset(self):
        self._terhubung = False
        self._qr = None
        self._nomor = None
        self._nama_akun = None

    # ---------- client & event ----------

    def _client_neonize(self):
        from neonize.client import NewClient
        from neonize.events import ConnectedEv, DisconnectedEv, LoggedOutEv, MessageEv, PairStatusEv

        self._sesi.parent.mkdir(parents=True, exist_ok=True)
        client = NewClient(str(self._sesi))  # nama = path database sesi
        client.qr(self._on_qr)
        client.event(ConnectedEv)(self._on_connected)
        client.event(PairStatusEv)(self._on_pair)
        client.event(LoggedOutEv)(self._on_logged_out)
        client.event(DisconnectedEv)(self._on_disconnected)
        client.event(MessageEv)(self._on_message)
        return client

    def _on_message(self, _client, ev):
        """Simpan chat pribadi dengan penerima blast ke kotak masuk; selainnya diabaikan."""
        try:
            hasil = uraikan_pesan(ev)
            if hasil and chat_wa.penerima_blast(hasil["nomor"]):
                chat_wa.simpan(**hasil)
        except Exception:  # error di callback tidak boleh memutus koneksi WA
            log.exception("Gagal menyimpan pesan WA masuk")

    def _on_qr(self, _client, data: bytes):
        with self._lock:
            if not self._terhubung:
                self._qr = data.decode() if isinstance(data, bytes) else str(data)

    def _on_pair(self, _client, ev):
        with self._lock:
            self._qr = None

    def _on_connected(self, client, _ev):
        nomor = nama = None
        try:
            me = client.get_me()
            nomor = me.JID.User or None
            nama = me.PushName or None
        except Exception:  # info akun hanya untuk tampilan
            pass
        with self._lock:
            self._terhubung = True
            self._qr = None
            self._nomor = nomor
            self._nama_akun = nama

    def _on_disconnected(self, _client, _ev):
        with self._lock:
            self._terhubung = False  # whatsmeow menyambung ulang sendiri

    def _on_logged_out(self, client, _ev):
        """Perangkat dicabut dari ponsel: sesi tidak berlaku lagi."""
        with self._lock:
            self._reset()
            if self._client is client:
                self._client = None
                self._thread = None

        def bersihkan():  # jangan stop() dari dalam callback Go
            self._stop_client(client)
            self._hapus_sesi()

        threading.Thread(target=bersihkan, daemon=True).start()

    def _jalan(self, client):
        try:
            client.connect()  # blocking sampai client.stop()
        except Exception:
            pass
        finally:
            with self._lock:
                if self._client is client:
                    self._client = None
                    self._thread = None
                    self._reset()

    @staticmethod
    def _stop_client(client):
        try:
            client.stop()
        except Exception:
            pass

    def _hapus_sesi(self):
        for akhiran in ("", "-wal", "-shm", "-journal"):
            Path(str(self._sesi) + akhiran).unlink(missing_ok=True)

    # ---------- kontrak WAGateway ----------

    def ada_sesi(self) -> bool:
        return self._sesi.exists()

    def status(self) -> dict:
        with self._lock:
            return {
                "terhubung": self._terhubung,
                "menunggu_qr": self._qr is not None and not self._terhubung,
                "nomor": self._nomor if self._terhubung else None,
                "nama": (self._nama_akun or "WhatsApp") if self._terhubung else None,
            }

    def qr(self) -> str | None:
        with self._lock:
            return None if self._terhubung else self._qr

    def hubungkan(self):
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            client = self._buat_client()
            self._client = client
            self._thread = threading.Thread(target=self._jalan, args=(client,), name="talentalab-wa-gw", daemon=True)
            self._thread.start()

    def putuskan(self):
        """Cabut perangkat tertaut (logout) lalu hentikan koneksi; perlu pindai QR lagi."""
        with self._lock:
            client, terhubung = self._client, self._terhubung
            self._client = None
            self._thread = None
            self._reset()
        if client is None:
            return
        if terhubung:
            try:
                client.logout()
            except Exception:
                pass
        self._stop_client(client)
        self._hapus_sesi()

    def berhenti(self):
        """Hentikan koneksi tanpa logout (sesi tetap tersimpan). Dipanggil saat dashboard ditutup."""
        with self._lock:
            client = self._client
            self._client = None
            self._thread = None
            self._reset()
        if client is not None:
            self._stop_client(client)

    def _client_siap(self):
        with self._lock:
            if self._client is None or not self._terhubung:
                raise GatewayError("WhatsApp belum terhubung.")
            return self._client

    def _jid_tujuan(self, client, jid: str):
        """Pastikan nomor terdaftar di WhatsApp; kembalikan JID resmi dari server."""
        nomor = jid.split("@", 1)[0]
        try:
            hasil = list(client.is_on_whatsapp(nomor))
        except Exception as e:
            raise GatewayError(f"Gagal mengecek nomor: {e}") from e
        for r in hasil:
            if r.IsIn:
                return r.JID
        raise GatewayError("Nomor tidak terdaftar di WhatsApp.")

    def kirim_teks(self, jid: str, teks: str) -> str:
        client = self._client_siap()
        tujuan = self._jid_tujuan(client, jid)
        try:
            return client.send_message(tujuan, teks).ID
        except Exception as e:
            raise GatewayError(f"Gagal mengirim: {e}") from e

    def kirim_media(self, jid: str, path: str, caption: str, jenis: str) -> str:
        client = self._client_siap()
        tujuan = self._jid_tujuan(client, jid)
        caption = caption or None
        try:
            if jenis == "gambar":
                resp = client.send_image(tujuan, path, caption=caption)
            else:
                nama = Path(path).name
                nama = nama.split("-", 1)[1] if "-" in nama else nama  # buang prefiks acak lampiran
                resp = client.send_document(tujuan, path, caption=caption, filename=nama,
                                            mimetype=mimetypes.guess_type(nama)[0] or "application/octet-stream")
            return resp.ID
        except Exception as e:
            raise GatewayError(f"Gagal mengirim lampiran: {e}") from e


def qr_svg(data: str) -> str:
    """SVG QR asli yang bisa dipindai aplikasi WhatsApp."""
    import segno

    svg = segno.make(data, error="l").svg_inline(scale=1, border=2, dark="#0A0D0B", light="#fff",
                                                 omitsize=True, svgclass="wa-qr-svg")
    return svg.replace("<svg ", '<svg role="img" aria-label="Kode QR WhatsApp" ', 1)


def _nomor_dari(jid, alt) -> str | None:
    """JID -> nomor 628xx. Alamat LID (anonim) diganti JID nomor HP alternatifnya."""
    if getattr(jid, "Server", "") == "lid":
        jid = alt
    if getattr(jid, "Server", "") != "s.whatsapp.net":
        return None
    return normalisasi(getattr(jid, "User", ""))


def _isi_pesan(msg) -> tuple[str, str] | None:
    """Proto Message -> (teks, jenis). None = bukan pesan percakapan (reaksi, edit, dll)."""
    for _ in range(3):  # buka pembungkus berlapis
        bungkus = next((f for f in _PEMBUNGKUS if msg.HasField(f)), None)
        if not bungkus:
            break
        msg = getattr(msg, bungkus).message
    if any(msg.HasField(f) for f in _ABAIKAN):
        return None
    if msg.conversation:
        return msg.conversation, "teks"
    if msg.HasField("extendedTextMessage"):
        return msg.extendedTextMessage.text, "teks"
    if msg.HasField("imageMessage"):
        return msg.imageMessage.caption, "gambar"
    if msg.HasField("videoMessage"):
        return msg.videoMessage.caption, "video"
    if msg.HasField("documentMessage"):
        d = msg.documentMessage
        return d.caption or d.fileName or d.title, "dokumen"
    if msg.ListFields():
        return TIDAK_DIDUKUNG, "lainnya"  # stiker, voice note, lokasi, kontak, ...
    return None


def uraikan_pesan(ev) -> dict | None:
    """MessageEv -> argumen chat_wa.simpan, atau None jika bukan chat pribadi yang relevan."""
    info = ev.Info
    src = info.MessageSource
    if src.IsGroup or src.Chat.Server not in ("s.whatsapp.net", "lid"):
        return None  # grup, status, broadcast, newsletter
    if src.IsFromMe:  # dikirim dari HP sendiri -> tetap tampil di percakapan
        nomor, arah = _nomor_dari(src.Chat, src.RecipientAlt), "keluar"
    else:
        nomor, arah = _nomor_dari(src.Sender, src.SenderAlt), "masuk"
    if not nomor:
        return None
    isi = _isi_pesan(ev.Message)
    if isi is None:
        return None
    ts = info.Timestamp or 0
    if ts > 10**11:  # milidetik
        ts /= 1000
    return {
        "nomor": nomor, "arah": arah, "teks": isi[0] or "", "jenis": isi[1], "id_pesan": info.ID or None,
        "waktu": datetime.fromtimestamp(ts) if ts else datetime.now(),
    }
