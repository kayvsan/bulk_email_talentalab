"""Pengaturan akun pengirim (SMTP) dari dashboard, disimpan ke .env.

Password tidak pernah dikirim balik ke browser. Kolom password kosong berarti memakai yang
tersimpan, kecuali server (host/port) diganti.
"""

import os
import smtplib

from . import config, pustaka
from .config import ConfigError
from .email_builder import buat_email
from .sender import buka_smtp

try:
    from dotenv import set_key
except ImportError:
    set_key = None

_ERROR_SMTP = (smtplib.SMTPException, OSError, UnicodeError)


def _satu_baris(nilai, label: str) -> str:
    s = str(nilai or "").strip()
    if any(c in s for c in "\r\n\0"):
        raise ConfigError(f"{label} tidak boleh memuat baris baru.")
    if len(s) > 200:
        raise ConfigError(f"{label} maksimal 200 karakter.")
    return s


def validasi(data) -> dict:
    """Validasi isian form. `password` pada hasil sudah berisi password yang akan dipakai."""
    host = _satu_baris(data.get("host"), "Server SMTP")
    if not host or " " in host:
        raise ConfigError("Server SMTP harus diisi, tanpa spasi.")
    try:
        port = int(str(data.get("port") or "").strip())
    except ValueError as e:
        raise ConfigError("Port harus berupa angka.") from e
    if not 1 <= port <= 65535:
        raise ConfigError("Port harus antara 1 dan 65535.")
    user = _satu_baris(data.get("user"), "Email pengirim")
    if user.count("@") != 1 or " " in user or not all(user.split("@")):
        raise ConfigError("Email pengirim tidak valid.")
    dari = _satu_baris(data.get("dari"), "Alamat From")
    if dari and (dari.count("@") != 1 or any(c in dari for c in " ,;<>\"") or not all(dari.split("@"))):
        raise ConfigError("Alamat From tidak valid.")
    nama = _satu_baris(data.get("nama"), "Nama pengirim")
    if not nama:
        raise ConfigError("Nama pengirim harus diisi.")

    # App Password Gmail sering disalin dengan spasi per 4 huruf
    password = _satu_baris(data.get("password"), "Password").replace(" ", "")
    if not password:
        # Password tersimpan tidak boleh dikirim ke server lain
        if host.lower() != config.SMTP_HOST.strip().lower() or port != config.SMTP_PORT:
            raise ConfigError("Server atau port diganti: ketik ulang password.")
        password = config.SMTP_PASS
    if not password:
        raise ConfigError("Password belum diisi.")

    return {"host": host, "port": port, "user": user, "password": password, "nama": nama, "dari": dari}


def simpan(data):
    """Tulis ke .env lalu terapkan ke proses yang sedang berjalan."""
    if set_key is None:
        raise ConfigError("python-dotenv belum terpasang: pip install -r requirements.txt")
    d = validasi(data)
    nilai = {
        "SMTP_HOST": d["host"],
        "SMTP_PORT": str(d["port"]),
        "SMTP_USER": d["user"],
        "SMTP_PASS": d["password"],
        "SMTP_FROM": d["dari"],
        "SENDER_NAME": d["nama"],
    }
    try:
        config.ENV_FILE.touch(mode=0o600, exist_ok=True)
        for kunci, isi in nilai.items():
            set_key(config.ENV_FILE, kunci, isi, quote_mode="always")
        config.ENV_FILE.chmod(0o600)  # berisi password
    except OSError as e:
        raise ConfigError(f"Gagal menulis {config.ENV_FILE.name}: {e}") from e

    # os.environ diwariskan ke proses pengirim, dan load_dotenv tidak menimpa nilai yang sudah ada
    os.environ.update(nilai)
    config.SMTP_HOST, config.SMTP_PORT = d["host"], d["port"]
    config.SMTP_USER, config.SMTP_PASS = d["user"], d["password"]
    config.SENDER_NAME, config.SMTP_FROM = d["nama"], d["dari"]
    if "UNSUBSCRIBE_EMAIL" not in os.environ:  # {unsub} ikut alamat From
        config.UNSUBSCRIBE_EMAIL = d["dari"] or d["user"]


def tes_koneksi(data):
    """Login ke SMTP memakai isi form, tanpa menyimpan."""
    d = validasi(data)
    try:
        server = buka_smtp(d["host"], d["port"], d["user"], d["password"])
        server.quit()
    except _ERROR_SMTP as e:
        raise ConfigError(f"Koneksi gagal: {e}") from e


def kirim_email_tes(tujuan: str, template: str = ""):
    """Kirim satu email tes memakai pengaturan tersimpan. `template` kosong = konten Utama."""
    tujuan = _satu_baris(tujuan, "Alamat tujuan")
    if tujuan.count("@") != 1 or any(c in tujuan for c in " ,;<>") or not all(tujuan.split("@")):
        raise ConfigError("Isi satu alamat email tujuan yang valid.")
    if not config.SMTP_PASS:
        raise ConfigError("Password belum disimpan.")
    path = pustaka.pastikan_ada(str(template or "").strip())
    msg = buat_email("Tes", tujuan, path=path)
    try:
        server = buka_smtp(config.SMTP_HOST, config.SMTP_PORT, config.SMTP_USER, config.SMTP_PASS)
        try:
            server.sendmail(config.SMTP_USER, [tujuan], msg.as_string())
        finally:
            server.close()
    except _ERROR_SMTP as e:
        raise ConfigError(f"Email tes gagal: {e}") from e
