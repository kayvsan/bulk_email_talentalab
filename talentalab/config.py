"""Semua konfigurasi & path proyek. Nilai dibaca dari .env (lihat .env.example)."""

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

# Folder root proyek (satu level di atas paket talentalab/)
ROOT = Path(__file__).resolve().parent.parent


class ConfigError(Exception):
    """Konfigurasi di .env atau file konten tidak lengkap atau tidak valid."""


ENV_FILE = ROOT / ".env"

if load_dotenv:
    load_dotenv(ENV_FILE)


def _path(value: str) -> Path:
    """Path relatif dihitung dari root proyek, bukan dari folder tempat perintah dijalankan."""
    p = Path(value)
    return p if p.is_absolute() else ROOT / p


def _bool(value: str) -> bool:
    return value.strip().lower() in ("true", "1", "yes")


# ---------- SMTP ----------
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASS = os.getenv("SMTP_PASS", "")           # Gmail: pakai App Password, bukan password biasa
SMTP_FROM = os.getenv("SMTP_FROM", "").strip()   # Alamat di header From; kosong = sama dengan SMTP_USER
SENDER_NAME = os.getenv("SENDER_NAME", "Tim TalentaLab")

# ---------- Data penerima ----------
DATA_SOURCE = (os.getenv("DATA_SOURCE") or ("api" if os.getenv("API_KEY") else "json")).strip().lower()
DATA_FILE = _path(os.getenv("DATA_FILE") or os.getenv("EXCEL_FILE", "data/daftar_email.json"))
EXCEL_FILE = DATA_FILE  # Alias agar pemanggilan config.EXCEL_FILE tetap berjalan
SHEET_NAME = os.getenv("SHEET_NAME") or None      # None = sheet pertama (jika format xlsx)

# ---------- Champion Marketing API ----------
API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8010").strip().rstrip("/")
API_KEY = os.getenv("API_KEY", "").strip()
API_TIMEOUT = int(os.getenv("API_TIMEOUT", "15"))
API_FILTER_STATUS = os.getenv("API_FILTER_STATUS", "new").strip()
API_CACHE_DETIK = int(os.getenv("API_CACHE_DETIK", "10"))

# ---------- Aturan pengiriman ----------
JEDA_MIN = int(os.getenv("JEDA_MIN", "10"))           # detik
JEDA_MAX = int(os.getenv("JEDA_MAX", "60"))           # detik
MAKS_PER_HARI = int(os.getenv("MAKS_PER_HARI", "400"))  # batas aman (Gmail biasa ~500/hari)
IZINKAN_DUPLIKAT = _bool(os.getenv("IZINKAN_DUPLIKAT", "false"))

# ---------- File konten dinamis ----------
CONTENT_FILE = _path(os.getenv("CONTENT_FILE", "data/konten.json"))
TEMPLATE_KONTEN_DIR = _path(os.getenv("TEMPLATE_KONTEN_DIR", "data/templates"))

# ---------- Scheduler jadwal otomatis ----------
JADWAL_FILE = _path(os.getenv("JADWAL_FILE", "data/jadwal.json"))
JADWAL_TELAT_MAKS_MENIT = int(os.getenv("JADWAL_TELAT_MAKS_MENIT", "60"))

# ---------- Isi email ----------
WEBSITE_URL = os.getenv("WEBSITE_URL", "https://talentalab.biz.id")
WA_NUMBER = os.getenv("WA_NUMBER", "")                # 628123456789 atau 08123456789
WA_TEXT = os.getenv("WA_TEXT", "Halo Tim TalentaLab, saya tertarik mengetahui lebih lanjut tentang aplikasi TalentaLab.")
UNSUBSCRIBE_EMAIL = os.getenv("UNSUBSCRIBE_EMAIL", "").strip() or SMTP_FROM or SMTP_USER  # isi {unsub}
EMAIL_SUBJECT = os.getenv("EMAIL_SUBJECT", "{nama}, kelola perkembangan pemain & tim SSB Anda dalam satu aplikasi")
EMAIL_TEMPLATE_DIR = ROOT / "talentalab" / "email_templates"
EMAIL_TEMPLATE = os.getenv("EMAIL_TEMPLATE", "promo")  # promo.html + promo.txt

# ---------- File runtime (dibuat otomatis, tidak di-commit) ----------
RUNTIME_DIR = ROOT / "runtime"
LOG_FILE = RUNTIME_DIR / "kirim.log"
STOP_FILE = _path(os.getenv("STOP_FILE", "runtime/STOP"))  # dibuat dashboard untuk menghentikan pengiriman
PENDING_PATCH_FILE = RUNTIME_DIR / "pending_patch.json"
PREVIEW_FILE = ROOT / "preview" / "preview_email.html"

# ---------- Dashboard ----------
DASHBOARD_HOST = os.getenv("DASHBOARD_HOST", "127.0.0.1").strip()
DASHBOARD_PORT = int(os.getenv("DASHBOARD_PORT", "5000"))
DASHBOARD_USER = os.getenv("DASHBOARD_USER", "admin").strip() or "admin"
DASHBOARD_PASSWORD = os.getenv("DASHBOARD_PASSWORD", "").strip()

# ---------- Blast WhatsApp ----------
# Gateway: "mock" (simulasi, tanpa pengiriman nyata) atau "neonize" (kirim sungguhan).
WA_GATEWAY = os.getenv("WA_GATEWAY", "mock").strip().lower()
WA_JEDA_MIN = int(os.getenv("WA_JEDA_MIN", "20"))          # detik
WA_JEDA_MAX = int(os.getenv("WA_JEDA_MAX", "60"))          # detik
WA_MAKS_PER_HARI = int(os.getenv("WA_MAKS_PER_HARI", "100"))
WA_TEMPLATE_DIR = _path(os.getenv("WA_TEMPLATE_DIR", "data/wa_templates"))
WA_LAMPIRAN_DIR = _path(os.getenv("WA_LAMPIRAN_DIR", "data/wa_lampiran"))
WA_LAMPIRAN_MAKS_MB = int(os.getenv("WA_LAMPIRAN_MAKS_MB", "16"))
# Sesi login WhatsApp (neonize). Rahasia: siapa pun yang memegangnya bisa kirim atas nama nomor tertaut.
WA_SESI_FILE = _path(os.getenv("WA_SESI_FILE", "data/wa_sesi.sqlite3"))
WA_NOMOR_UJI = os.getenv("WA_NOMOR_UJI", "").strip()  # isian awal tombol "Kirim uji" di /wa
WA_LOG_FILE = RUNTIME_DIR / "kirim_wa.log"
WA_STOP_FILE = RUNTIME_DIR / "STOP_WA"
WA_STATUS_FILE = RUNTIME_DIR / "wa_status.json"
WA_CHAT_FILE = RUNTIME_DIR / "wa_chat.sqlite3"     # kotak masuk WA (balasan penerima blast)
