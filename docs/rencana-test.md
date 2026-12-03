# Rencana tes semua fitur

Status per 1 Desember 2026. Tahap 1 dan 2 sudah dijalankan. Tahap 3–5 belum.

| Tahap | Isi | Oleh | Status |
|---|---|---|---|
| 1 | Tes otomatis | Claude | 62 dari 62 lulus (lihat temuan 1) |
| 2 | Simulasi tanpa email asli | Claude | 90 dari 90 pemeriksaan lulus |
| 2b | Klik di browser | Anda | Belum |
| 3 | Email asli ke alamat sendiri | Anda | Belum |
| 4 | Kecocokan dengan API asli (hanya baca) | Anda | Belum |
| 5 | Server | Anda | Belum, menunggu VPS |

## Aturan aman

- Tahap 1–3 dijalankan di salinan `~/talentalab-uji` (port 5055), terpisah dari `.env` dan `data/` asli.
- Penerima hanya alamat milik sendiri.
- API produksi hanya dibaca lewat `--dry-run`.
- Salinan itu tidak ikut berubah kalau kode proyek diubah. Setelah ada perbaikan, salin ulang kodenya.

## Temuan

1. **Tes otomatis bergantung pada `.env`.** Tanpa `WA_NUMBER` ada 7 tes gagal, dan dengan
   `MAKS_PER_HARI=5` ada 5 yang gagal. Aplikasinya tidak salah; tesnya yang belum terisolasi.
2. **Dry-run di mode JSON/Excel mengubah file data.** Status ditulis `SIMULASI` (termasuk menimpa
   `GAGAL: …`, jadi pesan errornya hilang). Penerima tetap masuk antrean. Mode API tidak terpengaruh.

Keduanya belum diubah.

## Tahap 1: tes otomatis

```bash
cd ~/talentalab-uji
MAKS_PER_HARI=400 .venv/bin/python -m unittest discover tests
```

## Tahap 2: simulasi

```bash
cd ~/talentalab-uji
.venv/bin/python uji/simulasi.py
```

Skrip ini menjalankan dashboard sendiri, jadi matikan dulu dashboard uji. Skrip menghapus data,
template, dan jadwal di folder uji, dan menolak jalan kalau `SMTP_PASS` uji sudah terisi.

| Fitur | Yang dicek | Hasil |
|---|---|---|
| Halaman | Semua halaman, partial, dan file statis; tanpa Traceback | Lulus |
| Penerima | Filter status, pencarian | Lulus |
| Konten | Tambah, urutkan, hapus bagian; footer; reset; link `javascript:` dan footer tanpa `{unsub}` ditolak | Lulus |
| Warna | Dark, Light, Custom berbeda dan tersimpan | Lulus |
| Template | Buat, edit, hapus; nama ganda dan hapus yang dipakai jadwal ditolak | Lulus |
| Operasional | Dry-run memakai template terpilih; template hilang ditolak; Stop saat diam | Lulus |
| CLI | `--preview`, `--dry-run`, `--batas`, `--template` | Lulus |
| Dry-run JSON dan Excel | Penulisan status, duplikat, `BERHENTI`, batas 5 | Lulus |
| Pengaturan | Isian salah ditolak; server mati; `.env` izin 600; password tidak ada di HTML | Lulus |
| Jadwal | Tambah, edit, aktif/nonaktif, hapus; isian di luar batas ditolak | Lulus |
| API tiruan | Dry-run tanpa PATCH, filter, tambah, edit email, import CSV, reset status, API mati | Lulus |
| Keamanan | Basic Auth 401, CSRF 403, `0.0.0.0` tanpa password ditolak | Lulus |

**Tidak tercakup tahap 2:** tampilan dan JavaScript di browser, jadwal yang benar-benar jatuh
tempo, Stop saat sedang mengirim, SMTP sungguhan, dan API asli.

### 2b. Klik di browser

Jalankan `cd ~/talentalab-uji && .venv/bin/python dashboard.py`, buka http://127.0.0.1:5055.

- [ ] Konten: tambah, geser, hapus bagian; ganti warna (Dark, Light, Custom dengan 4 pemilih warna); preview ikut berubah
- [ ] Konten: Simpan sebagai Baru, dropdown template, Hapus Template
- [ ] Konten: pindah template saat ada perubahan belum disimpan memunculkan konfirmasi
- [ ] Operasional: pilih template, Dry-run, log bergerak
- [ ] Jadwal: modal tambah/edit, tombol Sen–Jum dan Setiap hari, dropdown template, Hapus
- [ ] Penerima: filter dan pencarian
- [ ] Ringkasan: kalender maju dan mundur
- [ ] Pengaturan: tombol Simpan dan Tes Koneksi memunculkan pesan
- [ ] Mode gelap/terang dan tampilan lebar HP
- [ ] Mode API (lihat perintah di 3.8, tanpa alamat): Tambah SSB (dropdown provinsi lalu kota, kotak cari,
      simpan tanpa kota harus ditolak), filter Jadwal, Edit Email, Download Format, Import CSV (kota "Bandung"
      harus masuk Bermasalah)

## Tahap 3: email asli ke alamat sendiri

Persiapan (ganti dengan alamat Gmail Anda):

```bash
cd ~/talentalab-uji
.venv/bin/python uji/isi_penerima.py alamat-anda@gmail.com
.venv/bin/python dashboard.py
```

Hasilnya 7 alias valid (`+uji1` sampai `+uji7`), satu duplikat, satu alamat rusak, dan satu
`BERHENTI`. Setiap mengubah `~/talentalab-uji/.env` dengan editor, restart dashboard.

- [ ] **3.1** Pengaturan: isi email Anda, Tes Koneksi dengan password salah (harus gagal), lalu App
      Password yang benar (berhasil), Simpan, Kirim Email Tes
- [ ] **3.2** Kirim Email Tes untuk Dark, Light, dan satu warna Custom di konten Utama. Cek di Gmail HP dan laptop: Inbox atau
      Spam, tata letak, nama pengirim, nama terisi, tombol WhatsApp, link unsubscribe
- [ ] **3.3** Ubah `JEDA_MIN=15` dan `JEDA_MAX=20` di `.env` uji, restart. Operasional: pilih template
      tersimpan, Mulai kirim. Email yang sampai harus template itu
- [ ] **3.4** Saat masih mengirim: simpan Konten dan Pengaturan harus ditolak
- [ ] **3.5** Klik Stop setelah 2 email, lalu Mulai kirim lagi: lanjut tanpa kirim dobel
- [ ] **3.6** Total berhenti di 5. Mulai kirim sekali lagi: "Batas harian tercapai". Alias `stop`
      tidak menerima apa pun
- [ ] **3.7** Jadwal. Ubah `MAKS_PER_HARI=50`, jalankan ulang `isi_penerima.py`, restart. Jumlah per
      jadwal 1–2 email:
  - [ ] Jam 2 menit lagi, tutup tab browser: terkirim, template sesuai, tidak terulang
  - [ ] Dua jadwal di jam yang sama: berjalan berurutan
  - [ ] Jadwal nonaktif: tidak jalan
  - [ ] Jam yang sudah lewat lebih dari 60 menit: "Dilewati: terlambat"
- [ ] **3.8** Mode API dengan API tiruan. Matikan dashboard, lalu di dua terminal:

```bash
# terminal 1
.venv/bin/python uji/api_tiruan.py alamat-anda@gmail.com
# terminal 2
DATA_SOURCE=api API_BASE_URL=http://127.0.0.1:8099 API_KEY=test-secret-key .venv/bin/python dashboard.py
```

  Mulai kirim: 3 email sampai, status berubah menjadi `contacted`.

Selesai tahap 3: hapus jadwal uji, matikan dashboard uji, dan hapus folder `~/talentalab-uji`
(berisi App Password) atau kosongkan `SMTP_PASS` di `.env`-nya.

## Tahap 4: kecocokan dengan API asli

Di folder proyek asli. Perintah ini hanya membaca, tidak mengirim dan tidak mengubah status:

```bash
.venv/bin/python bulk_email_talentalab.py --dry-run --source api --batas 5
```

- [ ] Alamat, nama SSB, dan subject di log terisi benar

PATCH ke API asli tidak teruji oleh rencana ini. Pada pengiriman sungguhan pertama, pakai jadwal
dengan jumlah kecil dan periksa statusnya di API.

## Tahap 5: server

Ikuti [deploy-vps.md](deploy-vps.md), lalu cek:

- [ ] `systemctl status talentalab-bulk` aktif, dan hidup lagi setelah server reboot
- [ ] Jam server Asia/Jakarta
- [ ] Dashboard hanya bisa dibuka lewat SSH tunnel atau Tailscale, dan meminta password
- [ ] API terjangkau dari VPS (dry-run di server)
- [ ] Jadwal tetap jalan saat laptop mati
