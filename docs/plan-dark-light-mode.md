# Plan: Night mode & Light mode untuk Dashboard

> **Catatan:** sejak struktur folder dirapikan, CSS dashboard ada di `talentalab/web/static/dashboard.css`, JS di `talentalab/web/static/dashboard.js`, dan HTML di `talentalab/web/templates/index.html`. Setiap penyebutan `templates/index.html` di bawah berarti ketiga file itu.

## Context
Dashboard (`templates/index.html`) sekarang hanya punya tema gelap. Tujuannya:
- Ada tombol di topbar untuk ganti **Night** (gelap) ↔ **Light** (terang).
- Pilihan diingat (localStorage). Kalau belum pernah memilih, ikut setting OS (`prefers-color-scheme`).
- Tidak ada "kedip" tema yang salah saat halaman dibuka.
- Identitas brand tetap: lime `#C8FF2E` + font Anton/Inter.

Tidak perlu perubahan di `dashboard.py`. Semua perubahan di sisi template/CSS.

## Masalah yang ditemukan di CSS sekarang
Sebagian besar warna sudah pakai variabel (`--bg`, `--card`, `--line`, `--text`, `--muted`, `--lime`), tapi masih ada **warna hardcode** yang akan rusak di light mode:

| Lokasi | Hardcode | Ganti jadi |
|---|---|---|
| `.topbar` background | `rgba(10,13,11,.88)` | `--topbar-bg` |
| `.toggle-btn`, `button` background | `#151916` | `--btn-bg` |
| `.user-avatar` background | `#1C241E` | `--avatar-bg` |
| `.user-card`, `tr:hover td` | `rgba(255,255,255,.02)` | `--hover-soft` |
| hover nav `.icon-circle` | `rgba(255,255,255,.08)` | `--hover-strong` |
| `.warn` | `#5A4A1A` / `#1C180D` | `--warn-line` / `--warn-bg` |
| `#pesan .ok` | `#3A4A1A` / `#141A0F` / `#E4F7B0` | `--ok-line` / `--ok-bg` / `--ok-text` |
| `#pesan .err`, `.tag.gagal` | `#5A2420` / `#1C0F0E` | `--err-line` / `--err-bg` |
| `.tag.simulasi` | `#23405A` | `--info-line` |
| `.log` background | `#050706` | `--log-bg` |
| `.card.hi .k` | `#1F2A0A` | tetap (selalu di atas lime) |
| `.sidebar-backdrop`, shadow mobile | `rgba(0,0,0,.65)` | `--overlay` |

Ada juga 2 masalah penamaan dan kontras:
1. `--white` dipakai sebagai "warna teks judul". Di light mode warnanya harus gelap. Ganti nama jadi `--heading` supaya tidak membingungkan.
2. **Lime sebagai warna teks** (logo "LAB", label nav aktif, `.btn-preview`, link) hampir tidak terbaca di latar putih (kontras ±1.3:1). Perlu variabel baru `--accent-text`: di dark = `#C8FF2E`, di light = hijau gelap `#4D7A00`. Lime sebagai **isi/fill** (tombol primary, kartu "Terkirim", tag terkirim, progress bar) tetap `#C8FF2E` di kedua tema, karena teks di atasnya sudah gelap.

## Desain token

```css
:root, [data-theme="dark"] {
  --bg:#0A0D0B; --sidebar-bg:#141815; --card:#141815; --line:#252B26; --line-light:#2F3630;
  --text:#C3CBC5; --heading:#FFFFFF; --muted:#7C857E;
  --lime:#C8FF2E; --on-lime:#0A0D0B; --accent-text:#C8FF2E; --lime-glow:rgba(200,255,46,.25);
  --red:#FF6B5E; --amber:#FFC24B; --blue:#7CC4FF;
  --topbar-bg:rgba(10,13,11,.88); --btn-bg:#151916; --avatar-bg:#1C241E;
  --hover-soft:rgba(255,255,255,.02); --hover-strong:rgba(255,255,255,.08);
  --warn-line:#5A4A1A; --warn-bg:#1C180D;
  --ok-line:#3A4A1A; --ok-bg:#141A0F; --ok-text:#E4F7B0;
  --err-line:#5A2420; --err-bg:#1C0F0E; --info-line:#23405A;
  --log-bg:#050706; --overlay:rgba(0,0,0,.65);
  color-scheme: dark;
}
[data-theme="light"] {
  --bg:#F4F6F2; --sidebar-bg:#FFFFFF; --card:#FFFFFF; --line:#E1E6DE; --line-light:#D3DACF;
  --text:#3A423C; --heading:#0A0D0B; --muted:#6B746D;
  --lime:#C8FF2E; --on-lime:#0A0D0B; --accent-text:#4D7A00; --lime-glow:rgba(120,170,0,.25);
  --red:#C9372C; --amber:#9A6700; --blue:#1F6FB2;
  --topbar-bg:rgba(244,246,242,.88); --btn-bg:#FFFFFF; --avatar-bg:#EEF3E6;
  --hover-soft:rgba(10,13,11,.03); --hover-strong:rgba(10,13,11,.06);
  --warn-line:#E8D29A; --warn-bg:#FFF8E6;
  --ok-line:#CFE5A0; --ok-bg:#F3FADF; --ok-text:#2F4A00;
  --err-line:#F2C2BD; --err-bg:#FDF0EE; --info-line:#B8D6F0;
  --log-bg:#FAFBF9; --overlay:rgba(10,13,11,.35);
  color-scheme: light;
}
```
`red`, `amber`, dan `blue` di light mode sengaja dibuat lebih gelap supaya teks status tetap terbaca (target kontras ≥ 4.5:1 di atas putih).

## Langkah implementasi (semua di `templates/index.html`)

1. **Token:** ganti blok `:root` dengan dua blok token di atas.
2. **Bersihkan hardcode:** ganti semua warna di tabel atas dengan variabel.
   - `color: var(--white)` → `var(--heading)`.
   - `color: var(--bg)` yang berada di atas lime (tombol primary, `.card.hi .v`, `.tag.terkirim`, ikon nav aktif) → `var(--on-lime)`.
   - Lime sebagai teks (`.logo span`, `.brand-mini`, `.nav-item.active .nav-label`, `.btn-preview`, `.user-avatar`, `.status-pulse-wrap`, `.toggle-btn:hover`, `a`) → `var(--accent-text)`.
3. **Anti-kedip:** sisipkan script kecil di `<head>`, sebelum `<style>`:
   ```html
   <script>
     (function () {
       var t = localStorage.getItem('tl-theme') ||
               (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark');
       document.documentElement.dataset.theme = t;
     })();
   </script>
   ```
4. **Tombol toggle di `.topbar-actions`,** sebelum tombol "Lihat Preview Email":
   - Pakai style yang sama dengan `.toggle-btn`.
   - Berisi dua ikon SVG: bulan (tampil di light → "ganti ke night") dan matahari (tampil di dark → "ganti ke light"). Ikon dipilih lewat CSS `[data-theme=...] .icon-sun/.icon-moon {display:none}`, jadi tidak perlu JS untuk ikon.
   - `aria-label` dan `title` diperbarui ("Mode terang" / "Mode gelap").
5. **JS toggle** di blok `<script>` bawah:
   ```js
   function toggleTheme() {
     const next = document.documentElement.dataset.theme === 'light' ? 'dark' : 'light';
     document.documentElement.dataset.theme = next;
     localStorage.setItem('tl-theme', next);
   }
   ```
   Opsional: dengarkan `matchMedia(...).addEventListener('change')`. Tema ikut OS hanya kalau user belum pernah memilih manual (tidak ada `tl-theme` di localStorage).
6. **Transisi halus:** tambahkan `transition: background-color .2s, border-color .2s, color .2s` pada `body`, `.sidebar`, `.card`, `.topbar`, `.tablewrap`, dan `.log`. Jangan pakai `*`, supaya polling HTMX tiap 3 detik tidak memicu animasi terus.
7. **Partial HTMX** (`_stats.html`, `_tabel.html`, `_log.html`, `_pesan.html`): sudah memakai class dan `var(--muted)`, jadi otomatis ikut tema. Cukup cek tidak ada warna hardcode. `_stats.html` punya `style="color:var(--muted)"`, aman.
8. **Kurva sidebar aktif** (`.nav-item.active::before/::after`) sudah memakai `var(--bg)`, jadi otomatis benar di kedua tema.

## Di luar scope
- `/preview` (tampilan email) **tetap gelap**, karena itu desain email asli yang diterima penerima.
- Tidak ada perubahan backend dan tidak menyimpan preferensi tema di server.

## Verifikasi
1. `python dashboard.py`, lalu buka http://127.0.0.1:5000.
2. Klik toggle. Semua area (sidebar, topbar, kartu, tabel, log, pesan, warning) harus berganti tema. Tidak boleh ada blok yang tetap hitam atau teks yang tak terbaca.
3. Reload halaman. Tema yang dipilih harus tetap, tanpa kedip tema lain di awal.
4. Hapus `tl-theme` di DevTools → Application → Local Storage, lalu ganti tema OS. Dashboard harus mengikuti OS.
5. Cek kontras di light mode: logo "LAB", nav aktif, tag Gagal/Duplikat/Simulasi, dan pesan ok/err harus terbaca jelas. Bisa pakai DevTools → Inspect → Contrast, target ≥ 4.5:1.
6. Tunggu ±10 detik sambil HTMX polling. Tema tidak boleh reset dan tidak ada animasi berkedip.
7. Cek layar ≤ 900px: sidebar mobile, backdrop, dan tombol toggle tetap benar di kedua tema.
