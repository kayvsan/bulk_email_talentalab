

---

## 1. Warna Utama Brand

| Peran | Hex | Penggunaan |
| :--- | :--- | :--- |
| **Brand Lime** | `#C8FF2E` | Tombol utama (*primary CTA*), aksen aktif, sorotan utama |
| **Text on Lime** | `#0A0D0B` | Teks di atas tombol atau kartu berlatar `#C8FF2E` |
| **Dark Canvas** | `#0A0D0B` | Latar belakang utama Dark Mode (dashboard & email) |
| **Light Canvas (Dashboard)** | `#F4F6F2` | Latar belakang utama Light Mode dashboard |
| **Light Canvas (Email)** | `#FFFFFF` | Latar belakang utama Light Mode email |
| **Accent Text (Light — Dashboard)** | `#4D7A00` | Teks aksen terbaca di atas latar terang dashboard |
| **Accent Text (Light — Email)** | `#4D6B00` | Teks aksen terbaca di atas latar terang email |

> **Catatan Kontras:** Warna `#C8FF2E` tidak memiliki kontras yang cukup untuk teks di atas latar putih/terang, sehingga pada Light Mode warna teks aksen dialihkan ke hijau zaitun tua (`#4D7A00` / `#4D6B00`), sementara `#C8FF2E` tetap digunakan sebagai latar tombol/sorotan dengan teks gelap `#0A0D0B`.

---

## 2. Palet Dashboard Web

Sumber: `talentalab/web/static/dashboard.css` (`:root, [data-theme="dark"]` dan `[data-theme="light"]`).

### 2.1 Surface & Border

| Token CSS | Dark Mode | Light Mode | Fungsi |
| :--- | :--- | :--- | :--- |
| `--bg` | `#0A0D0B` | `#F4F6F2` | Latar belakang halaman & input |
| `--sidebar-bg` | `#141815` | `#FFFFFF` | Latar belakang sidebar |
| `--card` | `#141815` | `#FFFFFF` | Latar belakang kartu, modal, & menu dropdown |
| `--line` | `#252B26` | `#E1E6DE` | Garis pemisah & border utama |
| `--line-light` | `#2F3630` | `#D3DACF` | Garis pemisah sekunder / sedikit lebih tegas |
| `--topbar-bg` | `rgba(10, 13, 11, 0.88)` | `rgba(244, 246, 242, 0.88)` | Latar topbar transparan |
| `--btn-bg` | `#151916` | `#FFFFFF` | Latar tombol sekunder |
| `--avatar-bg` | `#1C241E` | `#EEF3E6` | Latar ikon/avatar |
| `--log-bg` | `#050706` | `#FAFBF9` | Latar area log terminal |

### 2.2 Tipografi

| Token CSS | Dark Mode | Light Mode | Fungsi |
| :--- | :--- | :--- | :--- |
| `--heading` | `#FFFFFF` | `#0A0D0B` | Judul, teks utama tebal, nilai input |
| `--text` | `#C3CBC5` | `#3A423C` | Teks isi standar |
| `--muted` | `#7C857E` | `#6B746D` | Label, placeholder, keterangan sekunder |

### 2.3 Brand & Aksen

| Token CSS | Dark Mode | Light Mode | Fungsi |
| :--- | :--- | :--- | :--- |
| `--lime` | `#C8FF2E` | `#C8FF2E` | Warna aksen utama (tombol primary, highlight) |
| `--on-lime` | `#0A0D0B` | `#0A0D0B` | Teks di atas latar `--lime` |
| `--accent-text` | `#C8FF2E` | `#4D7A00` | Teks aksen, tautan, indikator aktif |
| `--lime-glow` | `rgba(200, 255, 46, 0.25)` | `rgba(120, 170, 0, 0.25)` | Efek *glow* / fokus pada elemen aksen |

### 2.4 Status & Semantik

| Token CSS | Dark Mode | Light Mode | Fungsi |
| :--- | :--- | :--- | :--- |
| `--red` | `#FF6B5E` | `#C9372C` | Status gagal / error |
| `--amber` | `#FFC24B` | `#9A6700` | Status peringatan / pending |
| `--blue` | `#7CC4FF` | `#1F6FB2` | Status informasi / simulasi |
| `--ok-bg` | `#141A0F` | `#F3FADF` | Latar notifikasi/badge sukses |
| `--ok-line` | `#3A4A1A` | `#CFE5A0` | Border notifikasi/badge sukses |
| `--ok-text` | `#E4F7B0` | `#2F4A00` | Teks notifikasi/badge sukses |
| `--warn-bg` | `#1C180D` | `#FFF8E6` | Latar notifikasi/badge peringatan |
| `--warn-line` | `#5A4A1A` | `#E8D29A` | Border notifikasi/badge peringatan |
| `--err-bg` | `#1C0F0E` | `#FDF0EE` | Latar notifikasi/badge error |
| `--err-line` | `#5A2420` | `#F2C2BD` | Border notifikasi/badge error |
| `--info-line` | `#23405A` | `#B8D6F0` | Border notifikasi/badge info |

### 2.5 Interaksi & Overlay

| Token CSS | Dark Mode | Light Mode | Fungsi |
| :--- | :--- | :--- | :--- |
| `--hover-soft` | `rgba(255, 255, 255, 0.02)` | `rgba(10, 13, 11, 0.03)` | Hover halus (baris tabel, item ringan) |
| `--hover-strong` | `rgba(255, 255, 255, 0.08)` | `rgba(10, 13, 11, 0.06)` | Hover tegas (tombol, navigasi) |
| `--overlay` | `rgba(0, 0, 0, 0.65)` | `rgba(10, 13, 11, 0.35)` | Latar overlay / backdrop |

### 2.6 Heatmap Kalender

| Level | Dark Mode (Latar / Border) | Light Mode (Latar / Border) |
| :--- | :--- | :--- |
| **Level 1** (`lvl-1`) | `rgba(200, 255, 46, 0.12)` / `rgba(200, 255, 46, 0.30)` | `rgba(101, 163, 13, 0.09)` / `rgba(101, 163, 13, 0.24)` |
| **Level 2** (`lvl-2`) | `rgba(200, 255, 46, 0.24)` / `rgba(200, 255, 46, 0.45)` | `rgba(101, 163, 13, 0.17)` / `rgba(101, 163, 13, 0.36)` |
| **Level 3** (`lvl-3`) | `rgba(200, 255, 46, 0.42)` / `rgba(200, 255, 46, 0.65)` | `rgba(101, 163, 13, 0.26)` / `rgba(101, 163, 13, 0.50)` |
| **Level 4** (`lvl-4`) | `rgba(200, 255, 46, 0.68)` / `#C8FF2E` (`--lime`) | `rgba(101, 163, 13, 0.36)` / `#4D7A00` (`--accent-text`) |

---

## 3. Palet Template Email

Sumber: `talentalab/themes.py`.

### 3.1 Tema Bawaan (`dark` & `light`)

| Kunci Tema | Dark | Light | Fungsi |
| :--- | :--- | :--- | :--- |
| `latar` | `#0A0D0B` | `#FFFFFF` | Latar utama email |
| `teks` | `#FFFFFF` | `#0A0D0B` | Judul & teks utama |
| `isi` | `#C3CBC5` | `#3F4742` | Teks paragraf / isi |
| `redup` | `#7C857E` | `#5F6861` | Teks catatan / footer |
| `garis` | `#252B26` | `#DDE2DC` | Garis pemisah |
| `badge_latar` | `#141A0F` | `#F2FAD9` | Latar badge |
| `badge_garis` | `#3A4A1A` | `#C9DD8A` | Border badge |
| `badge_teks` | `#E4F7B0` | `#2F4200` | Teks badge |
| `aksen` | `#C8FF2E` | `#4D6B00` | Teks aksen / label sorotan |
| `aksen_latar` | `#C8FF2E` | `#C8FF2E` | Latar tombol utama & kartu sorotan |
| `di_aksen` | `#0A0D0B` | `#0A0D0B` | Judul/teks di atas `aksen_latar` |
| `di_aksen_isi` | `#1F2A0A` | `#1F2A0A` | Teks isi di atas `aksen_latar` |
| `kartu` *(latar / garis)* | `#141815` / `#252B26` | `#F5F7F4` / `#DDE2DC` | Latar & border kartu fitur |
| `kartu_teks` | `#FFFFFF` | `#0A0D0B` | Judul di dalam kartu |
| `kartu_isi` | `#C3CBC5` | `#3F4742` | Isi di dalam kartu |
| `kartu_label` | `#C8FF2E` | `#4D6B00` | Label aksen di dalam kartu |
| `tombol2_latar` | `#151916` | `#FFFFFF` | Latar tombol sekunder |
| `tombol2_teks` | `#FFFFFF` | `#0A0D0B` | Teks tombol sekunder |
| `tombol2_garis` | `#2A302B` | `#BFC6BE` | Border tombol sekunder |

### 3.2 Tema Custom (`WARNA_CUSTOM`)

Pengguna dapat mengatur 4 warna dasar dalam format `#RRGGBB`, dengan nilai default:

| Kunci | Label | Default Hex |
| :--- | :--- | :--- |
| `latar` | Latar | `#FFF8EC` |
| `teks` | Teks | `#2B1B5E` |
| `aksen` | Aksen (tombol & sorotan) | `#C2185B` |
| `kartu` | Kartu | `#FFE89A` |

Warna turunan lainnya dihitung otomatis oleh `palet_custom()` di `talentalab/themes.py`:
- **Pencampuran (*mixing*):** `isi` (85% teks + 15% latar), `redup` (70% teks), `garis` (14% teks), `badge_latar` (14% aksen), `badge_garis` (40% aksen), `tombol2_garis` (30% teks).
- **Kontras otomatis (WCAG):** Teks di atas `kartu`, `badge_latar`, dan `aksen` diperiksa rasio kontrasnya (minimal `3.0`); jika kurang kontras, otomatis dialihkan ke `#000000` atau `#FFFFFF` yang paling terbaca.
