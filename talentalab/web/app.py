"""Route dashboard. Halaman utama + partial HTMX yang di-polling tiap beberapa detik."""

import calendar
import hmac
import json
import re
from datetime import date, datetime
from html import escape
from urllib.parse import urlparse

from flask import Flask, Response, abort, make_response, redirect, render_template, request, send_file

from .. import api_client, config, content, csv_import, excel, pengaturan, pustaka, scheduler, wilayah
from ..themes import LABEL_WARNA, TEMA, WARNA_CUSTOM, palet
from ..email_builder import ConfigError, info_preview, reload_templates, render_html
from .runner import Runner, tail_log
from ..wa import antrean as antrean_wa
from ..wa import chat_wa
from ..wa import lampiran as lampiran_wa
from ..wa import nomor as nomor_wa
from ..wa import pesan as pesan_wa
from ..wa import status_wa, template_wa
from ..wa.mock import qr_svg
from ..wa.neonize_gw import qr_svg as qr_svg_asli
from ..wa.runner_wa import RunnerWA
from ..wa.runner_wa import tail_log as tail_log_wa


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
    runner_wa = RunnerWA()
    app.extensions["runner_wa"] = runner_wa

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

    @app.get("/trial")
    def trial_page():
        return page("trial.html", "trial")

    @app.get("/partials/trial")
    def partial_trial():
        rows, error = [], None
        if config.DATA_SOURCE == "api":
            status = request.args.get("status", "").strip().lower()
            filters = {
                "search": request.args.get("q", "").strip(),
                "status": status if status in api_client.TRIAL_STATUSES else "",
                "ordering": "-waktu_input_data",
            }
            try:
                rows = [api_client.trial_ke_internal(t) for t in api_client.list_trials(**filters)]
            except api_client.ApiError as e:
                error = str(e)
        return render_template(
            "partials/trial_tabel.html",
            rows=rows,
            error=error,
            statuses=api_client.TRIAL_STATUSES,
        )

    @app.post("/api/trial/<trial_id>/status")
    def api_trial_status(trial_id):
        if config.DATA_SOURCE != "api":
            return pesan("Data trial hanya tersedia untuk mode API.", ok=False)
        status = (request.form.get("status") or "").strip().lower()
        try:
            api_client.update_trial_status(trial_id, status)
        except (ValueError, api_client.ApiError) as e:
            return pesan(str(e), ok=False)
        return pesan(f"Status trial diubah menjadi '{status}'.", ok=True)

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
            daftar_wa_template=template_wa.daftar(),
            wa_maks_per_hari=config.WA_MAKS_PER_HARI,
            wa_jeda_min=max(5, config.WA_JEDA_MIN),
            wa_jeda_max=max(5, config.WA_JEDA_MAX),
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
                "channel": scheduler.channel_jadwal(it),
                "target": scheduler.target_jadwal(it),
                "template_nama": (template_wa.nama_untuk_jadwal(it.get("wa_template", ""))
                                  if scheduler.channel_jadwal(it) == "wa"
                                  else pustaka.nama_template(it.get("template", ""))),
            })

        return render_template(
            "partials/jadwal_tabel.html",
            rows=rows,
            beban=scheduler.beban_per_hari(items),
            beban_wa=scheduler.beban_per_hari(items, "wa"),
            maks_per_hari=config.MAKS_PER_HARI,
            wa_maks_per_hari=config.WA_MAKS_PER_HARI,
            data_source=config.DATA_SOURCE,
            jadwal_berjalan=runner.jadwal if runner.berjalan() else None,
            jadwal_wa_berjalan=runner_wa.jadwal if runner_wa.berjalan() else None,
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
            "channel": request.form.get("channel", "email"),
            "target": request.form.get("target", "ssb"),
            "wa_template": request.form.get("wa_template", ""),
        }
        try:
            if data["channel"] == "wa":
                template_wa.pastikan_ada(data["wa_template"].strip())
                data["template"] = ""
            else:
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

    def _cari(rows, q):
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
        return rows

    @app.get("/partials/tabel")
    def partial_tabel():
        filt = request.args.get("status", "semua")
        q = request.args.get("q", "").strip().lower()
        rows, error = excel.baca_penerima()
        if filt != "semua":
            rows = [r for r in rows if excel.kategori(r["status"]) == filt]
        filt_wa = request.args.get("status_wa", "semua")
        if config.DATA_SOURCE == "api" and filt_wa != "semua":
            rows = [r for r in rows if (r.get("status_wa") or "new") == filt_wa]
        rows = _cari(rows, q)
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

    SUMBER_TRIAL = "trial"

    def _ubah_sumber(ssb_id, sumber_baru, teks_ok):
        if config.DATA_SOURCE != "api":
            return pesan("Ubah sumber hanya tersedia untuk mode API.", ok=False)
        if not sumber_baru:
            return pesan("Sumber baru tidak boleh kosong.", ok=False)
        try:
            api_client.update_ssb(ssb_id, {"sumber_data": sumber_baru})
        except (ValueError, api_client.ApiError) as e:
            return pesan(str(e), ok=False)
        excel.hapus_cache_api()
        return pesan(teks_ok, ok=True)

    @app.post("/api/ssb/<ssb_id>/trial")
    def api_jadikan_trial(ssb_id):
        return _ubah_sumber(ssb_id, SUMBER_TRIAL, "Sumber SSB diubah menjadi 'trial'.")

    @app.post("/api/ssb/<ssb_id>/batal-trial")
    def api_batal_trial(ssb_id):
        # Sumber asli tidak tersimpan, jadi pengguna mengetik sumber pengganti (hx-prompt).
        sumber = (request.headers.get("HX-Prompt") or request.form.get("sumber") or "").strip()
        if sumber.lower() == SUMBER_TRIAL:
            return pesan("Isi sumber selain 'trial'.", ok=False)
        return _ubah_sumber(ssb_id, sumber, f"SSB dikeluarkan dari trial (sumber: '{sumber}').")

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

    # ================= BLAST WHATSAPP =================

    def filter_wa():
        return {k: request.values.get(k, "") for k in ("provinsi", "kota", "sumber")}

    def gateway_wa():
        """(gateway, error) — error berisi pesan jika WA_GATEWAY salah/belum dipasang."""
        try:
            return runner_wa.gateway(), None
        except ConfigError as e:
            return None, str(e)

    def angka(nama):
        nilai = (request.values.get(nama) or "").strip()
        return int(nilai) if nilai.isdigit() else None

    @app.get("/wa")
    def wa_page():
        prov, kota, sumber = opsi_filter_api()
        tid = request.args.get("template", "")
        tpl = {"id": "", "nama": "", "teks": "", "lampiran": ""}
        if tid:
            try:
                tpl = template_wa.muat(tid)
            except ConfigError:
                return redirect("/wa")
        gw, gw_error = gateway_wa()
        return page(
            "wa.html", "wa",
            opsi_provinsi=prov, opsi_kota=kota, opsi_sumber=sumber,
            daftar_template=template_wa.daftar(),
            wa_tpl=tpl,
            lampiran=lampiran_wa.info(tpl["lampiran"]),
            token=pesan_wa.TOKEN,
            maks_karakter=pesan_wa.MAKS_KARAKTER,
            simulasi=gw is None or not gw.nyata,
            gw_error=gw_error,
            jeda_min=config.WA_JEDA_MIN,
            jeda_max=config.WA_JEDA_MAX,
            maks_lampiran=config.WA_LAMPIRAN_MAKS_MB,
            nomor_uji=config.WA_NOMOR_UJI,
            info={"simpan": "Template WA disimpan.", "hapus": "Template WA dihapus."}.get(request.args.get("info", "")),
        )

    @app.get("/partials/wa/perangkat")
    def partial_wa_perangkat():
        gw, error = gateway_wa()
        st = gw.status() if gw else {}
        qr = gw.qr() if gw else None
        return render_template(
            "partials/wa_perangkat.html", st=st, error=error, gw=gw,
            qr=(qr_svg_asli(qr) if gw.nyata else qr_svg(qr)) if qr else None,
            nomor_tampil=nomor_wa.tampil(st.get("nomor") or ""),
        )

    @app.post("/wa/hubungkan")
    def wa_hubungkan():
        gw, error = gateway_wa()
        if error:
            return pesan(error, ok=False)
        gw.hubungkan()
        return pesan("Pindai kode QR dari aplikasi WhatsApp di ponsel.", ok=True)

    @app.post("/wa/putuskan")
    def wa_putuskan():
        if runner_wa.berjalan():
            return pesan("Hentikan blast WA dulu sebelum memutuskan perangkat.", ok=False)
        gw, error = gateway_wa()
        if error:
            return pesan(error, ok=False)
        gw.putuskan()
        return pesan("Perangkat WhatsApp diputuskan.", ok=True)

    @app.get("/partials/wa/preview")
    def partial_wa_preview():
        teks = request.values.get("teks", "")
        data, _ = antrean_wa.dari_sumber(**filter_wa())
        contoh = (data["antrean"] or data["sudah"] or [None])[0] or {
            "nama": "Budi", "nama_ssb": "SSB Contoh", "kota": "Kota Batu", "provinsi": "Jawa Timur",
            "nomor": "6281234567890"}
        isi = pesan_wa.render(teks, contoh)
        return render_template(
            "partials/wa_preview.html",
            html=pesan_wa.format_html(isi),
            kosong=not teks.strip(),
            contoh=contoh,
            nomor_tampil=nomor_wa.tampil(contoh.get("nomor", "")),
            lampiran=lampiran_wa.info(request.values.get("lampiran", "")),
            asing=pesan_wa.token_tak_dikenal(teks),
            jam=f"{datetime.now():%H:%M}",
        )

    @app.get("/partials/wa/panel")
    def partial_wa_panel():
        data, error = antrean_wa.dari_sumber(**filter_wa())
        gw, gw_error = gateway_wa()
        riwayat = status_wa.muat()
        bisa_nyata, alasan_nyata = runner_wa.bisa_kirim_nyata()
        return render_template(
            "partials/wa_panel.html",
            d=data, error=error or gw_error,
            jalan=runner_wa.berjalan(), mode=runner_wa.mode, mulai=runner_wa.mulai,
            progres=runner_wa.progres, stop_diminta=runner_wa.stop_diminta,
            hari_ini=status_wa.terkirim_hari_ini(riwayat), maks=config.WA_MAKS_PER_HARI,
            simulasi_n=sum(1 for v in riwayat.values() if v.get("status") == "simulasi"),
            bisa_nyata=bisa_nyata, alasan_nyata=alasan_nyata,
        )

    @app.get("/partials/wa/antrean")
    def partial_wa_antrean():
        tab = request.args.get("tab", "antrean")
        if tab not in ("antrean", "tidak_valid", "sudah"):
            tab = "antrean"
        data, error = antrean_wa.dari_sumber(**filter_wa())
        rows = data[tab]
        batas = 20
        return render_template(
            "partials/wa_antrean.html", rows=rows[:batas], total=len(rows), tab=tab, error=error,
            tampil=nomor_wa.tampil,
        )

    @app.get("/partials/wa/log")
    def partial_wa_log():
        return render_template("partials/wa_log.html", lines=tail_log_wa())

    @app.post("/wa/kirim")
    def wa_kirim():
        mode = request.args.get("mode", "dry")
        rolling = request.form.getlist("rolling") if request.form.get("mode_rolling") == "1" else None
        ok, teks = runner_wa.mulai_kirim(
            mode,
            teks=request.form.get("teks", ""),
            lampiran=request.form.get("lampiran", ""),
            batas=angka("batas"), jeda_min=angka("jeda_min"), jeda_max=angka("jeda_max"),
            template=request.form.get("template", ""),
            rolling=rolling,
            **filter_wa(),
        )
        return pesan(teks, ok)

    @app.post("/wa/kirim-uji")
    def wa_kirim_uji():
        ok, teks = runner_wa.kirim_uji(
            request.form.get("nomor_uji", ""),
            teks=request.form.get("teks", ""),
            lampiran=request.form.get("lampiran", ""),
        )
        return pesan(teks, ok)

    @app.post("/wa/stop")
    def wa_stop():
        ok, teks = runner_wa.hentikan()
        return pesan(teks, ok)

    @app.post("/wa/riwayat-simulasi/hapus")
    def wa_hapus_simulasi():
        if runner_wa.berjalan():
            return pesan("Tunggu blast WA selesai dulu.", ok=False)
        n = status_wa.hapus_simulasi()
        return pesan(f"{n} riwayat simulasi dihapus; nomor kembali ke antrean.", ok=True)

    @app.post("/wa/template")
    def wa_simpan_template():
        tid = "" if request.form.get("baru") == "1" else request.form.get("template", "")
        try:
            tid = template_wa.simpan(tid, request.form.get("nama_template", ""), request.form.get("teks", ""),
                                     request.form.get("lampiran", ""))
        except ConfigError as e:
            return pesan(str(e), ok=False)
        resp = pesan("Template WA disimpan.", ok=True)
        resp.headers["HX-Location"] = json.dumps({"path": f"/wa?template={tid}&info=simpan", "target": ".content",
                                                  "select": ".content", "swap": "outerHTML"})
        return resp

    @app.get("/wa/template/format.xlsx")
    def wa_format_template():
        return Response(
            template_wa.buat_format_excel(),
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="format_template_wa.xlsx"'},
        )

    @app.post("/wa/template/import")
    def wa_import_template():
        f = request.files.get("file")
        if f is None or not f.filename:
            return render_template("partials/wa_impor_hasil.html", error="Pilih file Excel (.xlsx) dulu.")
        if not f.filename.lower().endswith(".xlsx"):
            return render_template("partials/wa_impor_hasil.html", error="Format file harus .xlsx.")
        try:
            hasil = template_wa.impor_excel(f.read(template_wa.MAKS_BYTE_IMPOR + 1))
        except ConfigError as e:
            return render_template("partials/wa_impor_hasil.html", error=str(e))
        return render_template("partials/wa_impor_hasil.html", hasil=hasil)

    @app.post("/wa/template/<tid>/hapus")
    def wa_hapus_template(tid):
        try:
            template_wa.hapus(tid)
        except ConfigError as e:
            return pesan(str(e), ok=False)
        resp = pesan("Template WA dihapus.", ok=True)
        resp.headers["HX-Location"] = json.dumps({"path": "/wa?info=hapus", "target": ".content",
                                                  "select": ".content", "swap": "outerHTML"})
        return resp

    def render_lampiran(nama="", error=None):
        resp = make_response(render_template(
            "partials/wa_lampiran.html", lampiran=lampiran_wa.info(nama), error=error,
            maks_lampiran=config.WA_LAMPIRAN_MAKS_MB))
        resp.headers["HX-Trigger"] = "wa-lampiran"
        return resp

    @app.post("/wa/lampiran")
    def wa_unggah_lampiran():
        batas = config.WA_LAMPIRAN_MAKS_MB * 1024 * 1024 + 64 * 1024
        if (request.content_length or 0) > batas:
            return render_lampiran(error=f"Lampiran maksimal {config.WA_LAMPIRAN_MAKS_MB} MB.")
        f = request.files.get("file")
        if not f or not f.filename:
            return render_lampiran(error="Pilih file terlebih dahulu.")
        try:
            nama = lampiran_wa.simpan(f)
        except ConfigError as e:
            return render_lampiran(error=str(e))
        return render_lampiran(nama)

    @app.get("/partials/wa/lampiran")
    def partial_wa_lampiran():
        return render_lampiran(request.args.get("lampiran", ""))

    @app.get("/wa/lampiran/<nama>")
    def wa_lihat_lampiran(nama):
        try:
            p = lampiran_wa.path(nama)
        except ConfigError:
            abort(404)
        if not p.exists():
            abort(404)
        return send_file(p, max_age=3600)

    # ---------- Kotak masuk WA ----------

    def nama_penerima() -> dict:
        """nomor 628xx -> nama SSB/penerima, dari data penerima yang sama dengan blast."""
        rows, _ = excel.baca_penerima()
        hasil = {}
        for r in rows:
            n = nomor_wa.normalisasi(r.get("wa", ""))
            if n and n not in hasil:
                hasil[n] = r.get("nama_ssb") or r.get("nama") or ""
        return hasil

    def nomor_chat(nomor):
        """Nomor dari URL -> 628xx jika valid dan termasuk penerima blast, selainnya None."""
        n = nomor_wa.normalisasi(nomor)
        return n if n and chat_wa.penerima_blast(n) else None

    def render_chat(nomor):
        return render_template(
            "partials/wa_chat.html", nomor=nomor, pesan_list=chat_wa.percakapan(nomor),
            format_html=pesan_wa.format_html)

    @app.get("/wa/masuk")
    def wa_masuk_page():
        nomor = nomor_chat(request.args.get("nomor", "")) if request.args.get("nomor") else None
        gw, gw_error = gateway_wa()
        return page(
            "wa_masuk.html", "wa_masuk",
            nomor=nomor, nama=nama_penerima().get(nomor, "") if nomor else "",
            nomor_tampil=nomor_wa.tampil(nomor or ""),
            simulasi=gw is None or not gw.nyata, gw_error=gw_error,
        )

    @app.get("/partials/wa/masuk/daftar")
    def partial_wa_masuk_daftar():
        return render_template(
            "partials/wa_masuk_daftar.html", daftar=chat_wa.daftar_percakapan(), nama=nama_penerima(),
            aktif=request.args.get("nomor", ""), tampil=nomor_wa.tampil, hari_ini=date.today().isoformat())

    @app.get("/partials/wa/masuk/badge")
    def partial_wa_masuk_badge():
        n = chat_wa.jumlah_belum_dibaca()
        isi = f'<span class="nav-badge">{n if n < 100 else "99+"}</span>' if n else ""
        return f'<span class="nav-badge-isi">{isi}</span>'

    @app.get("/partials/wa/masuk/chat/<nomor>")
    def partial_wa_chat(nomor):
        n = nomor_chat(nomor)
        if not n:
            abort(404)
        chat_wa.tandai_dibaca(n)
        return render_chat(n)

    @app.get("/pengaturan")
    def pengaturan_page():
        return render_template(
            "pengaturan.html",
            active="pengaturan",
            data_file=sumber_label(),
            daftar_template=pustaka.daftar(),
            smtp_user=config.SMTP_USER,
            tersimpan=request.args.get("tersimpan") == "1",
            # Password sengaja tidak ikut dikirim ke halaman
            smtp={
                "host": config.SMTP_HOST,
                "port": config.SMTP_PORT,
                "user": config.SMTP_USER,
                "nama": config.SENDER_NAME,
                "dari": config.SMTP_FROM,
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
            tid = request.form.get("template", "").strip()
            pengaturan.kirim_email_tes(tujuan, tid)
        except ConfigError as e:
            return pesan(str(e), ok=False)
        return pesan(f'Email tes (template "{pustaka.nama_template(tid)}") terkirim ke {tujuan.strip()}.', ok=True)

    @app.get("/pratinjau")
    def pratinjau_page():
        tid = request.args.get("template", "").strip()
        if tid and not any(t["id"] == tid for t in pustaka.daftar()):
            tid = ""  # template sudah dihapus: tampilkan Utama
        try:
            info, info_error = info_preview(pustaka.pastikan_ada(tid)), None
        except ConfigError as e:  # mis. WA_NUMBER belum diisi: iframe juga menampilkan error ini
            info, info_error = {}, str(e)
        return render_template(
            "pratinjau.html",
            active="pratinjau",
            data_file=sumber_label(),
            daftar_template=pustaka.daftar(),
            template_id=tid,
            info=info,
            info_error=info_error,
        )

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
