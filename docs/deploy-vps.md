# Deploy ke VPS dengan systemd

Untuk Ubuntu 22.04+ atau Debian 12+ (butuh Python 3.10 ke atas).

Ganti `user@IP-VPS` dengan akun SSH Anda (harus bisa `sudo`).

## 1. Siapkan server

Di VPS:

```bash
sudo apt update
sudo apt install -y python3 python3-venv rsync
sudo timedatectl set-timezone Asia/Jakarta     # jadwal mengikuti jam server
sudo useradd --system --home-dir /opt/talentalab --shell /usr/sbin/nologin talentalab
```

## 2. Salin proyek

Laptop juga butuh `rsync` (di Arch Linux: `sudo pacman -S rsync`).

**Matikan dulu `dashboard.py` di laptop.** Dua penjadwal yang aktif bisa mengirim email ganda.

Di laptop, dari folder proyek (pemasangan pertama, `.env` dan `data/` ikut disalin):

```bash
rsync -av --exclude '.venv/' --exclude '__pycache__/' --exclude '/scratch/' \
  --exclude '/runtime/*' ./ user@IP-VPS:talentalab-upload/
```

Hitungan kuota harian diambil dari data penerima (file di `data/`, atau API), jadi tidak perlu
disalin terpisah. Status API yang tertunda ada di `runtime/`: kalau ada file
`runtime/pending_patch.json` di laptop, salin juga ke `/opt/talentalab/runtime/`.

Di VPS:

```bash
sudo mkdir -p /opt/talentalab
sudo rsync -a ~/talentalab-upload/ /opt/talentalab/
rm -rf ~/talentalab-upload                      # berisi .env, jangan ditinggal
sudo mkdir -p /opt/talentalab/runtime
sudo python3 -m venv /opt/talentalab/.venv
sudo /opt/talentalab/.venv/bin/pip install -r /opt/talentalab/requirements.txt
sudo chown -R talentalab:talentalab /opt/talentalab
sudo chmod 600 /opt/talentalab/.env
```

Seluruh folder dimiliki user `talentalab` karena halaman Pengaturan menulis `.env`, dan template
serta jadwal ditulis ke `data/`.

## 3. Periksa `.env` di VPS

```bash
sudo nano /opt/talentalab/.env
```

| Variabel | Isi |
|---|---|
| `DASHBOARD_HOST` | `127.0.0.1` (jangan `0.0.0.0` kecuali benar-benar perlu) |
| `DASHBOARD_PASSWORD` | Password kuat, terutama kalau diakses lebih dari satu orang |
| `API_BASE_URL` | Alamat API yang bisa dijangkau **dari VPS**. `localhost` berarti VPS itu sendiri |
| `DATA_FILE` dll. | Jangan memakai path laptop (`/home/...`); pakai path relatif seperti `data/...` |

## 4. Uji sebelum dijadikan layanan

Dry-run tidak mengirim email:

```bash
cd /opt/talentalab
sudo -u talentalab .venv/bin/python bulk_email_talentalab.py --dry-run --batas 3 --jeda-min 0 --jeda-max 0
```

Pastikan port SMTP tidak diblokir penyedia VPS (sesuaikan server dan port):

```bash
python3 -c "import socket; socket.create_connection(('smtp.gmail.com', 587), 10); print('port terbuka')"
```

## 5. Pasang layanan

```bash
sudo cp /opt/talentalab/deploy/talentalab-bulk.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now talentalab-bulk
systemctl status talentalab-bulk
```

Statusnya harus `active (running)`. Layanan otomatis hidup lagi setelah VPS reboot.

**Jadwal yang aktif langsung berjalan** begitu layanan hidup, dan jadwal mengirim email sungguhan.

## 6. Buka dashboard

Dashboard hanya mendengarkan di `127.0.0.1` milik VPS. Pilih salah satu:

**SSH tunnel (tanpa pasang apa pun).** Di laptop:

```bash
ssh -N -L 5000:127.0.0.1:5000 user@IP-VPS
```

Biarkan terbuka, lalu buka <http://127.0.0.1:5000>. Menutup tunnel tidak menghentikan jadwal.

**Tailscale (kalau sering dibuka, termasuk dari HP).** Pasang Tailscale di VPS dan perangkat Anda
([panduan](https://tailscale.com/download)), lalu di VPS:

```bash
sudo tailscale up
sudo tailscale serve --bg 5000
```

Perintah kedua menampilkan alamat `https://...ts.net` yang hanya bisa dibuka dari perangkat di
jaringan Tailscale Anda. Isi `DASHBOARD_PASSWORD` kalau anggota lain ikut di jaringan itu.

Setelah dashboard terbuka: **Pengaturan → Tes Koneksi**, lalu **Kirim Email Tes**.

## Perintah sehari-hari

| Keperluan | Perintah |
|---|---|
| Status | `systemctl status talentalab-bulk` |
| Log layanan | `sudo journalctl -u talentalab-bulk -f` |
| Log pengiriman | `sudo tail -f /opt/talentalab/runtime/kirim.log` |
| Restart (setelah edit `.env`) | `sudo systemctl restart talentalab-bulk` |
| Matikan | `sudo systemctl stop talentalab-bulk` |

**Jangan restart atau stop saat pengiriman berjalan**, karena proses pengirim ikut dihentikan.
Klik **Stop** di halaman Operasional dulu dan tunggu sampai selesai.

## Update aplikasi

`.env`, `data/`, dan `runtime/` di server **tidak boleh** tertimpa file laptop.

Di laptop:

```bash
rsync -av --exclude '.venv/' --exclude '__pycache__/' --exclude '/scratch/' \
  --exclude '/runtime/' --exclude '/data/' --exclude '/.env' \
  ./ user@IP-VPS:talentalab-upload/
```

Di VPS (saat tidak ada pengiriman):

```bash
sudo rsync -a --chown=talentalab:talentalab ~/talentalab-upload/ /opt/talentalab/
rm -rf ~/talentalab-upload
sudo /opt/talentalab/.venv/bin/pip install -r /opt/talentalab/requirements.txt
sudo systemctl restart talentalab-bulk
```

## Backup

```bash
sudo tar czf ~/talentalab-backup-$(date +%F).tar.gz -C /opt/talentalab .env data runtime
sudo chmod 600 ~/talentalab-backup-*.tar.gz     # berisi password
```

Salin hasilnya ke luar VPS secara berkala.

## Kalau bermasalah

| Gejala | Periksa |
|---|---|
| Status `failed` | `sudo journalctl -u talentalab-bulk -n 50` |
| Jadwal jalan di jam yang salah | `timedatectl` (zona waktu), lalu restart layanan |
| `Permission denied` | `sudo chown -R talentalab:talentalab /opt/talentalab` |
| Gagal login SMTP | Halaman Pengaturan → Tes Koneksi; Gmail wajib App Password |
