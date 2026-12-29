"""Menjalankan pengirim (bulk_email_talentalab.py) sebagai subprocess dari dashboard.

Hanya satu proses boleh jalan. Output-nya ditulis ke runtime/kirim.log.
Stop dilakukan dengan membuat file STOP; pengirim berhenti dengan rapi setelah email yang
sedang diproses. Kalau tidak berhenti dalam STOP_TIMEOUT detik, proses dipaksa berhenti.
"""

import os
import subprocess
import sys
import threading
import time
from datetime import datetime

from .. import config, excel, pustaka

CLI_SCRIPT = config.ROOT / "bulk_email_talentalab.py"
STOP_TIMEOUT = 60  # detik


class Runner:
    def __init__(self):
        self._lock = threading.Lock()
        self._proc = None
        self._log_fh = None
        self.mode = None    # "dry" / "real"
        self.mulai = None   # datetime mulai
        self.jadwal = None  # nama jadwal jika dimulai oleh scheduler

    @property
    def stop_diminta(self) -> bool:
        return config.STOP_FILE.exists()

    def berjalan(self) -> bool:
        """True kalau proses masih jalan. Bereskan proses yang sudah selesai."""
        with self._lock:
            if self._proc is None:
                return False
            code = self._proc.poll()
            if code is None:
                return True
            if self._log_fh:
                self._log_fh.write(f"===== Proses selesai (kode {code}) {datetime.now():%Y-%m-%d %H:%M:%S} =====\n")
                self._log_fh.close()
                self._log_fh = None
            self._proc = None
            self.jadwal = None
            return False

    def mulai_kirim(
        self,
        mode: str,
        provinsi: str = "",
        kota: str = "",
        sumber: str = "",
        batas: int | None = None,
        jeda_min: int | None = None,
        jeda_max: int | None = None,
        label: str | None = None,
        template: str = "",
        target: str = "ssb",
    ):
        if self.berjalan():
            return False, "Pengiriman masih berjalan."
        if excel.excel_sedang_dibuka():
            return False, f"{config.EXCEL_FILE.name} sedang terbuka di Excel. Simpan & tutup dulu."
        if mode == "real" and not config.SMTP_PASS:
            return False, "SMTP_PASS belum diisi di .env."

        try:
            pustaka.muat(template)  # template hilang/rusak ditolak sebelum proses dimulai
        except config.ConfigError as e:
            return False, str(e)

        config.RUNTIME_DIR.mkdir(exist_ok=True)
        config.STOP_FILE.unlink(missing_ok=True)  # sisa permintaan stop lama

        args = [sys.executable, "-u", str(CLI_SCRIPT), "--source", config.DATA_SOURCE]
        if mode == "dry":
            args.append("--dry-run")
        trial = target == "trial"
        if trial:
            if config.DATA_SOURCE != "api":
                return False, "Kirim ke pendaftar trial hanya tersedia untuk mode API."
            provinsi = kota = sumber = ""  # filter ini tidak berlaku untuk data trial
            args += ["--target", "trial"]
        if config.DATA_SOURCE == "api":
            if provinsi and provinsi.strip():
                args += ["--provinsi", provinsi.strip()]
            if kota and kota.strip():
                args += ["--kota", kota.strip()]
            if sumber and sumber.strip():
                args += ["--sumber", sumber.strip()]
        if batas is not None:
            args += ["--batas", str(int(batas))]
        if jeda_min is not None:
            args += ["--jeda-min", str(int(jeda_min))]
        if jeda_max is not None:
            args += ["--jeda-max", str(int(jeda_max))]

        if template:
            args += ["--template", template]

        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        if label:
            judul = f'JADWAL "{label}"'
        else:
            judul = "DRY-RUN" if mode == "dry" else "KIRIM SUNGGUHAN"
        filter_parts = [f"{k}={v.strip()}" for k, v in (("provinsi", provinsi), ("kota", kota), ("sumber", sumber)) if v and v.strip()]
        if trial:
            filter_parts.insert(0, "penerima=trial")
        filter_info = f" [{', '.join(filter_parts)}]" if filter_parts else ""
        opsi_parts = []
        if batas is not None:
            opsi_parts.append(f"maks {int(batas)}")
        if jeda_min is not None or jeda_max is not None:
            jlo = config.JEDA_MIN if jeda_min is None else int(jeda_min)
            jhi = config.JEDA_MAX if jeda_max is None else int(jeda_max)
            opsi_parts.append(f"jeda {jlo}–{jhi} dtk")
        opsi_info = f" ({', '.join(opsi_parts)})" if opsi_parts else ""
        if template:
            filter_info += f" · template {pustaka.nama_template(template)}"

        with self._lock:
            self._log_fh = open(config.LOG_FILE, "a", encoding="utf-8", buffering=1)
            self._log_fh.write(f"\n===== Mulai {judul}{filter_info}{opsi_info} {datetime.now():%Y-%m-%d %H:%M:%S} =====\n")
            self._proc = subprocess.Popen(args, cwd=config.ROOT, env=env, stdout=self._log_fh,
                                          stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
            self.mode, self.mulai, self.jadwal = mode, datetime.now(), label
        return True, f"{judul}{filter_info}{opsi_info} dimulai."

    def hentikan(self):
        if not self.berjalan():
            return False, "Tidak ada pengiriman yang berjalan."
        config.STOP_FILE.touch()
        proc = self._proc

        def paksa():
            deadline = time.time() + STOP_TIMEOUT
            while time.time() < deadline:
                if proc.poll() is not None:
                    return
                time.sleep(1)
            proc.terminate()

        threading.Thread(target=paksa, daemon=True).start()
        return True, "Permintaan stop dikirim. Berhenti setelah email yang sedang diproses."


def tail_log(n=50):
    try:
        with open(config.LOG_FILE, encoding="utf-8", errors="replace") as f:
            return f.readlines()[-n:]
    except FileNotFoundError:
        return []
