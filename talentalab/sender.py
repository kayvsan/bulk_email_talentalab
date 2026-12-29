"""Pengiriman email massal.

- Baca penerima dari Excel (kolom: Nama, Email, Status)
- Kirim email HTML yang dipersonalisasi ({nama})
- Jeda acak JEDA_MIN - JEDA_MAX detik antar email
- Tulis status (TERKIRIM / GAGAL / DUPLIKAT) kembali ke Excel tiap email,
  jadi kalau berhenti di tengah, jalankan ulang -> lanjut dari yang belum terkirim.
"""

import argparse
import json
import random
import smtplib
import ssl
import sys
import time
from datetime import datetime
from pathlib import Path

from . import api_client, config, content, excel, pustaka
from .email_builder import ConfigError, buat_email, get_wa_link, render_html


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


_QUOTA_KEYWORDS = (
    "5.4.5",
    "daily user sending quota",
    "quota exceeded",
    "sending limit",
    "too many",
    "rate limit",
    "try again later",
)


def _match_quota_response(code, err_raw) -> bool:
    if code == 421:
        return True
    if code in (450, 451, 452, 550, 554):
        msg = err_raw.decode("utf-8", "replace").lower() if isinstance(err_raw, bytes) else str(err_raw).lower()
        return any(tok in msg for tok in _QUOTA_KEYWORDS)
    return False


def _is_quota_or_rate_limit(exc: Exception) -> bool:
    """True jika error SMTP menandakan kuota harian Gmail habis (5.4.5) atau rate limit (421)."""
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return any(_match_quota_response(code, err) for code, err in exc.recipients.values())
    if isinstance(exc, smtplib.SMTPResponseException):
        return _match_quota_response(exc.smtp_code, exc.smtp_error)
    return False


def sisa_kuota_hari_ini(source: str, path: Path | None = None) -> tuple[int, int]:
    """Kembalikan (sisa_kuota, sudah_hari_ini) berdasarkan MAKS_PER_HARI dan pengiriman hari ini."""
    src = (source or config.DATA_SOURCE or "json").strip().lower()
    if src == "api":
        items = api_client.list_ssb(status="contacted")
        rows = [api_client.ke_internal(it) for it in items if isinstance(it, dict)]
        sudah = excel.ringkasan(rows, source="api")["hari_ini"] + trial_terkirim_hari_ini()
    else:
        rows, _ = excel.baca_penerima(path=path, source=src)
        sudah = excel.ringkasan(rows, source=src)["hari_ini"]
    return max(0, config.MAKS_PER_HARI - sudah), sudah


def trial_terkirim_hari_ini() -> int:
    """Jumlah pendaftar trial yang di-email hari ini (status contacted, waktu_terkirim hari ini).

    Kuota SMTP dipakai bersama dengan SSB. Kalau endpoint trial tidak bisa dibaca, dihitung 0
    supaya pengiriman SSB tidak ikut terhenti.
    """
    hari = datetime.now().date().isoformat()
    try:
        items = api_client.list_trials(status="contacted")
    except api_client.ApiError as e:
        log(f"PERINGATAN: Gagal membaca data trial untuk hitung kuota: {e}")
        return 0
    return sum(1 for it in items if isinstance(it, dict) and str(it.get("waktu_terkirim") or "")[:10] == hari)


# ---------------- Stop dari dashboard ----------------

def diminta_stop() -> bool:
    """True jika dashboard meminta berhenti (file STOP ada). File langsung dihapus."""
    if config.STOP_FILE.exists():
        config.STOP_FILE.unlink(missing_ok=True)
        return True
    return False


def jeda(detik: int):
    """Tidur per 1 detik supaya tombol Stop di dashboard langsung terasa."""
    for _ in range(detik):
        if config.STOP_FILE.exists():
            return
        time.sleep(1)


def _jeda_acak(jeda_min: int | None = None, jeda_max: int | None = None) -> int:
    """Kembalikan jeda acak (detik) memakai argumen jika ada, selain itu dari .env."""
    lo = config.JEDA_MIN if jeda_min is None else int(jeda_min)
    hi = config.JEDA_MAX if jeda_max is None else int(jeda_max)
    if hi < lo:
        hi = lo
    return random.randint(max(0, lo), max(0, hi))


# ---------------- SMTP ----------------

def buka_smtp(host: str, port: int, user: str, password: str):
    """Buka koneksi SMTP dan login. Error dilempar apa adanya ke pemanggil."""
    password = (password or "").strip().replace(" ", "")
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=30, context=ssl.create_default_context())
    else:
        server = smtplib.SMTP(host, port, timeout=30)
        server.ehlo()
        server.starttls(context=ssl.create_default_context())
        server.ehlo()
    server.login(user, password)
    return server


def koneksi_smtp():
    try:
        return buka_smtp(config.SMTP_HOST, config.SMTP_PORT, config.SMTP_USER, config.SMTP_PASS)
    except smtplib.SMTPAuthenticationError as e:
        sys.exit(
            f"\n[ERROR AUTH] Gagal login ke SMTP ({config.SMTP_USER}):\n{e}\n"
            "Solusi: Buat 'Sandi Aplikasi (App Password)' 16 digit di akun Google:\n"
            "https://myaccount.google.com/apppasswords"
        )
    except smtplib.SMTPServerDisconnected as e:
        sys.exit(
            f"\n[ERROR KONEKSI DITUTUP GMAIL]: {e}\n"
            "Gmail menutup koneksi karena menolak password biasa (wajib pakai App Password 16 karakter).\n"
            "Silakan buat Sandi Aplikasi di:\n"
            "https://myaccount.google.com/apppasswords"
        )


# ---------------- Antrean & kirim ----------------

def susun_antrean_json(data: list, izinkan_duplikat: bool):
    """Baris yang belum TERKIRIM / belum unsubscribe dari file JSON."""
    antrean, sudah_ada = [], set()
    for idx, r in enumerate(data):
        email = str(r.get("email") or "").strip().lower()
        status = str(r.get("status") or "").strip().upper()
        if not email or "@" not in email:
            continue
        if status in excel.STATUS_SELESAI:
            sudah_ada.add(email)
            continue
        if not izinkan_duplikat and email in sudah_ada:
            r["status"] = excel.DUPLIKAT
            continue
        sudah_ada.add(email)
        nama = str(r.get("nama") or "").strip()
        nama_ssb = str(r.get("nama_ssb") or r.get("nama ssb") or "").strip()
        kota = str(r.get("kota") or "").strip()
        provinsi = str(r.get("provinsi") or "").strip()
        sumber = str(r.get("sumber") or "").strip()
        antrean.append((idx, nama, email, nama_ssb, kota, provinsi, sumber))
    return antrean[:config.MAKS_PER_HARI]


def susun_antrean(ws, kol, izinkan_duplikat):
    """Baris yang belum TERKIRIM / belum unsubscribe. Duplikat ditandai di Excel."""
    antrean, sudah_ada = [], set()
    for r in range(2, ws.max_row + 1):
        email = str(ws.cell(r, kol["email"]).value or "").strip().lower()
        status = str(ws.cell(r, kol["status"]).value or "").strip().upper()
        if not email or "@" not in email:
            continue
        if status in excel.STATUS_SELESAI:
            sudah_ada.add(email)
            continue
        if not izinkan_duplikat and email in sudah_ada:
            ws.cell(r, kol["status"], excel.DUPLIKAT)
            continue
        sudah_ada.add(email)
        nama = ws.cell(r, kol["nama"]).value if "nama" in kol else ""
        antrean.append((r, str(nama or "").strip(), email))
    return antrean[:config.MAKS_PER_HARI]


def simpan(wb, path):
    if not excel.simpan(wb, path):
        log(f"PERINGATAN: File '{path.name}' sedang terbuka di aplikasi lain (Microsoft Excel). "
            "Harap simpan dan tutup file Excel agar update status tidak gagal.")


# ---------------- Alur API (Champion Marketing) ----------------

def _fungsi_update(jenis: str):
    """Fungsi PATCH status sesuai jenis data: 'trial' -> /trials/, selain itu -> /ssb/."""
    return api_client.update_trial_status if jenis == "trial" else api_client.update_status


def _catat_pending_patch(ssb_id: str, status: str, error: str, path: Path | None = None, jenis: str = "ssb"):
    """Catat PATCH yang gagal ke runtime/pending_patch.json agar bisa diulang tanpa kirim ulang email."""
    p = path or config.PENDING_PATCH_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    items = []
    if p.exists():
        try:
            loaded = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                items = loaded
        except Exception:
            items = []
    # Update entry kalau ssb_id sudah ada, atau tambah baru
    entry = {
        "id": ssb_id,
        "jenis": jenis,
        "status": status,
        "error": str(error)[:200],
        "waktu": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    items = [it for it in items if it.get("id") != ssb_id]
    items.append(entry)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def ulangi_pending_patch(path: Path | None = None) -> int:
    """Coba ulang PATCH yang sebelumnya gagal di runtime/pending_patch.json (tidak mengirim email)."""
    p = path or config.PENDING_PATCH_FILE
    if not p.exists():
        return 0
    try:
        items = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(items, list) or not items:
            return 0
    except Exception:
        return 0

    sisa = []
    berhasil = 0
    for it in items:
        ssb_id = it.get("id")
        status = it.get("status")
        if not ssb_id or not status:
            continue
        try:
            _fungsi_update(it.get("jenis", "ssb"))(ssb_id, status)
            berhasil += 1
            log(f"[RETRY PATCH] Berhasil update {ssb_id} -> {status}")
        except Exception as e:
            it["error"] = str(e)[:200]
            sisa.append(it)
            log(f"[RETRY PATCH] Masih gagal {ssb_id} -> {status}: {e}")

    if sisa:
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(sisa, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
    else:
        p.unlink(missing_ok=True)
    return berhasil


def susun_antrean_api(items: list[dict], izinkan_duplikat: bool, target_statuses: list[str] | None = None) -> list[dict]:
    """Susun antrean dari data SSB API: lewati yang tanpa email valid atau duplikat."""
    allowed = {s.strip().lower() for s in (target_statuses or ["new"]) if s.strip()}
    antrean, sudah_ada = [], set()
    for raw in items:
        if not isinstance(raw, dict):
            continue
        row = api_client.ke_internal(raw)
        ssb_id = row["id"]
        email = row["email"].strip().lower()
        status = row["status"].strip().lower()
        if not ssb_id or not email or "@" not in email:
            continue
        if allowed and status not in allowed:
            continue
        if not izinkan_duplikat and email in sudah_ada:
            continue
        sudah_ada.add(email)
        row["email"] = email
        antrean.append(row)
    return antrean[:config.MAKS_PER_HARI]


def _kirim_antrean(antrean: list[dict], dry_run: bool, jeda_min, jeda_max, jenis: str = "ssb"):
    """Kirim email ke antrean dan PATCH status (pending -> contacted/fail) di API.

    jenis 'ssb' memakai /api/v1/ssb/, 'trial' memakai /api/v1/trials/.
    """
    update = _fungsi_update(jenis)
    total = len(antrean)
    server = None if dry_run else koneksi_smtp()
    sukses = gagal = 0
    sedang_pending_id: str | None = None

    def _kembalikan_pending():
        nonlocal sedang_pending_id
        if sedang_pending_id:
            sid = sedang_pending_id
            sedang_pending_id = None
            try:
                update(sid, "new")
                log(f"Status {sid} dikembalikan ke 'new'.")
            except Exception as e:
                log(f"PERINGATAN: Gagal mengembalikan status {sid} ke 'new': {e}")

    try:
        for i, row in enumerate(antrean, 1):
            if diminta_stop():
                log("Dihentikan dari dashboard. Progres sudah tersimpan.")
                break

            ssb_id = row["id"]
            email = row["email"]
            nama = row["nama"]
            nama_ssb = row["nama_ssb"]
            kota = row["kota"]
            provinsi = row["provinsi"]
            sumber = row["sumber"]

            if dry_run:
                try:
                    msg = buat_email(nama, email, nama_ssb=nama_ssb, kota=kota, provinsi=provinsi, sumber=sumber)
                    log(f"({i}/{total}) [SIMULASI] -> {email} ({nama_ssb or 'SSB'}) | {msg['Subject']}")
                    sukses += 1
                except Exception as e:
                    log(f"({i}/{total}) [SIMULASI GAGAL] -> {email}: {e}")
                    gagal += 1
            else:
                # 1. Tandai pending sebelum kirim untuk mencegah kirim dobel
                try:
                    update(ssb_id, "pending")
                    sedang_pending_id = ssb_id
                except Exception as e:
                    log(f"({i}/{total}) GAGAL PATCH pending -> {email} ({ssb_id}): {e}")
                    gagal += 1
                    continue

                # Cek stop tepat sebelum kirim SMTP
                if diminta_stop():
                    _kembalikan_pending()
                    log("Dihentikan dari dashboard. Progres sudah tersimpan.")
                    break

                # 2. Kirim email via SMTP
                try:
                    msg = buat_email(nama, email, nama_ssb=nama_ssb, kota=kota, provinsi=provinsi, sumber=sumber)
                    try:
                        server.sendmail(config.SMTP_USER, [email], msg.as_string())
                    except smtplib.SMTPServerDisconnected:
                        log("Koneksi terputus, menyambung ulang...")
                        server = koneksi_smtp()
                        server.sendmail(config.SMTP_USER, [email], msg.as_string())
                    sedang_pending_id = None  # Email sudah terkirim, jangan revert ke new
                    log(f"({i}/{total}) TERKIRIM -> {email} ({nama_ssb or 'SSB'})")
                    sukses += 1

                    # 3a. Update status -> contacted
                    try:
                        update(ssb_id, "contacted")
                    except Exception as pe:
                        log(f"   PERINGATAN: Email terkirim, tapi gagal PATCH contacted ({ssb_id}): {pe}")
                        _catat_pending_patch(ssb_id, "contacted", str(pe), jenis=jenis)
                except KeyboardInterrupt:
                    raise
                except Exception as e:
                    if _is_quota_or_rate_limit(e):
                        _kembalikan_pending()
                        log(f"({i}/{total}) KUOTA SMTP HABIS / RATE LIMIT: {e}. "
                            "Status dikembalikan ke 'new' dan pengiriman dihentikan.")
                        break
                    sedang_pending_id = None
                    log(f"({i}/{total}) GAGAL -> {email}: {e}")
                    gagal += 1
                    # 3b. Update status -> fail
                    try:
                        update(ssb_id, "fail")
                    except Exception as pe:
                        log(f"   PERINGATAN: Gagal PATCH fail ({ssb_id}): {pe}")
                        _catat_pending_patch(ssb_id, "fail", str(pe), jenis=jenis)

            if i < total:
                detik = _jeda_acak(jeda_min, jeda_max)
                log(f"   jeda {detik} detik...")
                if not dry_run:
                    jeda(detik)
    except KeyboardInterrupt:
        _kembalikan_pending()
        log("Dihentikan oleh pengguna. Progres sudah tersimpan.")
    finally:
        _kembalikan_pending()
        if server:
            server.quit()
        excel.hapus_cache_api()

    log(f"Selesai. Terkirim: {sukses} | Gagal: {gagal}")


def kirim_semua_api(
    dry_run=False,
    izinkan_duplikat=False,
    filter_status: str | None = None,
    provinsi: str = "",
    kota: str = "",
    sumber: str = "",
    batas: int | None = None,
    jeda_min: int | None = None,
    jeda_max: int | None = None,
):
    """Ambil daftar penerima dari Champion Marketing API lalu kirim & PATCH status."""
    raw_filter = filter_status if filter_status is not None else config.API_FILTER_STATUS
    target_statuses = [s.strip().lower() for s in (raw_filter or "new").split(",") if s.strip()]
    if not target_statuses:
        target_statuses = ["new"]

    extra_filters = {}
    if provinsi and provinsi.strip():
        extra_filters["provinsi"] = provinsi.strip()
    if kota and kota.strip():
        extra_filters["kota_kab"] = kota.strip()
    if sumber and sumber.strip():
        extra_filters["sumber_data"] = sumber.strip()

    if not dry_run:
        ulangi_pending_patch()
        sisa, sudah_hari_ini = sisa_kuota_hari_ini("api")
        if sisa <= 0:
            log(f"Batas harian tercapai ({sudah_hari_ini}/{config.MAKS_PER_HARI} terkirim hari ini). Pengiriman dihentikan.")
            return
    else:
        sisa, sudah_hari_ini = config.MAKS_PER_HARI, 0

    if batas is not None:
        sisa = min(sisa, max(0, int(batas)))

    if len(target_statuses) == 1:
        items = api_client.list_ssb(status=target_statuses[0], **extra_filters)
    else:
        seen_ids = set()
        items = []
        for st in target_statuses:
            for it in api_client.list_ssb(status=st, **extra_filters):
                sid = it.get("id")
                if sid and sid not in seen_ids:
                    seen_ids.add(sid)
                    items.append(it)

    antrean = susun_antrean_api(items, izinkan_duplikat, target_statuses)[:sisa]
    total = len(antrean)
    filter_desc = ", ".join(f"{k}={v}" for k, v in [("status", ",".join(target_statuses)), *extra_filters.items()])
    kuota_info = f" | kuota hari ini: {sudah_hari_ini}/{config.MAKS_PER_HARI}" if not dry_run else ""
    log(f"{total} email dalam antrean API ({filter_desc}{kuota_info}) {'(DRY RUN)' if dry_run else ''}".strip())
    if total == 0:
        log("Tidak ada email baru dalam antrean API.")
        return

    _kirim_antrean(antrean, dry_run, jeda_min, jeda_max, jenis="ssb")


def susun_antrean_trial(items: list[dict], izinkan_duplikat: bool) -> list[dict]:
    """Antrean email trial: hanya status 'new' dengan email valid, tanpa duplikat."""
    antrean, sudah_ada = [], set()
    for raw in items:
        if not isinstance(raw, dict):
            continue
        t = api_client.trial_ke_internal(raw)
        email = t["email"].strip().lower()
        if not t["id"] or not email or "@" not in email or t["status"] != "new":
            continue
        if not izinkan_duplikat and email in sudah_ada:
            continue
        sudah_ada.add(email)
        antrean.append({
            "id": t["id"], "email": email, "nama": t["nama"], "nama_ssb": t["nama_ssb"],
            "kota": "", "provinsi": "", "sumber": "trial",
        })
    return antrean[:config.MAKS_PER_HARI]


def kirim_semua_trial(
    dry_run=False,
    izinkan_duplikat=False,
    batas: int | None = None,
    jeda_min: int | None = None,
    jeda_max: int | None = None,
):
    """Kirim email ke pendaftar trial berstatus 'new' (/api/v1/trials/) lalu PATCH statusnya."""
    if not dry_run:
        ulangi_pending_patch()
        sisa, sudah_hari_ini = sisa_kuota_hari_ini("api")
        if sisa <= 0:
            log(f"Batas harian tercapai ({sudah_hari_ini}/{config.MAKS_PER_HARI} terkirim hari ini). Pengiriman dihentikan.")
            return
    else:
        sisa, sudah_hari_ini = config.MAKS_PER_HARI, 0
    if batas is not None:
        sisa = min(sisa, max(0, int(batas)))

    items = api_client.list_trials(status="new", ordering="waktu_input_data")
    antrean = susun_antrean_trial(items, izinkan_duplikat)[:sisa]
    kuota_info = f" | kuota hari ini: {sudah_hari_ini}/{config.MAKS_PER_HARI}" if not dry_run else ""
    log(f"{len(antrean)} email dalam antrean TRIAL (status=new{kuota_info}) {'(DRY RUN)' if dry_run else ''}".strip())
    if not antrean:
        log("Tidak ada pendaftar trial baru dalam antrean.")
        return
    _kirim_antrean(antrean, dry_run, jeda_min, jeda_max, jenis="trial")


def kirim_semua(
    path: Path,
    dry_run=False,
    izinkan_duplikat=False,
    batas: int | None = None,
    jeda_min: int | None = None,
    jeda_max: int | None = None,
):
    src = "json" if path.suffix.lower() == ".json" else "xlsx"
    if not dry_run:
        sisa, sudah_hari_ini = sisa_kuota_hari_ini(src, path=path)
        if sisa <= 0:
            log(f"Batas harian tercapai ({sudah_hari_ini}/{config.MAKS_PER_HARI} terkirim hari ini). Pengiriman dihentikan.")
            return
    else:
        sisa = config.MAKS_PER_HARI

    if batas is not None:
        sisa = min(sisa, max(0, int(batas)))

    # 1. Alur File JSON (Utama)
    if path.suffix.lower() == ".json":
        data = excel.buka_json(path)
        antrean = susun_antrean_json(data, izinkan_duplikat)[:sisa]
        total = len(antrean)
        log(f"{total} email dalam antrean {'(DRY RUN)' if dry_run else ''}")
        if total == 0:
            log("Tidak ada email baru dalam antrean (semua sudah terkirim atau kosong).")
            return

        server = None if dry_run else koneksi_smtp()
        sukses = gagal = 0
        try:
            for i, (idx, nama, email, nama_ssb, kota, provinsi, sumber) in enumerate(antrean, 1):
                if diminta_stop():
                    log("Dihentikan dari dashboard. Progres sudah tersimpan.")
                    break
                try:
                    msg = buat_email(nama, email, nama_ssb=nama_ssb, kota=kota, provinsi=provinsi, sumber=sumber)
                    if dry_run:
                        log(f"({i}/{total}) [SIMULASI] -> {email} ({nama_ssb or 'SSB'}) | {msg['Subject']}")
                    else:
                        try:
                            server.sendmail(config.SMTP_USER, [email], msg.as_string())
                        except smtplib.SMTPServerDisconnected:
                            log("Koneksi terputus, menyambung ulang...")
                            server = koneksi_smtp()
                            server.sendmail(config.SMTP_USER, [email], msg.as_string())
                        log(f"({i}/{total}) TERKIRIM -> {email}")
                    data[idx]["status"] = excel.SIMULASI if dry_run else excel.TERKIRIM
                    sukses += 1
                except Exception as e:
                    if _is_quota_or_rate_limit(e):
                        log(f"({i}/{total}) KUOTA SMTP HABIS / RATE LIMIT: {e}. Pengiriman dihentikan.")
                        break
                    log(f"({i}/{total}) GAGAL -> {email}: {e}")
                    data[idx]["status"] = f"GAGAL: {str(e)[:80]}"
                    gagal += 1

                data[idx]["waktu"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                excel.simpan_json(data, path)

                if i < total:
                    detik = _jeda_acak(jeda_min, jeda_max)
                    log(f"   jeda {detik} detik...")
                    if not dry_run:
                        jeda(detik)
        except KeyboardInterrupt:
            log("Dihentikan oleh pengguna. Progres sudah tersimpan.")
        finally:
            if server:
                server.quit()
            excel.simpan_json(data, path)

        log(f"Selesai. Terkirim: {sukses} | Gagal: {gagal}")
        return

    # 2. Alur File Excel (.xlsx fallback)
    wb, ws = excel.buka_sheet(path)
    kol = excel.cari_kolom(ws)
    antrean = susun_antrean(ws, kol, izinkan_duplikat)[:sisa]
    total = len(antrean)
    log(f"{total} email dalam antrean {'(DRY RUN)' if dry_run else ''}")
    if total == 0:
        log("Tidak ada email baru dalam antrean (semua sudah terkirim atau kosong).")
        return

    server = None if dry_run else koneksi_smtp()
    sukses = gagal = 0
    try:
        for i, (row, nama, email) in enumerate(antrean, 1):
            if diminta_stop():
                log("Dihentikan dari dashboard. Progres sudah tersimpan.")
                break
            try:
                msg = buat_email(nama, email)
                if dry_run:
                    log(f"({i}/{total}) [SIMULASI] -> {email} | {msg['Subject']}")
                else:
                    try:
                        server.sendmail(config.SMTP_USER, [email], msg.as_string())
                    except smtplib.SMTPServerDisconnected:
                        log("Koneksi terputus, menyambung ulang...")
                        server = koneksi_smtp()
                        server.sendmail(config.SMTP_USER, [email], msg.as_string())
                    log(f"({i}/{total}) TERKIRIM -> {email}")
                ws.cell(row, kol["status"], excel.SIMULASI if dry_run else excel.TERKIRIM)
                sukses += 1
            except Exception as e:
                if _is_quota_or_rate_limit(e):
                    log(f"({i}/{total}) KUOTA SMTP HABIS / RATE LIMIT: {e}. Pengiriman dihentikan.")
                    break
                log(f"({i}/{total}) GAGAL -> {email}: {e}")
                ws.cell(row, kol["status"], f"GAGAL: {str(e)[:80]}")
                gagal += 1

            ws.cell(row, kol["waktu kirim"], datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            simpan(wb, path)

            if i < total:
                detik = _jeda_acak(jeda_min, jeda_max)
                log(f"   jeda {detik} detik...")
                if not dry_run:
                    jeda(detik)
    except KeyboardInterrupt:
        log("Dihentikan oleh pengguna. Progres sudah tersimpan.")
    finally:
        if server:
            server.quit()
        simpan(wb, path)

    log(f"Selesai. Terkirim: {sukses} | Gagal: {gagal}")


def tulis_preview(path: Path = config.PREVIEW_FILE):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_html(), encoding="utf-8")
    log(f"Preview ditulis ke {path.relative_to(config.ROOT)}")


# ---------------- CLI ----------------

def main(argv=None):
    ap = argparse.ArgumentParser(description="Kirim email massal TalentaLab (API/JSON/Excel).")
    ap.add_argument("--dry-run", action="store_true", help="Simulasi, tidak mengirim email dan tidak mengubah status API")
    ap.add_argument("--izinkan-duplikat", action="store_true", help="Tetap kirim meskipun alamat email sama")
    ap.add_argument("--source", choices=("api", "json", "xlsx"), default=config.DATA_SOURCE,
                    help="Sumber data penerima: api | json | xlsx (default dari .env)")
    ap.add_argument("--provinsi", default="", help="Filter API berdasarkan provinsi")
    ap.add_argument("--kota", default="", help="Filter API berdasarkan kota/kabupaten")
    ap.add_argument("--sumber", default="", help="Filter API berdasarkan sumber data")
    ap.add_argument("--batas", type=int, default=None, help="Batas maksimal email untuk proses ini")
    ap.add_argument("--jeda-min", type=int, default=None, help="Jeda minimum antar email (detik)")
    ap.add_argument("--jeda-max", type=int, default=None, help="Jeda maksimum antar email (detik)")
    ap.add_argument("--file", type=Path, default=config.DATA_FILE, help="File data penerima (JSON atau Excel)")
    ap.add_argument("--preview", action="store_true", help="Perbarui preview/preview_email.html lalu keluar")
    ap.add_argument("--template", default="", help="ID template tersimpan (kosong = konten Utama)")
    ap.add_argument("--target", choices=("ssb", "trial"), default="ssb",
                    help="Penerima mode API: ssb (default) atau trial (pendaftar /api/v1/trials/)")
    args = ap.parse_args(argv)

    konten_utama = config.CONTENT_FILE
    try:
        if args.template:
            config.CONTENT_FILE = pustaka.pastikan_ada(args.template)
            log(f"Template: {pustaka.nama_template(args.template)}")
        get_wa_link()  # validasi WA_NUMBER sebelum apa pun dikirim
        content.muat()  # validasi file konten yang dipakai
        if args.preview:
            tulis_preview()
            return
        if not args.dry_run and not config.SMTP_PASS:
            raise ConfigError("SMTP_PASS belum diisi di .env.")
        izinkan_duplikat = args.izinkan_duplikat or config.IZINKAN_DUPLIKAT
        if args.source == "api" and args.target == "trial":
            kirim_semua_trial(
                dry_run=args.dry_run,
                izinkan_duplikat=izinkan_duplikat,
                batas=args.batas,
                jeda_min=args.jeda_min,
                jeda_max=args.jeda_max,
            )
        elif args.source == "api":
            kirim_semua_api(
                dry_run=args.dry_run,
                izinkan_duplikat=izinkan_duplikat,
                provinsi=args.provinsi,
                kota=args.kota,
                sumber=args.sumber,
                batas=args.batas,
                jeda_min=args.jeda_min,
                jeda_max=args.jeda_max,
            )
        else:
            kirim_semua(
                args.file,
                dry_run=args.dry_run,
                izinkan_duplikat=izinkan_duplikat,
                batas=args.batas,
                jeda_min=args.jeda_min,
                jeda_max=args.jeda_max,
            )
    except (ConfigError, ValueError, api_client.ApiError) as e:
        sys.exit(f"ERROR: {e}")
    finally:
        config.CONTENT_FILE = konten_utama
