"""Scheduler pengiriman email otomatis (berbasis threading standar Python).

Menyimpan daftar jadwal di data/jadwal.json secara atomik, memvalidasi input,
menjalankan cek() secara deterministik (jam & runner dapat disuntikkan untuk tes),
dan menyediakan thread latar untuk dashboard.py.
"""

import json
import os
import re
import secrets
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from . import config
from .config import ConfigError

NAMA_HARI = ("Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min")
CHANNEL = ("email", "wa")
TARGET = ("ssb", "trial")
_JAM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_LOCK = threading.Lock()


def _get_path(path: Path | None = None) -> Path:
    return Path(path) if path is not None else config.JADWAL_FILE


def _baca_tanpa_lock(p: Path) -> list[dict[str, Any]]:
    if not p.exists():
        return []
    try:
        with open(p, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except Exception as e:
        raise ConfigError(f"File jadwal rusak ({p.name}): {e}") from e
    if not isinstance(raw, list):
        raise ConfigError(f"Format file jadwal ({p.name}) tidak valid: harus berupa daftar JSON.")
    return raw


def _tulis_tanpa_lock(items: list[dict[str, Any]], p: Path):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(items, f, indent=2, ensure_ascii=False)
        os.replace(tmp, p)
    except Exception as e:
        tmp.unlink(missing_ok=True)
        raise ConfigError(f"Gagal menyimpan file jadwal: {e}") from e


def maks_per_hari(channel: str = "email") -> int:
    return config.WA_MAKS_PER_HARI if channel == "wa" else config.MAKS_PER_HARI


def channel_jadwal(it: dict[str, Any]) -> str:
    """Jadwal lama tanpa field channel dianggap email."""
    return "wa" if it.get("channel") == "wa" else "email"


def target_jadwal(it: dict[str, Any]) -> str:
    """Jadwal lama tanpa field target dianggap menargetkan SSB."""
    return "trial" if it.get("target") == "trial" else "ssb"


def muat(path: Path | None = None) -> list[dict[str, Any]]:
    """Muat daftar jadwal dari data/jadwal.json. File tidak ada -> []; rusak -> ConfigError."""
    p = _get_path(path)
    with _LOCK:
        return _baca_tanpa_lock(p)


def validasi_jadwal(data: dict[str, Any]) -> dict[str, Any]:
    """Validasi & normalisasi satu entri jadwal."""
    if not isinstance(data, dict):
        raise ConfigError("Data jadwal tidak valid.")

    nama = str(data.get("nama") or "").strip()
    if not (1 <= len(nama) <= 60):
        raise ConfigError("Nama jadwal harus diisi (1–60 karakter).")

    jam_raw = str(data.get("jam") or "").strip()
    m = _JAM_RE.match(jam_raw)
    if not m:
        raise ConfigError("Format jam tidak valid. Gunakan HH:MM (00:00–23:59).")
    jam = f"{m.group(1)}:{m.group(2)}"

    hari_raw = data.get("hari")
    if not isinstance(hari_raw, (list, tuple, set)):
        raise ConfigError("Pilih minimal satu hari pengiriman.")
    hari_set: set[int] = set()
    for h in hari_raw:
        try:
            hi = int(h)
        except (TypeError, ValueError) as e:
            raise ConfigError(f"Nilai hari tidak valid: {h!r}.") from e
        if not (0 <= hi <= 6):
            raise ConfigError(f"Nilai hari harus 0–6 (Senin–Minggu), bukan {hi}.")
        hari_set.add(hi)
    if not hari_set:
        raise ConfigError("Pilih minimal satu hari pengiriman.")
    hari = sorted(hari_set)

    channel = str(data.get("channel") or "email").strip().lower()
    if channel not in CHANNEL:
        raise ConfigError("Channel jadwal harus email atau wa.")
    maks = maks_per_hari(channel)

    try:
        jumlah = int(data.get("jumlah"))
    except (TypeError, ValueError) as e:
        raise ConfigError("Jumlah per hari harus berupa bilangan bulat.") from e
    if not (1 <= jumlah <= maks):
        raise ConfigError(f"Jumlah per hari harus antara 1 sampai {maks}.")

    try:
        jeda_min = int(data.get("jeda_min"))
        jeda_max = int(data.get("jeda_max"))
    except (TypeError, ValueError) as e:
        raise ConfigError("Jeda minimum dan maksimum harus berupa bilangan bulat (detik).") from e
    if not (5 <= jeda_min <= jeda_max <= 3600):
        raise ConfigError("Jeda harus memenuhi 5 ≤ min ≤ maks ≤ 3600 detik.")

    target = str(data.get("target") or "ssb").strip().lower()
    if target not in TARGET:
        raise ConfigError("Penerima jadwal harus ssb atau trial.")
    if target == "trial" and channel != "email":
        raise ConfigError("Pendaftar trial hanya bisa dijadwalkan lewat email, bukan WhatsApp.")

    provinsi = str(data.get("provinsi") or "").strip()
    kota = str(data.get("kota") or "").strip()
    sumber = str(data.get("sumber") or "").strip()
    if target == "trial":
        provinsi = kota = sumber = ""  # data trial tidak punya provinsi/kota/sumber
    for lbl, val in (("Provinsi", provinsi), ("Kota/Kab", kota), ("Sumber", sumber)):
        if len(val) > 100:
            raise ConfigError(f"{lbl} maksimal 100 karakter.")

    template = str(data.get("template") or "").strip()
    wa_template = str(data.get("wa_template") or "").strip()
    if channel == "wa" and not wa_template:
        raise ConfigError("Pilih template WA untuk jadwal WhatsApp.")

    aktif_val = data.get("aktif", True)
    if isinstance(aktif_val, str):
        aktif = aktif_val.strip().lower() in ("true", "1", "yes", "on")
    else:
        aktif = bool(aktif_val)

    return {
        "nama": nama,
        "aktif": aktif,
        "jam": jam,
        "hari": hari,
        "jumlah": jumlah,
        "jeda_min": jeda_min,
        "jeda_max": jeda_max,
        "provinsi": provinsi,
        "kota": kota,
        "sumber": sumber,
        "template": template,
        "channel": channel,
        "target": target,
        "wa_template": wa_template if channel == "wa" else "",
    }


def simpan_jadwal(data: dict[str, Any], path: Path | None = None) -> dict[str, Any]:
    """Tambah jadwal baru (tanpa id) atau edit jadwal lama (dengan id) secara atomik."""
    p = _get_path(path)
    clean = validasi_jadwal(data)
    jid = str(data.get("id") or "").strip()

    with _LOCK:
        items = _baca_tanpa_lock(p)
        if jid:
            for it in items:
                if it.get("id") == jid:
                    it.update(clean)
                    _tulis_tanpa_lock(items, p)
                    return dict(it)
            raise ConfigError(f"Jadwal dengan ID '{jid}' tidak ditemukan.")

        baru = {
            "id": secrets.token_hex(4),
            **clean,
            "terakhir_jalan": "",
            "hasil_terakhir": "",
        }
        items.append(baru)
        _tulis_tanpa_lock(items, p)
        return dict(baru)


def hapus(jadwal_id: str, path: Path | None = None) -> bool:
    """Hapus jadwal berdasarkan ID."""
    p = _get_path(path)
    with _LOCK:
        items = _baca_tanpa_lock(p)
        baru = [it for it in items if it.get("id") != jadwal_id]
        if len(baru) == len(items):
            raise ConfigError(f"Jadwal dengan ID '{jadwal_id}' tidak ditemukan.")
        _tulis_tanpa_lock(baru, p)
        return True


def set_aktif(jadwal_id: str, aktif: bool, path: Path | None = None) -> dict[str, Any]:
    """Nyalakan atau matikan satu jadwal."""
    p = _get_path(path)
    with _LOCK:
        items = _baca_tanpa_lock(p)
        for it in items:
            if it.get("id") == jadwal_id:
                it["aktif"] = bool(aktif)
                _tulis_tanpa_lock(items, p)
                return dict(it)
        raise ConfigError(f"Jadwal dengan ID '{jadwal_id}' tidak ditemukan.")


def format_hari(hari: list[int]) -> str:
    """Format daftar hari [0..6] menjadi teks ringkas seperti 'Sen–Jum' atau 'Setiap hari'."""
    s = sorted({int(d) for d in hari if 0 <= int(d) <= 6})
    if s == [0, 1, 2, 3, 4, 5, 6]:
        return "Setiap hari"
    if s == [0, 1, 2, 3, 4]:
        return "Sen–Jum"
    if s == [5, 6]:
        return "Sab–Min"
    return ", ".join(NAMA_HARI[d] for d in s)


def jalan_berikutnya(jadwal: dict[str, Any], sekarang: datetime | None = None) -> datetime | None:
    """Hitung waktu jalan berikutnya untuk jadwal aktif, atau None jika nonaktif."""
    if not jadwal.get("aktif"):
        return None
    hari = jadwal.get("hari") or []
    jam_str = str(jadwal.get("jam") or "")
    m = _JAM_RE.match(jam_str)
    if not hari or not m:
        return None

    now = sekarang or datetime.now()
    hh, mm = int(m.group(1)), int(m.group(2))
    telat_maks = timedelta(minutes=config.JADWAL_TELAT_MAKS_MENIT)
    hari_set = {int(h) for h in hari}

    for offset in range(8):
        tgl = now.date() + timedelta(days=offset)
        if tgl.weekday() not in hari_set:
            continue
        dt = datetime(tgl.year, tgl.month, tgl.day, hh, mm)
        if offset == 0:
            if jadwal.get("terakhir_jalan") == tgl.isoformat():
                continue
            if now > dt + telat_maks:
                continue
        return dt
    return None


def beban_per_hari(items: list[dict[str, Any]], channel: str = "email") -> dict[str, Any]:
    """Hitung total jumlah kiriman jadwal aktif per hari (per channel) untuk peringatan batas harian."""
    batas = maks_per_hari(channel)
    total_hari = [0] * 7
    for it in items:
        if not it.get("aktif") or channel_jadwal(it) != channel:
            continue
        jml = int(it.get("jumlah") or 0)
        for d in it.get("hari") or []:
            if 0 <= int(d) <= 6:
                total_hari[int(d)] += jml
    melebihi = [
        f"{NAMA_HARI[d]} ({total_hari[d]})"
        for d in range(7)
        if total_hari[d] > batas
    ]
    return {
        "maks": max(total_hari) if total_hari else 0,
        "melebihi": melebihi,
    }


def cek(sekarang: datetime, runner, path: Path | None = None, runner_wa=None) -> list[str]:
    """Periksa semua jadwal pada waktu `sekarang` dan jalankan yang siap lewat `runner`.

    Mengembalikan daftar pesan aktivitas untuk ditulis ke log.
    """
    p = _get_path(path)
    hari_ini = sekarang.date().isoformat()
    wd = sekarang.weekday()
    telat_maks = timedelta(minutes=config.JADWAL_TELAT_MAKS_MENIT)
    pesan_log: list[str] = []

    with _LOCK:
        items = _baca_tanpa_lock(p)
        berubah = False

        # Urutkan deterministik berdasarkan jam dan id agar jadwal jam sama berjalan berurutan
        kandidat = sorted(items, key=lambda it: (str(it.get("jam") or ""), str(it.get("id") or "")))
        for it in kandidat:
            if not it.get("aktif"):
                continue
            if wd not in (it.get("hari") or []):
                continue
            if it.get("terakhir_jalan") == hari_ini:
                continue

            m = _JAM_RE.match(str(it.get("jam") or ""))
            if not m:
                continue
            jam_mulai = datetime(sekarang.year, sekarang.month, sekarang.day, int(m.group(1)), int(m.group(2)))

            if sekarang < jam_mulai:
                continue

            if sekarang > jam_mulai + telat_maks:
                it["terakhir_jalan"] = hari_ini
                it["hasil_terakhir"] = "Dilewati: terlambat"
                berubah = True
                pesan_log.append(f'[JADWAL] "{it["nama"]}" dilewati (terlambat > {config.JADWAL_TELAT_MAKS_MENIT} menit).')
                continue

            if channel_jadwal(it) == "wa":
                if runner_wa is None or runner_wa.berjalan():
                    continue  # tanpa runner WA (mis. CLI) atau sedang jalan: tunggu putaran berikutnya
                ok, teks = _mulai_jadwal_wa(it, runner_wa)
            elif runner.berjalan():
                # Tunggu putaran berikutnya sampai pengiriman aktif selesai
                continue
            else:
                ok, teks = _mulai_jadwal_email(it, runner)

            it["terakhir_jalan"] = hari_ini
            if ok:
                it["hasil_terakhir"] = f"Dimulai {sekarang:%H:%M:%S}"
                pesan_log.append(f'[JADWAL] "{it["nama"]}" dimulai ({teks}).')
            else:
                it["hasil_terakhir"] = f"Gagal: {teks}"[:120]
                pesan_log.append(f'[JADWAL] "{it["nama"]}" gagal dimulai: {teks}')
            berubah = True

        if berubah:
            _tulis_tanpa_lock(items, p)

    return pesan_log


def _mulai_jadwal_email(it: dict[str, Any], runner):
    return runner.mulai_kirim(
        "real",
        provinsi=it.get("provinsi", ""),
        kota=it.get("kota", ""),
        sumber=it.get("sumber", ""),
        batas=int(it.get("jumlah", 1)),
        jeda_min=int(it.get("jeda_min", config.JEDA_MIN)),
        jeda_max=int(it.get("jeda_max", config.JEDA_MAX)),
        label=it.get("nama", ""),
        template=it.get("template", ""),
        target=target_jadwal(it),
    )


def _mulai_jadwal_wa(it: dict[str, Any], runner_wa):
    """Jadwal WA mengirim sungguhan jika gateway siap; selama gateway simulasi, jalan sebagai simulasi."""
    from .wa import template_wa
    rolling = None
    tpl = {"teks": "", "lampiran": ""}
    if it.get("wa_template") == template_wa.ROLLING_SEMUA:
        rolling = [t["id"] for t in template_wa.daftar()]  # template terbaru saat jadwal berjalan
    else:
        try:
            tpl = template_wa.muat(it.get("wa_template", ""))
        except ConfigError as e:
            return False, str(e)
    try:
        gw_nyata = runner_wa.gateway().nyata
    except ConfigError as e:
        return False, str(e)
    return runner_wa.mulai_kirim(
        "real" if gw_nyata else "dry",
        teks=tpl["teks"],
        lampiran=tpl["lampiran"],
        provinsi=it.get("provinsi", ""),
        kota=it.get("kota", ""),
        sumber=it.get("sumber", ""),
        batas=int(it.get("jumlah", 1)),
        jeda_min=int(it.get("jeda_min", config.WA_JEDA_MIN)),
        jeda_max=int(it.get("jeda_max", config.WA_JEDA_MAX)),
        label=it.get("nama", ""),
        template="" if rolling is not None else it.get("wa_template", ""),
        rolling=rolling,
    )


def _tulis_log(pesan_list: list[str]):
    if not pesan_list:
        return
    try:
        config.RUNTIME_DIR.mkdir(exist_ok=True)
        with open(config.LOG_FILE, "a", encoding="utf-8") as f:
            ts = datetime.now().strftime("%H:%M:%S")
            for msg in pesan_list:
                f.write(f"[{ts}] {msg}\n")
    except Exception:
        pass


def mulai_thread(runner, interval: int = 30, path: Path | None = None, runner_wa=None) -> threading.Thread:
    """Jalankan thread daemon scheduler yang memeriksa jadwal setiap `interval` detik."""
    def _loop():
        while True:
            try:
                logs = cek(datetime.now(), runner, path=path, runner_wa=runner_wa)
                _tulis_log(logs)
            except Exception as e:
                _tulis_log([f"[JADWAL ERROR] {e}"])
            time.sleep(interval)

    t = threading.Thread(target=_loop, name="talentalab-scheduler", daemon=True)
    t.start()
    return t
