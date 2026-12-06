"""Route dashboard. Halaman utama + partial HTMX yang di-polling tiap beberapa detik."""

import calendar
import hmac
import json
import re
from datetime import date, datetime
from html import escape
from urllib.parse import urlparse

from flask import Flask, Response, make_response, redirect, render_template, request

from .. import api_client, config, content, csv_import, excel, pengaturan, pustaka, scheduler, wilayah
from ..themes import LABEL_WARNA, TEMA, WARNA_CUSTOM, palet
from ..email_builder import ConfigError, reload_templates, render_html
from .runner import Runner, tail_log


NAMA_BULAN = ("Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
              "Agustus", "September", "Oktober", "November", "Desember")


def _baca_bulan(teks: str, hari_ini: date) -> tuple[int, int]:
    """'YYYY-MM' -> (tahun, bulan). Nilai tidak valid memakai bulan berjalan."""
    m = re.fullmatch(r"(20\d\d)-(0[1-9]|1[0-2])", teks or "")
    return (int(m[1]), int(m[2])) if m else (hari_ini.year, hari_ini.month)


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["TEMPLATES_AUTO_RELOAD"] = True
    runner = Runner()
    app.extensions["runner"] = runner

    @app.before_request
    def keamanan_dashboard():
        # 1. HTTP Basic Auth (aktif jika DASHBOARD_PASSWORD diisi di .env)
        if config.DASHBOARD_PASSWORD:
            auth = request.authorization
            user_ok = auth is not None and hmac.compare_digest(auth.username or "", config.DASHBOARD_USER)
            pass_ok = auth is not None and hmac.compare_digest(auth.password or "", config.DASHBOARD_PASSWORD)
            if not (user_ok and pass_ok):
                return Response(
                    "Login diperlukan.",
                    401,
                    {"WWW-Authenticate": 'Basic realm="TalentaLab Dashboard"'},
                )

        # 2. Proteksi CSRF untuk semua request mutasi (POST/PUT/PATCH/DELETE)
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if request.headers.get("HX-Request") != "true":
                return Response("Forbidden: header HX-Request diperlukan (proteksi CSRF).", 403)
            origin = request.headers.get("Origin")
            if origin and urlparse(origin).netloc != request.host:
                return Response("Forbidden: Origin tidak cocok (proteksi CSRF).", 403)
            referer = request.headers.get("Referer")
            if not origin and referer and urlparse(referer).netloc != request.host:
                return Response("Forbidden: Referer tidak cocok (proteksi CSRF).", 403)

    def pesan(teks, ok=True):
        """Pesan hasil aksi + trigger 'refresh' supaya semua panel langsung diperbarui."""
        resp = make_response(render_template("partials/pesan.html", teks=teks, ok=ok))
        resp.headers["HX-Trigger"] = "refresh"
        return resp

    def sumber_label():
        if config.DATA_SOURCE == "api":
            host = config.API_BASE_URL.replace("https://", "").replace("http://", "")
            return f"API: {host}"
        return config.DATA_FILE.name

    def page(tpl, active, **extra):
        label = sumber_label()
        return render_template(
            tpl,
            active=active,
            data_source=config.DATA_SOURCE,
            data_file=label,
            excel=label,
            smtp_user=config.SMTP_USER,
            website=config.WEBSITE_URL,
            **extra,
        )

    def request_template():
        """ID template dari query/form; nilai yang formatnya salah dianggap Utama (hanya untuk tampilan)."""
        tid = request.values.get("template", "")
        try:
            pustaka.path_template(tid)
        except ConfigError:
            return ""
        return tid

    def opsi_filter_api():
        if config.DATA_SOURCE != "api":
            return [], [], []
        rows, _ = excel.baca_penerima()
        prov = sorted({r["provinsi"] for r in rows if r.get("provinsi")})
        kota = sorted({r["kota"] for r in rows if r.get("kota")})
        sumber = sorted({r["sumber"] for r in rows if r.get("sumber")})
        return prov, kota, sumber

    @app.get("/")
    def index():
        return page("index.html", "overview")

    @app.get("/operasional")
    def operasional():
        prov, kota, sumber = opsi_filter_api()
        return render_template(
            "operasional.html",
            active="operasional",
            data_source=config.DATA_SOURCE,
            data_file=sumber_label(),
            excel=sumber_label(),
            smtp_user=config.SMTP_USER,
            website=config.WEBSITE_URL,
            opsi_provinsi=prov,
            opsi_kota=kota,
            opsi_sumber=sumber,
            daftar_template=pustaka.daftar(),
        )

    @app.get("/partials/operasional")
    def partial_operasional():
        rows, error = excel.baca_penerima()
        return render_template(
            "partials/operasional_panel.html",
            c=excel.ringkasan(rows),
            jalan=runner.berjalan(),
            mode=runner.mode,
            mulai=runner.mulai,
            stop_diminta=runner.stop_diminta,
            excel_terbuka=excel.excel_sedang_dibuka(),
            error=error,
            maks=config.MAKS_PER_HARI,
            data_source=config.DATA_SOURCE,
            nama_template=pustaka.nama_template(request_template()),
        )

    @app.get("/partials/antrean")
    def partial_antrean():
        """Tabel ringkas di tab Operasional: antrean, perlu tindakan, dan terakhir terkirim."""
        tab = request.args.get("tab", "antrean")
        if tab not in ("antrean", "tindakan", "terkirim"):
            tab = "antrean"
        rows, error = excel.baca_penerima()
        api = config.DATA_SOURCE == "api"

        # Filter target hanya berlaku di mode API, sama seperti saat mengirim.
        if api:
            for key in ("provinsi", "kota", "sumber"):
                nilai = request.args.get(key, "").strip().lower()
                if nilai:
                    rows = [r for r in rows if r.get(key, "").lower() == nilai]

        if tab == "tindakan":
            rows = [r for r in rows if excel.kategori(r["status"]) in ("gagal", "pending")]
        elif tab == "terkirim":
            rows = [r for r in rows if excel.kategori(r["status"]) == "terkirim"]
            rows.sort(key=lambda r: r.get("waktu") or "", reverse=True)
        elif api:
            target = {s.strip().lower() for s in (config.API_FILTER_STATUS or "new").split(",") if s.strip()}
            rows = [r for r in rows if "@" in r["email"] and r["status"].strip().lower() in target]
        else:
            rows = [r for r in rows
                    if "@" in r["email"] and excel.kategori(r["status"]) in ("belum", "gagal", "simulasi")]

        batas = 20
        return render_template(
            "partials/antrean.html",
            rows=rows[:batas],
            total=len(rows),
            tab=tab,
            kategori=excel.kategori,
            error=error,
            data_source=config.DATA_SOURCE,
            jalan=runner.berjalan(),
        )

    @app.get("/penerima")
    def penerima():
        return page("penerima.html", "penerima", wilayah=wilayah.daftar())

    @app.get("/jadwal")
    def jadwal_page():
        prov, kota, sumber = opsi_filter_api()
        # Kota yang benar-benar ada di data, per provinsi (untuk dropdown filter)
        kota_per_provinsi = {}
        if config.DATA_SOURCE == "api":
            for r in excel.baca_penerima()[0]:
                if r.get("provinsi") and r.get("kota"):
                    kota_per_provinsi.setdefault(r["provinsi"], set()).add(r["kota"])
        return render_template(
            "jadwal.html",
            active="jadwal",
            data_source=config.DATA_SOURCE,
            data_file=sumber_label(),
            excel=sumber_label(),
            smtp_user=config.SMTP_USER,
            website=config.WEBSITE_URL,
            opsi_provinsi=prov,
            opsi_kota=kota,
            opsi_sumber=sumber,
            kota_per_provinsi={p: sorted(k) for p, k in kota_per_provinsi.items()},
            maks_per_hari=config.MAKS_PER_HARI,
            jeda_min_default=max(5, config.JEDA_MIN),
            jeda_max_default=max(5, config.JEDA_MAX),
            daftar_template=pustaka.daftar(),
        )

    @app.get("/partials/jadwal")
    def partial_jadwal():
        error = None
        try:
            items = scheduler.muat()
        except ConfigError as e:
            items = []
            error = str(e)

        sekarang = datetime.now()
        rows = []
        for it in items:
            nxt = scheduler.jalan_berikutnya(it, sekarang)
            if nxt is None:
                berikutnya_teks = "Nonaktif"
            elif nxt.date() == sekarang.date():
                berikutnya_teks = f"Hari ini, {nxt:%H:%M}"
            else:
                berikutnya_teks = f"{scheduler.NAMA_HARI[nxt.weekday()]}, {nxt:%d/%m %H:%M}"
            avg_jeda = (int(it.get("jeda_min", 10)) + int(it.get("jeda_max", 60))) / 2
            durasi_menit = max(1, round(int(it.get("jumlah", 1)) * avg_jeda / 60))
            rows.append({
                **it,
                "hari_teks": scheduler.format_hari(it.get("hari") or []),
                "berikutnya_teks": berikutnya_teks,
                "durasi_menit": durasi_menit,
                "template_nama": pustaka.nama_template(it.get("template", "")),
            })

        return render_template(
            "partials/jadwal_tabel.html",
            rows=rows,
            beban=scheduler.beban_per_hari(items),
            maks_per_hari=config.MAKS_PER_HARI,
            data_source=config.DATA_SOURCE,
            jadwal_berjalan=runner.jadwal if runner.berjalan() else None,
            error=error,
        )

    @app.post("/jadwal")
    def simpan_jadwal_route():
        hari_list = request.form.getlist("hari")
        data = {
            "id": request.form.get("id", ""),
            "nama": request.form.get("nama", ""),
            "aktif": request.form.get("aktif", "true"),
            "jam": request.form.get("jam", ""),
            "hari": hari_list,
            "jumlah": request.form.get("jumlah", ""),
            "jeda_min": request.form.get("jeda_min", ""),
            "jeda_max": request.form.get("jeda_max", ""),
            "provinsi": request.form.get("provinsi", ""),
            "kota": request.form.get("kota", ""),
            "sumber": request.form.get("sumber", ""),
            "template": request.form.get("template", ""),
        }
        try:
            pustaka.pastikan_ada(data["template"].strip())
            saved = scheduler.simpan_jadwal(data)
        except ConfigError as e:
            return pesan(str(e), ok=False)
        aksi = "diperbarui" if data["id"].strip() else "ditambahkan"
        return pesan(f'Jadwal "{saved["nama"]}" berhasil {aksi}.', ok=True)

    @app.post("/jadwal/<jadwal_id>/hapus")
    def hapus_jadwal_route(jadwal_id):
        try:
            scheduler.hapus(jadwal_id)
        except ConfigError as e:
            return pesan(str(e), ok=False)
        return pesan("Jadwal berhasil dihapus.", ok=True)

    @app.post("/jadwal/<jadwal_id>/aktif")
    def toggle_jadwal_route(jadwal_id):
        val = (request.form.get("aktif") or request.args.get("aktif") or "").strip().lower()
        aktif = val in ("true", "1", "yes", "on")
        try:
            updated = scheduler.set_aktif(jadwal_id, aktif)
        except ConfigError as e:
            return pesan(str(e), ok=False)
        status_teks = "diaktifkan" if updated["aktif"] else "dinonaktifkan"
        return pesan(f'Jadwal "{updated["nama"]}" {status_teks}.', ok=True)

    @app.get("/konten")
    def konten():
        error = None
        tid = request_template()
        if tid and not pustaka.path_template(tid).exists():
            return redirect("/konten")
        try:
            doc = pustaka.muat(tid)
        except ConfigError as e:
            # Halaman tetap terbuka supaya file rusak bisa di-reset dari sini
            error = str(e)
            doc = content.default_konten()

        return render_template(
            "konten.html",
            active="konten",
            data_source=config.DATA_SOURCE,
            data_file=sumber_label(),
            excel=sumber_label(),
            smtp_user=config.SMTP_USER,
            website=config.WEBSITE_URL,
            doc=doc,
            tema_map=dict(TEMA, custom=palet("custom", doc["warna"])),
            label_warna=LABEL_WARNA,
            jenis_map=content.JENIS,
            contoh_map={k: content.contoh_bagian(k) for k in content.JENIS},
            maks_bagian=content.MAKS_BAGIAN,
            max_subject=content.MAX_SUBJECT,
            max_footer=content.MAX_FOOTER,
            is_custom=config.CONTENT_FILE.exists(),
            template_id=tid,
            template_nama=pustaka.nama_template(tid),
            daftar_template=pustaka.daftar(),
            max_nama=pustaka.MAX_NAMA,
            error=error,
        )

    @app.post("/konten")
    def simpan_konten():
        if runner.berjalan():
            return pesan("Tidak dapat mengubah konten saat pengiriman sedang berjalan.", ok=False)
        raw_data = request.form.get("data", "")
        try:
            payload = json.loads(raw_data)
        except Exception:
            return pesan("Format data konten tidak valid (harus JSON).", ok=False)
        try:
            tid = request.args.get("template", "")
            pustaka.simpan(tid, payload)
            reload_templates()
            resp = pesan(f'Template "{pustaka.nama_template(tid)}" berhasil disimpan.', ok=True)
            resp.headers["HX-Trigger"] = "kontenUpdated"
            return resp
        except ConfigError as e:
            return pesan(str(e), ok=False)

    @app.post("/konten/template")
    def buat_template():
        try:
            payload = json.loads(request.form.get("data", ""))
        except Exception:
            return pesan("Format data konten tidak valid (harus JSON).", ok=False)
        try:
            tid = pustaka.buat(request.form.get("nama", ""), payload)
        except ConfigError as e:
            return pesan(str(e), ok=False)
        resp = pesan("Template baru disimpan.", ok=True)
        resp.headers["HX-Redirect"] = f"/konten?template={tid}"
        return resp

    @app.post("/konten/template/<tid>/hapus")
    def hapus_template(tid):
        if runner.berjalan():
            return pesan("Tidak dapat menghapus template saat pengiriman sedang berjalan.", ok=False)
        try:
            pemakai = [j.get("nama", "") for j in scheduler.muat() if j.get("template") == tid]
            if pemakai:
                return pesan(f"Template masih dipakai jadwal: {', '.join(pemakai)}. Ganti template jadwal itu dulu.", ok=False)
            pustaka.hapus(tid)
        except ConfigError as e:
            return pesan(str(e), ok=False)
        resp = pesan("Template dihapus.", ok=True)
        resp.headers["HX-Redirect"] = "/konten"
        return resp

    @app.post("/konten/reset")
    def reset_konten():
        if runner.berjalan():
            return pesan("Tidak dapat mereset konten saat pengiriman sedang berjalan.", ok=False)
        try:
            content.reset()
            reload_templates()
            resp = pesan("Konten email dikembalikan ke default.", ok=True)
            resp.headers["HX-Refresh"] = "true"
            return resp
        except ConfigError as e:
            return pesan(str(e), ok=False)

    @app.get("/partials/engine-mini")
    def partial_engine_mini():
        return render_template(
            "partials/engine_mini.html",
            jalan=runner.berjalan(),
            mode=runner.mode,
        )

    @app.get("/partials/stats")
    def partial_stats():
        rows, error = excel.baca_penerima()
        return render_template(
            "partials/stats.html", c=excel.ringkasan(rows), jalan=runner.berjalan(),
            mode=runner.mode, mulai=runner.mulai, stop_diminta=runner.stop_diminta,
            excel_terbuka=excel.excel_sedang_dibuka(), error=error, maks=config.MAKS_PER_HARI,
            data_source=config.DATA_SOURCE,
        )

    @app.get("/partials/kalender")
    def partial_kalender():
        hari_ini = date.today()
        tahun, bulan = _baca_bulan(request.args.get("bulan", ""), hari_ini)
        rows, error = excel.baca_penerima()
        hitung = excel.terkirim_per_tanggal(rows)

        awalan = f"{tahun:04d}-{bulan:02d}"
        minggu = [
            [
                {"hari": d, "jumlah": hitung.get(f"{awalan}-{d:02d}", 0),
                 "hari_ini": date(tahun, bulan, d) == hari_ini} if d else None
                for d in baris
            ]
            for baris in calendar.Calendar().monthdayscalendar(tahun, bulan)
        ]

        def geser(n):
            t, b = divmod(tahun * 12 + bulan - 1 + n, 12)
            return f"{t:04d}-{b + 1:02d}"

        return render_template(
            "partials/kalender.html",
            judul=f"{NAMA_BULAN[bulan - 1]} {tahun}",
            bulan=awalan,
            sebelumnya=geser(-1),
            berikutnya=geser(1),
            # Tanpa parameter, kartu mengikuti bulan berjalan saat tanggal berganti bulan
            bulan_ini=(tahun, bulan) == (hari_ini.year, hari_ini.month),
            minggu=minggu,
            total=sum(h["jumlah"] for baris in minggu for h in baris if h),
            error=error,
        )

    @app.get("/partials/tabel")
    def partial_tabel():
        filt = request.args.get("status", "semua")
        q = request.args.get("q", "").strip().lower()
        rows, error = excel.baca_penerima()
        if filt != "semua":
            rows = [r for r in rows if excel.kategori(r["status"]) == filt]
        if q:
            rows = [
                r for r in rows
                if q in r["email"].lower()
                or q in r["nama"].lower()
                or q in r.get("nama_ssb", "").lower()
                or q in r.get("kota", "").lower()
                or q in r.get("provinsi", "").lower()
                or q in r.get("sumber", "").lower()
                or q in r.get("wa", "").lower()
            ]
        return render_template(
            "partials/tabel.html",
            rows=rows,
            kategori=excel.kategori,
            error=error,
            data_source=config.DATA_SOURCE,
            jalan=runner.berjalan(),
        )

    @app.post("/refresh-api")
    def refresh_api():
        excel.hapus_cache_api()
        rows, error = excel.baca_penerima(force_refresh=True)
        if error:
            return pesan(error, ok=False)
        return pesan(f"Data API diperbarui ({len(rows)} SSB).", ok=True)

    @app.post("/api/reset-status")
    def api_reset_status():
        if config.DATA_SOURCE != "api":
            return pesan("Fitur reset status hanya tersedia untuk mode API.", ok=False)
        if runner.berjalan():
            return pesan("Hentikan pengiriman terlebih dahulu sebelum reset status.", ok=False)
        target = (request.form.get("status") or request.args.get("status") or "").strip().lower()
        if target not in ("fail", "pending"):
            return pesan("Hanya status 'fail' atau 'pending' yang bisa di-reset ke 'new'.", ok=False)
        try:
            items = api_client.list_ssb(status=target)
        except api_client.ApiError as e:
            return pesan(str(e), ok=False)
        if not items:
            return pesan(f"Tidak ada SSB dengan status '{target}'.", ok=True)

        sukses = gagal = 0
        for it in items:
            sid = it.get("id")
            if not sid:
                continue
            try:
                api_client.update_status(sid, "new")
                sukses += 1
            except Exception:
                gagal += 1
        excel.hapus_cache_api()
        if gagal:
            return pesan(f"{sukses} SSB '{target}' di-reset ke 'new', {gagal} gagal.", ok=False)
        return pesan(f"{sukses} SSB berstatus '{target}' berhasil dikembalikan ke 'new'.", ok=True)

    @app.post("/api/ssb")
    def api_create_ssb():
        if config.DATA_SOURCE != "api":
            return pesan("Tambah SSB hanya tersedia untuk mode API.", ok=False)
        payload = {
            "nama_ssb": request.form.get("nama_ssb", ""),
            "kota_kab": request.form.get("kota_kab", ""),
            "provinsi": request.form.get("provinsi", ""),
            "email": request.form.get("email", ""),
            "nama_pemilik": request.form.get("nama_pemilik", ""),
            "nama_pelatih": request.form.get("nama_pelatih", ""),
            "wa": request.form.get("wa", ""),
            "sumber_data": request.form.get("sumber_data", ""),
        }
        try:
            payload["provinsi"], payload["kota_kab"] = wilayah.normalisasi(payload["provinsi"], payload["kota_kab"])
            created = api_client.create_ssb(payload)
        except (ValueError, api_client.ApiError) as e:
            return pesan(str(e), ok=False)
        excel.hapus_cache_api()
        nama = created.get("nama_ssb") or payload["nama_ssb"]
        return pesan(f"SSB '{nama}' berhasil ditambahkan.", ok=True)

    @app.get("/api/ssb/format.csv")
    def api_format_csv():
        if config.DATA_SOURCE != "api":
            return Response("Download format CSV hanya tersedia untuk mode API.", 400)
        return Response(
            csv_import.buat_format(),
            mimetype="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="format_penerima.csv"'},
        )

    @app.post("/api/ssb/import/periksa")
    def api_import_periksa():
        if config.DATA_SOURCE != "api":
            return render_template(
                "partials/import_hasil.html",
                tahap="error",
                error="Import CSV hanya tersedia untuk mode API.",
            )
        f = request.files.get("file")
        if f is None or not f.filename:
            return render_template(
                "partials/import_hasil.html",
                tahap="error",
                error="Pilih file CSV terlebih dahulu.",
            )
        raw_bytes = f.read(csv_import.MAX_BYTES + 1)
        try:
            parsed = csv_import.baca_csv(raw_bytes)
        except ValueError as e:
            return render_template("partials/import_hasil.html", tahap="error", error=str(e))

        existing, err = excel.baca_penerima(force_refresh=True)
        if err:
            return render_template(
                "partials/import_hasil.html",
                tahap="error",
                error=f"Gagal memuat data terbaru dari API untuk cek duplikat: {err}",
            )

        hasil = csv_import.periksa(parsed, existing)
        return render_template(
            "partials/import_hasil.html",
            tahap="periksa",
            hasil=hasil,
            siap_json=json.dumps(hasil["siap"], ensure_ascii=False),
        )

    @app.post("/api/ssb/import")
    def api_import_eksekusi():
        if config.DATA_SOURCE != "api":
            return render_template(
                "partials/import_hasil.html",
                tahap="error",
                error="Import CSV hanya tersedia untuk mode API.",
            )
        if runner.berjalan():
            return render_template(
                "partials/import_hasil.html",
                tahap="error",
                error="Hentikan pengiriman terlebih dahulu sebelum mengimport data.",
            )

        raw_data = request.form.get("data", "")
        try:
            items = json.loads(raw_data)
            if not isinstance(items, list):
                raise ValueError("Daftar data tidak valid.")
        except Exception:
            return render_template(
                "partials/import_hasil.html",
                tahap="error",
                error="Data import tidak valid. Silakan ulangi tahap Periksa.",
            )

        if len(items) > csv_import.MAX_ROWS:
            return render_template(
                "partials/import_hasil.html",
                tahap="error",
                error=f"Jumlah baris melebihi batas maksimal {csv_import.MAX_ROWS}.",
            )

        existing, err = excel.baca_penerima(force_refresh=True)
        if err:
            return render_template(
                "partials/import_hasil.html",
                tahap="error",
                error=f"Gagal memuat data terbaru dari API: {err}",
            )

        recheck = csv_import.periksa(list(enumerate(items, start=1)), existing)
        siap = recheck["siap"]
        dilewati_count = len(recheck["dilewati"])
        berhasil = 0
        gagal_list = [
            {"nama_ssb": b["nama_ssb"], "alasan": b["alasan"]}
            for b in recheck["bermasalah"]
        ]
        dihentikan = None

        for idx, row in enumerate(siap):
            try:
                api_client.create_ssb(row)
                berhasil += 1
            except api_client.ApiError as e:
                gagal_list.append({"nama_ssb": row["nama_ssb"], "alasan": str(e)})
                if e.status_code == 401 or e.status_code is None:
                    sisa = len(siap) - idx - 1
                    dihentikan = (
                        f"Import dihentikan lebih awal karena kendala autentikasi/koneksi ({e}). "
                        f"{sisa} baris tersisa belum diproses."
                    )
                    break
            except Exception as e:
                gagal_list.append({"nama_ssb": row["nama_ssb"], "alasan": str(e)})

        excel.hapus_cache_api()
        resp = make_response(
            render_template(
                "partials/import_hasil.html",
                tahap="selesai",
                berhasil=berhasil,
                dilewati=dilewati_count,
                gagal_list=gagal_list,
                dihentikan=dihentikan,
            )
        )
        resp.headers["HX-Trigger"] = "refresh"
        return resp

    @app.post("/api/ssb/<ssb_id>/reset")
    def api_reset_one(ssb_id):
        if config.DATA_SOURCE != "api":
            return pesan("Fitur reset hanya tersedia untuk mode API.", ok=False)
        if runner.berjalan():
            return pesan("Hentikan pengiriman terlebih dahulu sebelum reset status.", ok=False)
        try:
            api_client.update_status(ssb_id, "new")
        except (ValueError, api_client.ApiError) as e:
            return pesan(str(e), ok=False)
        excel.hapus_cache_api()
        return pesan("Status SSB berhasil dikembalikan ke 'new'.", ok=True)

    @app.post("/api/ssb/<ssb_id>/email")
    def api_update_email(ssb_id):
        if config.DATA_SOURCE != "api":
            return pesan("Edit email hanya tersedia untuk mode API.", ok=False)
        email_baru = (request.form.get("email") or "").strip()
        if not email_baru or "@" not in email_baru:
            return pesan("Format email tidak valid.", ok=False)
        try:
            api_client.update_ssb(ssb_id, {"email": email_baru})
        except (ValueError, api_client.ApiError) as e:
            return pesan(str(e), ok=False)
        excel.hapus_cache_api()
        return pesan(f"Email berhasil diperbarui ke {email_baru}.", ok=True)

    @app.get("/partials/log")
    def partial_log():
        return render_template("partials/log.html", lines=tail_log())

    @app.post("/kirim")
    def kirim():
        mode = request.args.get("mode", "dry")
        if mode not in ("dry", "real"):
            return pesan("Mode tidak dikenal.", ok=False)
        provinsi = request.form.get("provinsi") or request.args.get("provinsi") or ""
        kota = request.form.get("kota") or request.args.get("kota") or ""
        sumber = request.form.get("sumber") or request.args.get("sumber") or ""
        template = request.values.get("template", "")
        ok, teks = runner.mulai_kirim(mode, provinsi=provinsi, kota=kota, sumber=sumber, template=template)
        return pesan(teks, ok)

    @app.post("/stop")
    def stop():
        ok, teks = runner.hentikan()
        return pesan(teks, ok)

    @app.get("/pengaturan")
    def pengaturan_page():
        return render_template(
            "pengaturan.html",
            active="pengaturan",
            data_file=sumber_label(),
            smtp_user=config.SMTP_USER,
            tersimpan=request.args.get("tersimpan") == "1",
            # Password sengaja tidak ikut dikirim ke halaman
            smtp={
                "host": config.SMTP_HOST,
                "port": config.SMTP_PORT,
                "user": config.SMTP_USER,
                "nama": config.SENDER_NAME,
                "ada_password": bool(config.SMTP_PASS),
            },
        )

    @app.post("/pengaturan")
    def simpan_pengaturan():
        if runner.berjalan():
            return pesan("Tidak dapat mengubah pengaturan saat pengiriman sedang berjalan.", ok=False)
        try:
            pengaturan.simpan(request.form)
        except ConfigError as e:
            return pesan(str(e), ok=False)
        resp = pesan("Pengaturan disimpan.", ok=True)
        resp.headers["HX-Redirect"] = "/pengaturan?tersimpan=1"
        return resp

    @app.post("/pengaturan/tes")
    def tes_pengaturan():
        try:
            pengaturan.tes_koneksi(request.form)
        except ConfigError as e:
            return pesan(str(e), ok=False)
        return pesan("Koneksi dan login berhasil.", ok=True)

    @app.post("/pengaturan/email-tes")
    def email_tes():
        tujuan = request.form.get("tujuan", "")
        try:
            pengaturan.kirim_email_tes(tujuan)
        except ConfigError as e:
            return pesan(str(e), ok=False)
        return pesan(f"Email tes terkirim ke {tujuan.strip()}.", ok=True)

    @app.get("/preview")
    def preview():
        try:
            tema = request.args.get("tema")
            path = pustaka.pastikan_ada(request.args.get("template", ""))
            # Warna dari query hanya untuk preview sebelum disimpan; nilai bukan hex diabaikan
            warna = {k: request.args[k] for k in WARNA_CUSTOM if k in request.args}
            return render_html(request.args.get("nama", ""), tema=tema if tema in TEMA else None, path=path,
                               warna=warna or None)
        except ConfigError as e:  # mis. WA_NUMBER belum diisi
            return f"<pre>{escape(str(e))}</pre>", 500

    return app
