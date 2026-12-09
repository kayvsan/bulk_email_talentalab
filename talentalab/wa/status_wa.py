"""Riwayat kirim WA per nomor (runtime/wa_status.json), terpisah dari status email/API."""

import json
import os
import threading
from datetime import date, datetime

from .. import config

_LOCK = threading.Lock()


def _baca() -> dict:
    p = config.WA_STATUS_FILE
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def muat() -> dict:
    with _LOCK:
        return _baca()


def tandai(nomor: str, status: str, keterangan: str = ""):
    """status: terkirim | simulasi | gagal."""
    with _LOCK:
        data = _baca()
        data[nomor] = {"status": status, "waktu": f"{datetime.now():%Y-%m-%d %H:%M:%S}", "ket": keterangan[:200]}
        p = config.WA_STATUS_FILE
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)


def hapus_simulasi() -> int:
    with _LOCK:
        data = _baca()
        sisa = {k: v for k, v in data.items() if v.get("status") != "simulasi"}
        if len(sisa) != len(data):
            p = config.WA_STATUS_FILE
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(sisa, indent=1, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, p)
        return len(data) - len(sisa)


def terkirim_hari_ini(data: dict | None = None) -> int:
    data = muat() if data is None else data
    hari = date.today().isoformat()
    return sum(1 for v in data.values() if v.get("status") == "terkirim" and str(v.get("waktu", "")).startswith(hari))
