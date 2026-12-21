"""Menjalankan blast WA di thread latar dashboard.

Bukan subprocess seperti email: koneksi WhatsApp (neonize) harus tetap hidup di proses
dashboard, jadi pengiriman memakai gateway yang sama. Log ditulis ke runtime/kirim_wa.log.
Stop lewat file runtime/STOP_WA; jeda antar pesan bisa diinterupsi.
"""

import random
import threading
import time
from collections import deque
from datetime import datetime

from .. import config
from ..config import ConfigError
from . import antrean as antrean_wa
from . import chat_wa
from . import lampiran as lampiran_wa
from . import pesan as pesan_wa
from . import status_wa
from .gateway import GatewayError, get_gateway
from .nomor import ke_jid, normalisasi, tampil

# Baris contoh untuk kirim uji (sama dengan contoh preview), supaya {token} terlihat terisi.
CONTOH_UJI = {"nama": "Budi", "nama_ssb": "SSB Contoh", "kota": "Kota Batu", "provinsi": "Jawa Timur", "sumber": ""}

JEDA_SIMULASI = (1, 3)  # detik; simulasi tidak perlu menunggu selama kirim sungguhan


class RunnerWA:
    def __init__(self, gateway_factory=get_gateway, tidur=time.sleep):
        self._lock = threading.Lock()
        self._thread = None
        self._gateway_factory = gateway_factory
        self._tidur = tidur
        self.mode = None
        self.mulai = None
        self.jadwal = None
        self.progres = (0, 0)  # (diproses, total)

    @property
    def stop_diminta(self) -> bool:
        return config.WA_STOP_FILE.exists()

    def berjalan(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def tunggu(self, timeout: float | None = None):
        t = self._thread
        if t:
            t.join(timeout)

    def gateway(self):
        return self._gateway_factory()

    def bisa_kirim_nyata(self) -> tuple[bool, str]:
        try:
            gw = self.gateway()
        except ConfigError as e:
            return False, str(e)
        if not gw.nyata:
            return False, "Gateway WA belum terpasang (mode simulasi). Hanya Simulasi yang bisa dijalankan."
        if not gw.status().get("terhubung"):
            return False, "WhatsApp belum terhubung. Tautkan perangkat dulu."
        return True, ""

    def mulai_kirim(self, mode: str, teks: str = "", lampiran: str = "", provinsi: str = "", kota: str = "",
                    sumber: str = "", batas: int | None = None, jeda_min: int | None = None,
                    jeda_max: int | None = None, label: str | None = None, template: str = "",
                    rolling: list[str] | None = None):
        """rolling: daftar ID template WA yang dipakai bergantian per penerima (menggantikan teks/lampiran)."""
        if mode not in ("dry", "real"):
            return False, "Mode tidak dikenal."
        if self.berjalan():
            return False, "Blast WA masih berjalan."
        if rolling is not None:
            daftar_pesan, error = self._pesan_rolling(rolling)
        else:
            teks, info_lampiran, error = self._validasi_pesan(teks, lampiran)
            daftar_pesan = [(teks, info_lampiran, "")]
        if error:
            return False, error

        jlo = config.WA_JEDA_MIN if jeda_min is None else int(jeda_min)
        jhi = config.WA_JEDA_MAX if jeda_max is None else int(jeda_max)
        if not 5 <= jlo <= jhi <= 3600:
            return False, "Jeda harus memenuhi 5 ≤ min ≤ maks ≤ 3600 detik."

        if mode == "real":
            ok, alasan = self.bisa_kirim_nyata()
            if not ok:
                return False, alasan

        data, error = antrean_wa.dari_sumber(provinsi=provinsi, kota=kota, sumber=sumber)
        if error:
            return False, error
        daftar = data["antrean"]
        maks = batas if batas is not None else len(daftar)
        if mode == "real":
            maks = min(maks, max(0, config.WA_MAKS_PER_HARI - status_wa.terkirim_hari_ini()))
            if maks <= 0:
                return False, f"Kuota WA hari ini habis ({config.WA_MAKS_PER_HARI}/hari)."
        daftar = daftar[:max(0, int(maks))]
        if not daftar:
            return False, "Antrean WA kosong: tidak ada nomor valid yang belum dikirimi."

        judul = f'JADWAL WA "{label}"' if label else ("SIMULASI WA" if mode == "dry" else "KIRIM WA SUNGGUHAN")
        filt = [f"{k}={v.strip()}" for k, v in (("provinsi", provinsi), ("kota", kota), ("sumber", sumber)) if v and v.strip()]
        info = f" [{', '.join(filt)}]" if filt else ""
        if len(daftar_pesan) > 1:
            info += f" · rolling {len(daftar_pesan)} template"
        else:
            if template:
                from .template_wa import nama_template
                info += f" · template {nama_template(template)}"
            if daftar_pesan[0][1]:
                info += f" · lampiran {daftar_pesan[0][1]['label']}"

        config.RUNTIME_DIR.mkdir(exist_ok=True)
        config.WA_STOP_FILE.unlink(missing_ok=True)
        jeda = JEDA_SIMULASI if mode == "dry" else (jlo, jhi)
        with self._lock:
            self.mode, self.mulai, self.jadwal = mode, datetime.now(), label
            self.progres = (0, len(daftar))
            self._thread = threading.Thread(
                target=self._jalan, args=(mode, daftar_pesan, daftar, jeda, f"{judul}{info}"),
                name="talentalab-wa", daemon=True)
            self._thread.start()
        return True, f"{judul}{info} dimulai ({len(daftar)} nomor)."

    @classmethod
    def _pesan_rolling(cls, ids: list[str]):
        """([(teks, info_lampiran, nama_template), ...], error) untuk mode rolling."""
        from . import template_wa
        ids = list(dict.fromkeys(i for i in ids if i))  # buang kosong & dobel, urutan tetap
        if len(ids) < 2:
            return [], "Pilih minimal 2 template untuk rolling."
        hasil = []
        for tid in ids:
            try:
                tpl = template_wa.muat(tid)
            except ConfigError as e:
                return [], str(e)
            teks, info_lampiran, error = cls._validasi_pesan(tpl["teks"], tpl["lampiran"])
            if error:
                return [], f'Template "{tpl["nama"]}": {error}'
            hasil.append((teks, info_lampiran, tpl["nama"]))
        return hasil, None

    @staticmethod
    def _validasi_pesan(teks: str, lampiran: str):
        """(teks_bersih, info_lampiran, error)."""
        teks = (teks or "").replace("\r\n", "\n").strip()
        if not teks and not lampiran:
            return teks, None, "Isi pesan masih kosong."
        if len(teks) > pesan_wa.MAKS_KARAKTER:
            return teks, None, f"Pesan terlalu panjang (maks {pesan_wa.MAKS_KARAKTER} karakter)."
        asing = pesan_wa.token_tak_dikenal(teks)
        if asing:
            return teks, None, "Variabel tidak dikenal: " + ", ".join("{" + t + "}" for t in asing)
        info_lampiran = lampiran_wa.info(lampiran)
        if lampiran and not info_lampiran:
            return teks, None, "File lampiran tidak ditemukan. Unggah ulang."
        return teks, info_lampiran, None

    def kirim_uji(self, nomor: str, teks: str = "", lampiran: str = ""):
        """Kirim pesan yang sedang disusun ke satu nomor. Tidak memakai antrean, kuota, atau riwayat status."""
        tujuan = normalisasi(nomor)
        if not tujuan:
            return False, "Nomor uji tidak valid. Pakai format 08xx atau 628xx."
        teks, info_lampiran, error = self._validasi_pesan(teks, lampiran)
        if error:
            return False, error
        if self.berjalan():
            return False, "Blast WA sedang berjalan. Tunggu selesai sebelum kirim uji."
        ok, alasan = self.bisa_kirim_nyata()
        if not ok:
            return False, alasan
        isi = pesan_wa.render(teks, CONTOH_UJI)
        tampil_nomor = tampil(tujuan)
        try:
            id_pesan = self._kirim(self.gateway(), tujuan, isi, info_lampiran)
            catat_keluar(tujuan, isi, info_lampiran, id_pesan)
            hasil, ok = f"TERKIRIM -> {tampil_nomor}", True
        except (GatewayError, OSError, ConfigError) as e:
            hasil, ok = f"GAGAL -> {tampil_nomor}: {e}", False
        config.RUNTIME_DIR.mkdir(exist_ok=True)
        with open(config.WA_LOG_FILE, "a", encoding="utf-8") as fh:
            self._log(fh, f"[{datetime.now():%H:%M:%S}] [UJI] {hasil}")
        if ok:
            return True, f"Pesan uji terkirim ke {tampil_nomor}. Cek WhatsApp di ponsel tersebut."
        return False, f"Kirim uji gagal: {hasil.split(': ', 1)[-1]}"

    @staticmethod
    def _kirim(gw, nomor, isi, info_lampiran) -> str:
        if info_lampiran:
            return gw.kirim_media(ke_jid(nomor), str(lampiran_wa.path(info_lampiran["nama"])), isi,
                                  info_lampiran["jenis"])
        return gw.kirim_teks(ke_jid(nomor), isi)

    def _log(self, fh, teks: str):
        fh.write(teks + "\n")
        fh.flush()

    def _jalan(self, mode, daftar_pesan, daftar, jeda, judul):
        total = len(daftar)
        ok_n = gagal_n = 0
        # Rolling: penerima ke-i memakai template ke-(awal + i) secara bergiliran. Titik awal acak
        # supaya template pertama tidak selalu paling sering terpakai bila blast sering berhenti di tengah.
        awal = random.randrange(len(daftar_pesan))
        with open(config.WA_LOG_FILE, "a", encoding="utf-8") as fh:
            self._log(fh, f"\n===== Mulai {judul} {datetime.now():%Y-%m-%d %H:%M:%S} =====")
            self._log(fh, f"{total} nomor dalam antrean WA" + (" (SIMULASI)" if mode == "dry" else ""))
            gw = None if mode == "dry" else self.gateway()
            for i, row in enumerate(daftar, 1):
                if self.stop_diminta:
                    self._log(fh, "Dihentikan oleh pengguna.")
                    break
                teks, info_lampiran, nama_tpl = daftar_pesan[(awal + i - 1) % len(daftar_pesan)]
                isi = pesan_wa.render(teks, row)
                tujuan = f"{row['nomor']} ({row.get('nama_ssb') or row.get('nama') or '-'})"
                if len(daftar_pesan) > 1:
                    tujuan += f" [{nama_tpl}]"
                ts = f"{datetime.now():%H:%M:%S}"
                try:
                    if mode == "dry":
                        status_wa.tandai(row["nomor"], "simulasi")
                        self._log(fh, f"[{ts}] ({i}/{total}) [SIMULASI] -> {tujuan}")
                    else:
                        id_pesan = self._kirim(gw, row["nomor"], isi, info_lampiran)
                        status_wa.tandai(row["nomor"], "terkirim")
                        catat_keluar(row["nomor"], isi, info_lampiran, id_pesan)
                        self._log(fh, f"[{ts}] ({i}/{total}) TERKIRIM -> {tujuan}")
                    ok_n += 1
                except (GatewayError, OSError) as e:
                    gagal_n += 1
                    status_wa.tandai(row["nomor"], "gagal", str(e))
                    self._log(fh, f"[{ts}] ({i}/{total}) GAGAL -> {tujuan}: {e}")
                self.progres = (i, total)
                if i < total and not self._jeda(random.randint(*jeda)):
                    self._log(fh, "Dihentikan oleh pengguna.")
                    break
            self._log(fh, f"Selesai: {ok_n} berhasil, {gagal_n} gagal.")
            self._log(fh, f"===== Proses selesai {datetime.now():%Y-%m-%d %H:%M:%S} =====")
        config.WA_STOP_FILE.unlink(missing_ok=True)
        self.jadwal = None

    def _jeda(self, detik: float) -> bool:
        """Tunggu `detik`, berhenti lebih awal kalau stop diminta. False = stop."""
        akhir = time.monotonic() + detik
        while time.monotonic() < akhir:
            if self.stop_diminta:
                return False
            self._tidur(min(0.5, max(0.0, akhir - time.monotonic())))
        return not self.stop_diminta

    def hentikan(self):
        if not self.berjalan():
            return False, "Tidak ada blast WA yang berjalan."
        config.RUNTIME_DIR.mkdir(exist_ok=True)
        config.WA_STOP_FILE.touch()
        return True, "Permintaan stop dikirim. Blast WA berhenti setelah pesan yang sedang diproses."


def catat_keluar(nomor: str, isi: str, info_lampiran, id_pesan) -> None:
    """Catat pesan terkirim ke kotak masuk sebagai konteks balasan. Gagal mencatat tidak menggagalkan kirim."""
    try:
        jenis = info_lampiran["jenis"] if info_lampiran else "teks"
        chat_wa.simpan(nomor, "keluar", isi, jenis=jenis, id_pesan=str(id_pesan) if id_pesan else None)
    except Exception:
        pass


def tail_log(n: int = 50) -> list[str]:
    p = config.WA_LOG_FILE
    if not p.exists():
        return []
    with open(p, encoding="utf-8", errors="replace") as f:
        return [l if l.endswith("\n") else l + "\n" for l in deque(f, maxlen=n)]
