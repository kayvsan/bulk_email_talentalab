# Bulk Email TalentaLab

Kirim email promosi TalentaLab ke daftar penerima di Excel, lewat terminal atau dashboard web.

## Struktur folder

```
bulk_email_talentalab/
├── bulk_email_talentalab.py    # CLI: kirim / dry-run / preview
├── dashboard.py                # jalankan dashboard web
├── requirements.txt
├── .env                        # konfigurasi + password (JANGAN di-commit)
├── .env.example                # contoh isi .env
│
├── data/
│   └── daftar_email.xlsx       # daftar penerima (Nama, Email, Status, Waktu Kirim)
│
├── talentalab/                 # semua kode ada di sini
│   ├── api_client.py           # client HTTP Champion Marketing API (/api/v1/ssb/)
│   ├── config.py               # baca .env + semua path proyek
│   ├── email_builder.py        # susun subject, HTML, teks, link WhatsApp
│   ├── excel.py                # baca/tulis API, JSON, Excel + ringkasan status
│   ├── sender.py               # SMTP, antrean, loop kirim, CLI
│   ├── email_templates/
│   │   ├── promo.html          # isi email HTML (edit tampilan email di sini)
│   │   └── promo.txt           # versi teks biasa
│   └── web/                    # dashboard (Flask + HTMX)
│       ├── app.py              # route halaman & partial
│       ├── runner.py           # jalankan / hentikan pengirim sebagai subprocess
│       ├── templates/
│       │   ├── index.html
│       │   └── partials/       # stats, tabel, log, pesan (di-refresh HTMX)
│       └── static/
│           ├── dashboard.css
│           └── dashboard.js
│
├── preview/                    # preview_email.html & .png (hasil --preview)
├── runtime/                    # kirim.log & file STOP (otomatis, tidak di-commit)
└── docs/                       # rencana fitur (mis. dark/light mode)
```

### Mau mengubah apa? Buka file ini

| Ingin mengubah… | File |
|---|---|
| Susunan & teks email (tambah/hapus/urutkan bagian, subject, footer) | Halaman **Konten** di dashboard web (disimpan ke `data/konten.json`) |
| Template email tersimpan (isi + warna: Dark, Light, atau Custom) | Halaman **Konten** → **Simpan sebagai Baru** (disimpan ke `data/templates/`). Pilih yang dikirim di **Operasional**, di tiap **Jadwal**, atau lewat `--template <id>` (id = nama file tanpa `.json`) |
| Kerangka HTML / teks email | `talentalab/email_templates/promo.html` (+ `promo.txt`) & `talentalab/email_builder.py` |
| Akun pengirim (SMTP, App Password, nama pengirim) | Halaman **Pengaturan** di dashboard (disimpan ke `.env`) |
| Jeda, batas harian, nomor WA | `.env` |
| Cara status dibaca/ditulis ke Excel/JSON | `talentalab/excel.py` |
| Integrasi API Champion Marketing | `talentalab/api_client.py` |
| Proses kirim (SMTP, retry, antrean, kuota) | `talentalab/sender.py` |
| Tampilan dashboard | `talentalab/web/static/dashboard.css`, `templates/` |
| Tombol & endpoint dashboard | `talentalab/web/app.py` |

Placeholder yang bisa dipakai di template email: `{nama}`, `{website}`, `{wa_link}`, `{pengirim}`, `{unsub}`.

## Instalasi

1. Install Python 3, lalu: `pip install -r requirements.txt`
2. Salin `.env.example` jadi `.env`, lalu isi:
   - `SMTP_USER` dan `SMTP_PASS` (App Password Gmail 16 digit: Google Account > Security > 2-Step Verification > App passwords)
   - `WA_NUMBER` (nomor WhatsApp untuk tombol "Contact Us")
3. Isi `data/daftar_email.xlsx` (kolom Nama & Email). Biarkan kolom Status kosong.

## Deploy ke VPS

Supaya jadwal berjalan 24 jam, ikuti [docs/deploy-vps.md](docs/deploy-vps.md) (file layanan: `deploy/talentalab-bulk.service`).

## Integrasi Champion Marketing API

Selain file lokal (`json` / `xlsx`), daftar penerima SSB bisa diambil langsung dari Champion Marketing API (`/api/v1/ssb/`).

Tambahkan konfigurasi berikut di `.env`:
```env
DATA_SOURCE=api
API_BASE_URL=http://localhost:8010
API_KEY=isi_api_key_server_disini
API_TIMEOUT=15
API_FILTER_STATUS=new
API_CACHE_DETIK=10
```

Alur status saat pengiriman (`DATA_SOURCE=api`):
1. Pengirim mengambil SSB dengan status `API_FILTER_STATUS` (default `new`), melewati data tanpa email valid atau duplikat.
2. Sebelum kirim SMTP, status di-`PATCH` ke `pending` untuk mencegah kirim dobel.
3. Jika SMTP berhasil, status di-`PATCH` ke `contacted`; jika gagal, ke `fail`.
4. Jika `PATCH` gagal karena gangguan jaringan, ID dicatat ke `runtime/pending_patch.json` untuk dicoba ulang pada proses berikutnya tanpa mengirim ulang email.
5. Mode `--dry-run` hanya membaca data dan **tidak** mengirim `PATCH` apa pun ke API.

### Import Penerima dari CSV (Mode API)
Di halaman **Penerima**, tersedia tombol **Download Format** (`format_penerima.csv`, UTF-8 BOM, pemisah `;`) dan **Import CSV**:
- **Kolom wajib:** `nama_ssb`, `kota_kab`, `provinsi`
- **Kolom opsional:** `email`, `nama_pemilik`, `nama_pelatih`, `wa`, `sumber_data`
- **Provinsi dan kota/kabupaten** harus nama resmi (`Jawa Barat`; `Kota Bandung`, `Kabupaten Bandung`). Beda huruf besar-kecil, `Kab.`, `Jabar`, dan nama yang tidak ambigu (`Garut`) dibetulkan otomatis; yang tidak dikenali masuk daftar Bermasalah. Daftarnya ada di `talentalab/wilayah.json`, dan form **Tambah SSB** memakai dropdown dari daftar yang sama.
- Mendukung pemisah `;` maupun `,`, encoding UTF-8 (BOM) atau `cp1252`, maksimal **500 baris** dan **1 MB**.
- Nomor `wa` yang kehilangan angka `0` di depan karena Excel (`812...`) otomatis diperbaiki menjadi `0812...`.
- Baris contoh `@example.com` dan duplikat (berdasarkan `email`, atau `nama_ssb + kota_kab` jika email kosong) otomatis dilewati.
- Data yang diimport berstatus `new` dan akan ikut dikirimi email pada pengiriman berikutnya.

### Jadwal Otomatis (Scheduler)
Di halaman **Jadwal** (`/jadwal`), Anda dapat membuat beberapa jadwal pengiriman otomatis dengan jam mulai, hari (`Sen–Min`), jumlah email per hari, jeda acak (`5–3600` detik), serta filter provinsi/kota/sumber (disimpan di `data/jadwal.json`).

- **Cara kerja:** thread latar di `dashboard.py` memeriksa jadwal tiap 30 detik. Saat jam cocok (maksimal terlambat 60 menit), pengiriman dijalankan lewat `Runner` dengan batas `--batas` dan jeda `--jeda-min`/`--jeda-max`.
- **Kuota & tabrakan:** batas harian global `MAKS_PER_HARI` tetap berlaku di atas semua jadwal. Jika ada pengiriman lain yang sedang berjalan, jadwal menunggu sampai selesai (maksimal 60 menit).
- **Batasan:** proses `python dashboard.py` harus tetap berjalan (tab browser boleh ditutup). Jadwal selalu mengirim sungguhan — uji filter dulu lewat **Dry-run** di Operasional. Tombol **Stop** di Operasional juga menghentikan jadwal yang sedang berjalan tanpa mengulangnya di hari yang sama.

## Pemakaian

### Lewat terminal
```
python bulk_email_talentalab.py --dry-run --source api   # tes dari API, tanpa kirim & tanpa PATCH
python bulk_email_talentalab.py --source api             # kirim sungguhan dari API
python bulk_email_talentalab.py --dry-run --source json  # tes dari file JSON lokal
python bulk_email_talentalab.py --preview                # perbarui preview/preview_email.html
```

### Lewat dashboard
```
python dashboard.py
```
Buka http://127.0.0.1:5000. Dashboard menyediakan:
- Kartu ringkasan: total, terkirim, sisa antrean, gagal, terkirim hari ini.
- Kartu kalender: jumlah terkirim per tanggal (dari status & waktu kirim saat ini, bukan log riwayat).
- Tombol Dry-run / Mulai kirim / Stop. Stop berhenti dengan rapi dan progres tetap tersimpan.
- Tabel penerima dengan filter status dan pencarian.
- Log realtime dari `runtime/kirim.log`.

Tutup file Excel di Microsoft Excel sebelum mengirim. Kalau file masih terbuka, tombol kirim dinonaktifkan.

## Catatan
- Jeda antar email acak 10–60 detik (`JEDA_MIN` / `JEDA_MAX`).
- Status ditulis ke Excel setiap kali satu email selesai. Kalau proses berhenti, jalankan ulang dan pengiriman lanjut dari yang belum terkirim.
- Penerima yang membalas "BERHENTI": tulis `BERHENTI` di kolom Status supaya tidak dikirimi lagi.
- Batas 400 email per proses (`MAKS_PER_HARI`).
- Kirim email tes ke alamat sendiri dulu sebelum kirim massal.
