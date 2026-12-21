"""Tes halaman Blast WA (gateway mock): nomor, pesan, template, antrean, runner, route, dan jadwal WA."""

import io
import re
import sys
import tempfile
import threading
import time
import unittest
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from unittest import mock

from talentalab import config, excel, scheduler
from talentalab.config import ConfigError
from talentalab.web import create_app
from talentalab.wa import antrean, chat_wa, nomor, pesan, status_wa, template_wa
from talentalab.wa import runner_wa as runner_wa_mod
from talentalab.wa import neonize_gw
from talentalab.wa.gateway import GatewayError, get_gateway, set_gateway
from talentalab.wa.mock import MockGateway, qr_svg
from talentalab.wa.neonize_gw import NeonizeGateway
from talentalab.wa.runner_wa import RunnerWA

HTMX = {"HX-Request": "true"}

ROWS = [
    {"nama": "Budi", "email": "a@x.id", "wa": "0812-3456-7890", "nama_ssb": "SSB Garuda", "kota": "Kota Batu",
     "provinsi": "Jawa Timur", "sumber": "ig", "status": "new", "waktu": ""},
    {"nama": "Sari", "email": "b@x.id", "wa": "+62 813 1111 2222", "nama_ssb": "SSB Elang", "kota": "Malang",
     "provinsi": "Jawa Timur", "sumber": "web", "status": "new", "waktu": ""},
    {"nama": "Dobel", "email": "c@x.id", "wa": "6281234567890", "nama_ssb": "SSB Dobel", "kota": "Kota Batu",
     "provinsi": "Jawa Timur", "sumber": "ig", "status": "new", "waktu": ""},
    {"nama": "Kosong", "email": "d@x.id", "wa": "", "nama_ssb": "SSB Kosong", "kota": "Bandung",
     "provinsi": "Jawa Barat", "sumber": "ig", "status": "new", "waktu": ""},
    {"nama": "Salah", "email": "e@x.id", "wa": "12345", "nama_ssb": "SSB Salah", "kota": "Bandung",
     "provinsi": "Jawa Barat", "sumber": "ig", "status": "new", "waktu": ""},
]


class _Lingkungan(unittest.TestCase):
    """Semua file WA diarahkan ke folder sementara; data penerima palsu; jeda simulasi 0."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.stack = ExitStack()
        for nama, nilai in {
            "RUNTIME_DIR": d,
            "WA_TEMPLATE_DIR": d / "wa_templates",
            "WA_LAMPIRAN_DIR": d / "wa_lampiran",
            "WA_LOG_FILE": d / "kirim_wa.log",
            "WA_STOP_FILE": d / "STOP_WA",
            "WA_STATUS_FILE": d / "wa_status.json",
            "WA_CHAT_FILE": d / "wa_chat.sqlite3",
            "JADWAL_FILE": d / "jadwal.json",
            "WA_GATEWAY": "mock",
            "WA_MAKS_PER_HARI": 100,  # jangan ikut nilai .env lokal
            "WA_NOMOR_UJI": "",
            "DATA_SOURCE": "json",
            "DASHBOARD_PASSWORD": "",
        }.items():
            self.stack.enter_context(mock.patch.object(config, nama, nilai))
        self.stack.enter_context(mock.patch.object(excel, "baca_penerima", return_value=(list(ROWS), None)))
        self.stack.enter_context(mock.patch.object(runner_wa_mod, "JEDA_SIMULASI", (0, 0)))
        set_gateway(None)

    def tearDown(self):
        set_gateway(None)
        self.stack.close()
        self.tmp.cleanup()


class NomorDanPesanTests(unittest.TestCase):
    def test_normalisasi(self):
        self.assertEqual(nomor.normalisasi("0812-3456-7890"), "6281234567890")
        self.assertEqual(nomor.normalisasi("+62 812 3456 7890"), "6281234567890")
        self.assertEqual(nomor.normalisasi("81234567890"), "6281234567890")
        self.assertIsNone(nomor.normalisasi(""))
        self.assertIsNone(nomor.normalisasi("12345"))
        self.assertIsNone(nomor.normalisasi("0812abc"))
        self.assertEqual(nomor.ke_jid("6281"), "6281@s.whatsapp.net")

    def test_render_token(self):
        teks = pesan.render("Halo {nama} dari {nama_ssb} di {kota} {lain}", ROWS[0])
        self.assertEqual(teks, "Halo Budi dari SSB Garuda di Kota Batu {lain}")
        self.assertEqual(pesan.token_tak_dikenal("{nama} {lain} {x}"), ["lain", "x"])
        self.assertEqual(pesan.render("{nama}", {}), "Bapak/Ibu")

    def test_format_html_aman(self):
        h = str(pesan.format_html("*tebal* _miring_ ~coret~ <script>\nbaris"))
        self.assertIn("<b>tebal</b>", h)
        self.assertIn("<i>miring</i>", h)
        self.assertIn("<s>coret</s>", h)
        self.assertIn("&lt;script&gt;", h)
        self.assertIn("<br>", h)


class TemplateDanAntreanTests(_Lingkungan):
    def test_crud_template(self):
        tid = template_wa.simpan("", "Promo Batu", "Halo {nama}")
        self.assertEqual(template_wa.daftar()[0]["id"], tid)
        template_wa.simpan(tid, "Promo Batu 2", "Hai {nama}")
        self.assertEqual(template_wa.muat(tid)["teks"], "Hai {nama}")
        template_wa.hapus(tid)
        self.assertEqual(template_wa.daftar(), [])
        with self.assertRaises(ConfigError):
            template_wa.simpan("", "", "teks")
        with self.assertRaises(ConfigError):
            template_wa.path_template("../luar")

    def _xlsx(self, baris):
        from openpyxl import Workbook
        wb = Workbook()
        for r in baris:
            wb.active.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    def test_impor_template_excel(self):
        lama = template_wa.simpan("", "Promo Batu", "Teks lama", "brosur.pdf")
        data = self._xlsx([
            ["Nama", "Pesan"],
            ["Promo Batu", "Halo {nama},\nbaris dua"],
            ["Follow up", "Hai {nama_ssb}"],
            ["", "tanpa nama"],
            ["Follow up", "dobel"],
            [None, None],
            ["Kosong", None],
        ])
        h = template_wa.impor_excel(data)
        self.assertEqual(h["baru"], ["Follow up"])
        self.assertEqual(h["diperbarui"], ["Promo Batu"])
        self.assertEqual([no for no, _ in h["gagal"]], [4, 5, 6])
        t = template_wa.muat(lama)
        self.assertEqual((t["teks"], t["lampiran"]), ("Halo {nama},\nbaris dua", "brosur.pdf"))
        self.assertEqual(len(template_wa.daftar()), 2)

        with self.assertRaises(ConfigError):
            template_wa.impor_excel(self._xlsx([["judul", "isi lain"], ["a", "b"]]))
        with self.assertRaises(ConfigError):
            template_wa.impor_excel(b"bukan excel")
        # File format bisa langsung di-import kembali
        self.assertEqual(len(template_wa.impor_excel(template_wa.buat_format_excel())["baru"]), 2)

    def test_route_impor_template_excel(self):
        client = create_app().test_client()
        self.assertEqual(client.get("/wa/template/format.xlsx").status_code, 200)
        self.assertIn("Import dari Excel", client.get("/wa").get_data(as_text=True))
        resp = client.post("/wa/template/import", headers=HTMX, content_type="multipart/form-data",
                           data={"file": (io.BytesIO(self._xlsx([["nama", "pesan"], ["A", "Halo"]])), "t.xlsx")})
        self.assertIn("1 template WA tersimpan", resp.get_data(as_text=True))
        resp = client.post("/wa/template/import", headers=HTMX, content_type="multipart/form-data",
                           data={"file": (io.BytesIO(b"x"), "t.csv")})
        self.assertIn(".xlsx", resp.get_data(as_text=True))

    def test_antrean_filter_dedup_dan_riwayat(self):
        d = antrean.susun(list(ROWS), riwayat={})
        self.assertEqual([r["nomor"] for r in d["antrean"]], ["6281234567890", "6281311112222"])
        self.assertEqual(len(d["tidak_valid"]), 2)
        d = antrean.susun(list(ROWS), riwayat={}, kota="kota batu")
        self.assertEqual([r["nama"] for r in d["antrean"]], ["Budi"])
        d = antrean.susun(list(ROWS), riwayat={"6281234567890": {"status": "terkirim", "waktu": "x"},
                                               "6281311112222": {"status": "gagal", "waktu": "y"}})
        self.assertEqual([r["nama"] for r in d["antrean"]], ["Sari"])  # yang gagal dicoba lagi
        self.assertEqual(len(d["sudah"]), 2)


class RunnerTests(_Lingkungan):
    def test_simulasi_menandai_dan_menulis_log(self):
        r = RunnerWA()
        ok, teks = r.mulai_kirim("dry", teks="Halo {nama}", jeda_min=5, jeda_max=5)
        self.assertTrue(ok, teks)
        r.tunggu(5)
        self.assertFalse(r.berjalan())
        riwayat = status_wa.muat()
        self.assertEqual({v["status"] for v in riwayat.values()}, {"simulasi"})
        self.assertEqual(len(riwayat), 2)
        log = config.WA_LOG_FILE.read_text(encoding="utf-8")
        self.assertIn("[SIMULASI] -> 6281234567890 (SSB Garuda)", log)
        self.assertIn("Selesai: 2 berhasil", log)
        # Antrean sekarang kosong
        ok, teks = r.mulai_kirim("dry", teks="Halo")
        self.assertFalse(ok)
        self.assertIn("kosong", teks)
        self.assertEqual(status_wa.hapus_simulasi(), 2)

    def test_rolling_template_bergiliran(self):
        a = template_wa.simpan("", "A", "Pesan A {nama}")
        b = template_wa.simpan("", "B", "Pesan B {nama}")
        c = template_wa.simpan("", "C", "Pesan C {nama}")
        r = RunnerWA()
        # Validasi
        self.assertIn("minimal 2", r.mulai_kirim("dry", rolling=[a])[1])
        self.assertIn("minimal 2", r.mulai_kirim("dry", rolling=[a, a])[1])
        self.assertFalse(r.mulai_kirim("dry", rolling=[a, "tidak-ada"])[0])

        # Urutan kirim: A, B, C, A, B (dimulai dari template pertama)
        terkirim = []
        gw = mock.Mock()
        gw.kirim_teks.side_effect = lambda jid, isi: terkirim.append(isi) or "id"
        r = RunnerWA(gateway_factory=lambda: gw, tidur=lambda s: None)
        daftar_pesan, err = r._pesan_rolling([a, b, c])
        self.assertIsNone(err)
        rows = [{"nomor": f"62812000000{i}", "nama": f"P{i}"} for i in range(5)]
        with mock.patch.object(runner_wa_mod.random, "randrange", return_value=0):
            r._jalan("real", daftar_pesan, rows, (0, 0), "TES")
        self.assertEqual(terkirim, ["Pesan A P0", "Pesan B P1", "Pesan C P2", "Pesan A P3", "Pesan B P4"])
        self.assertIn("[B]", config.WA_LOG_FILE.read_text(encoding="utf-8"))

    def test_route_kirim_rolling(self):
        a = template_wa.simpan("", "A", "Pesan A")
        b = template_wa.simpan("", "B", "Pesan B")
        app = create_app()
        client = app.test_client()
        self.assertIn(b'name="mode_rolling"', client.get("/wa").data)
        r = client.post("/wa/kirim?mode=dry", data={"mode_rolling": "1", "rolling": [a]}, headers=HTMX)
        self.assertIn(b"minimal 2", r.data)
        r = client.post("/wa/kirim?mode=dry", data={"mode_rolling": "1", "rolling": [a, b]}, headers=HTMX)
        self.assertIn(b"rolling 2 template", r.data)
        app.extensions["runner_wa"].tunggu(5)

    def test_kirim_nyata_ditolak_di_mock(self):
        ok, teks = RunnerWA().mulai_kirim("real", teks="Halo")
        self.assertFalse(ok)
        self.assertIn("simulasi", teks)

    def test_validasi_input(self):
        r = RunnerWA()
        self.assertFalse(r.mulai_kirim("dry", teks="")[0])
        self.assertIn("{salah}", r.mulai_kirim("dry", teks="Halo {salah}")[1])
        self.assertFalse(r.mulai_kirim("dry", teks="Halo", jeda_min=60, jeda_max=10)[0])
        self.assertFalse(r.mulai_kirim("dry", teks="Halo", lampiran="deadbeef-hilang.png")[0])

    def test_stop(self):
        with mock.patch.object(runner_wa_mod, "JEDA_SIMULASI", (30, 30)):
            r = RunnerWA()
            self.assertTrue(r.mulai_kirim("dry", teks="Halo")[0])
            self.assertTrue(r.hentikan()[0])
            r.tunggu(5)
        self.assertFalse(r.berjalan())
        self.assertIn("Dihentikan", config.WA_LOG_FILE.read_text(encoding="utf-8"))
        self.assertLessEqual(len(status_wa.muat()), 1)  # berhenti sebelum/sesudah nomor pertama


class MockGatewayTests(unittest.TestCase):
    def test_alur_tautkan(self):
        jam = [0.0]
        gw = MockGateway(jam=lambda: jam[0])
        self.assertFalse(gw.status()["terhubung"])
        gw.hubungkan()
        self.assertTrue(gw.status()["menunggu_qr"])
        self.assertIn("<svg", qr_svg(gw.qr()))
        jam[0] = 10
        self.assertTrue(gw.status()["terhubung"])
        self.assertIsNone(gw.qr())
        gw.putuskan()
        self.assertFalse(gw.status()["terhubung"])


class RouteTests(_Lingkungan):
    def setUp(self):
        super().setUp()
        self.app = create_app()
        self.client = self.app.test_client()

    def test_halaman_dan_partial(self):
        r = self.client.get("/wa")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Blast WhatsApp", r.data)
        for url in ("/partials/wa/perangkat", "/partials/wa/panel", "/partials/wa/log",
                    "/partials/wa/antrean?tab=antrean", "/partials/wa/antrean?tab=tidak_valid",
                    "/partials/wa/antrean?tab=sudah", "/partials/wa/lampiran"):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertIn(b"Mode simulasi", self.client.get("/partials/wa/perangkat").data)
        r = self.client.get("/partials/wa/preview", query_string={"teks": "Halo *{nama}*"})
        self.assertIn(b"Halo <b>Budi</b>", r.data)

    def test_post_tanpa_htmx_ditolak(self):
        self.assertEqual(self.client.post("/wa/kirim?mode=dry", data={"teks": "x"}).status_code, 403)

    def test_kirim_real_ditolak_dan_simulasi_jalan(self):
        r = self.client.post("/wa/kirim?mode=real", data={"teks": "Halo"}, headers=HTMX)
        self.assertIn(b"toast-err", r.data)
        r = self.client.post("/wa/kirim?mode=dry", data={"teks": "Halo {nama}"}, headers=HTMX)
        self.assertIn(b"toast-ok", r.data)
        self.app.extensions["runner_wa"].tunggu(5)

    def test_hubungkan_menampilkan_qr(self):
        self.client.post("/wa/hubungkan", headers=HTMX)
        r = self.client.get("/partials/wa/perangkat")
        self.assertIn(b"wa-qr-svg", r.data)

    def test_template_dan_lampiran(self):
        r = self.client.post("/wa/template", data={"nama_template": "Promo", "teks": "Halo {nama}"}, headers=HTMX)
        self.assertIn("HX-Location", r.headers)
        tid = template_wa.daftar()[0]["id"]
        self.assertIn(b"Halo {nama}", self.client.get(f"/wa?template={tid}").data)

        r = self.client.post("/wa/lampiran", headers=HTMX, content_type="multipart/form-data",
                             data={"file": (io.BytesIO(b"\x89PNG data"), "brosur.png")})
        self.assertIn(b'name="lampiran"', r.data)
        nama = next(config.WA_LAMPIRAN_DIR.iterdir()).name
        r = self.client.get(f"/wa/lampiran/{nama}")
        self.assertEqual(r.status_code, 200)
        r.close()
        self.assertEqual(self.client.get("/wa/lampiran/..%2Fjadwal.json").status_code, 404)

        r = self.client.post("/wa/lampiran", headers=HTMX, content_type="multipart/form-data",
                             data={"file": (io.BytesIO(b"MZ"), "virus.exe")})
        self.assertIn(b"wa-lampiran-error", r.data)

        r = self.client.post(f"/wa/template/{tid}/hapus", headers=HTMX)
        self.assertEqual(template_wa.daftar(), [])


class JadwalWaTests(_Lingkungan):
    def _jadwal(self, **kw):
        base = {"nama": "WA pagi", "aktif": True, "jam": "09:00", "hari": [0, 1, 2, 3, 4], "jumlah": 10,
                "jeda_min": 20, "jeda_max": 60, "channel": "wa"}
        base.update(kw)
        return base

    def test_validasi_channel(self):
        with self.assertRaises(ConfigError):
            scheduler.validasi_jadwal(self._jadwal())  # tanpa template WA
        with self.assertRaises(ConfigError):
            scheduler.validasi_jadwal(self._jadwal(channel="sms", wa_template="x"))
        with self.assertRaises(ConfigError):
            scheduler.validasi_jadwal(self._jadwal(wa_template="x", jumlah=config.WA_MAKS_PER_HARI + 1))
        lama = scheduler.validasi_jadwal({**self._jadwal(), "channel": None})
        self.assertEqual(lama["channel"], "email")

    def test_cek_menjalankan_simulasi_wa(self):
        tid = template_wa.simpan("", "Promo", "Halo {nama}")
        scheduler.simpan_jadwal(self._jadwal(wa_template=tid))
        email_runner = mock.Mock()
        email_runner.berjalan.return_value = False
        r = RunnerWA()
        senin = datetime(2026, 12, 7, 9, 1)
        log = scheduler.cek(senin, email_runner, runner_wa=r)
        r.tunggu(5)
        email_runner.mulai_kirim.assert_not_called()
        self.assertIn("dimulai", log[0])
        self.assertIn('JADWAL WA "WA pagi"', config.WA_LOG_FILE.read_text(encoding="utf-8"))
        # Tanpa runner WA, jadwal WA tidak disentuh
        scheduler.simpan_jadwal(self._jadwal(nama="WA lain", wa_template=tid))
        self.assertEqual(scheduler.cek(senin, email_runner), [])

    def test_jadwal_rolling_semua_template(self):
        with self.assertRaises(ConfigError):
            template_wa.pastikan_ada(template_wa.ROLLING_SEMUA)  # belum ada 2 template
        template_wa.simpan("", "A", "Pesan A")
        template_wa.simpan("", "B", "Pesan B")
        scheduler.simpan_jadwal(self._jadwal(wa_template=template_wa.ROLLING_SEMUA))
        email_runner = mock.Mock()
        email_runner.berjalan.return_value = False
        r = RunnerWA()
        log = scheduler.cek(datetime(2026, 12, 7, 9, 1), email_runner, runner_wa=r)
        r.tunggu(5)
        self.assertIn("rolling 2 template", log[0])
        client = create_app().test_client()
        self.assertIn(b"Rolling semua template (2)", client.get("/partials/jadwal").data)

    def test_route_simpan_jadwal_wa(self):
        tid = template_wa.simpan("", "Promo", "Halo")
        client = create_app().test_client()
        data = {"nama": "WA sore", "jam": "15:00", "hari": ["0"], "jumlah": "5", "jeda_min": "20",
                "jeda_max": "60", "channel": "wa", "wa_template": tid}
        r = client.post("/jadwal", data=data, headers=HTMX)
        self.assertIn(b"toast-ok", r.data)
        tabel = client.get("/partials/jadwal").data
        self.assertIn(b"jadwal-channel-tag wa", tabel)
        self.assertIn(b"Promo", tabel)


if __name__ == "__main__":
    unittest.main()


# ================= Gateway neonize (client palsu, tanpa jaringan) =================

class _Resp:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class FakeClient:
    """Meniru bagian NewClient neonize yang dipakai NeonizeGateway."""

    def __init__(self, terdaftar=("6281234567890",), gagal_kirim=False):
        self.terdaftar = set(terdaftar)
        self.gagal_kirim = gagal_kirim
        self.kiriman = []
        self.logout_dipanggil = False
        self._berhenti = threading.Event()

    def connect(self):
        self._berhenti.wait(5)

    def stop(self):
        self._berhenti.set()

    def logout(self):
        self.logout_dipanggil = True

    def get_me(self):
        return _Resp(JID=_Resp(User="6280000000001"), PushName="Admin TalentaLab")

    def is_on_whatsapp(self, *nomor):
        return [_Resp(Query=n, IsIn=n in self.terdaftar, JID=f"JID:{n}") for n in nomor]

    def _kirim(self, jenis, *args, **kw):
        if self.gagal_kirim:
            raise RuntimeError("koneksi putus")
        self.kiriman.append((jenis, args, kw))
        return _Resp(ID=f"MSG{len(self.kiriman)}")

    def send_message(self, *a, **kw):
        return self._kirim("teks", *a, **kw)

    def send_image(self, *a, **kw):
        return self._kirim("gambar", *a, **kw)

    def send_document(self, *a, **kw):
        return self._kirim("dokumen", *a, **kw)


class NeonizeGatewayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sesi = Path(self.tmp.name) / "sesi.sqlite3"
        self.client = FakeClient()
        self.gw = NeonizeGateway(sesi=self.sesi, buat_client=lambda: self.client)

    def tearDown(self):
        self.gw.berhenti()
        self.tmp.cleanup()

    def _tautkan(self):
        self.gw.hubungkan()
        self.gw._on_qr(self.client, b"2@kode-qr")
        self.gw._on_connected(self.client, None)

    def test_alur_qr_lalu_terhubung(self):
        self.gw.hubungkan()
        self.gw.hubungkan()  # idempoten
        self.assertFalse(self.gw.status()["menunggu_qr"])
        self.gw._on_qr(self.client, b"2@kode-qr")
        self.assertEqual(self.gw.qr(), "2@kode-qr")
        self.assertTrue(self.gw.status()["menunggu_qr"])
        self.assertIn("<svg", neonize_gw.qr_svg(self.gw.qr()))
        self.gw._on_connected(self.client, None)
        st = self.gw.status()
        self.assertTrue(st["terhubung"])
        self.assertEqual((st["nomor"], st["nama"]), ("6280000000001", "Admin TalentaLab"))
        self.assertIsNone(self.gw.qr())

    def test_kirim_teks_dan_nomor_tidak_terdaftar(self):
        with self.assertRaises(GatewayError):  # belum terhubung
            self.gw.kirim_teks("6281234567890@s.whatsapp.net", "Halo")
        self._tautkan()
        self.assertEqual(self.gw.kirim_teks("6281234567890@s.whatsapp.net", "Halo"), "MSG1")
        self.assertEqual(self.client.kiriman[0][:2], ("teks", ("JID:6281234567890", "Halo")))
        with self.assertRaisesRegex(GatewayError, "tidak terdaftar"):
            self.gw.kirim_teks("6289999999999@s.whatsapp.net", "Halo")

    def test_error_client_dibungkus(self):
        self.client.gagal_kirim = True
        self._tautkan()
        with self.assertRaisesRegex(GatewayError, "koneksi putus"):
            self.gw.kirim_teks("6281234567890@s.whatsapp.net", "Halo")

    def test_kirim_media_gambar_dan_dokumen(self):
        self._tautkan()
        jid = "6281234567890@s.whatsapp.net"
        self.gw.kirim_media(jid, "/x/ab12cd34-poster.png", "Cek ini", "gambar")
        self.gw.kirim_media(jid, "/x/ab12cd34-brosur.pdf", "", "dokumen")
        (j1, a1, k1), (j2, a2, k2) = self.client.kiriman
        self.assertEqual((j1, k1["caption"]), ("gambar", "Cek ini"))
        self.assertEqual(j2, "dokumen")
        self.assertEqual((k2["filename"], k2["mimetype"], k2["caption"]), ("brosur.pdf", "application/pdf", None))

    def test_putuskan_logout_dan_hapus_sesi(self):
        self.sesi.write_text("x")
        self._tautkan()
        self.gw.putuskan()
        self.assertTrue(self.client.logout_dipanggil)
        self.assertFalse(self.sesi.exists())
        self.assertFalse(self.gw.status()["terhubung"])

    def test_berhenti_menyimpan_sesi(self):
        self.sesi.write_text("x")
        self._tautkan()
        self.gw.berhenti()
        self.assertFalse(self.client.logout_dipanggil)
        self.assertTrue(self.sesi.exists())

    def test_logout_dari_ponsel(self):
        self.sesi.write_text("x")
        self._tautkan()
        self.gw._on_logged_out(self.client, None)
        self.assertFalse(self.gw.status()["terhubung"])
        for _ in range(50):
            if not self.sesi.exists():
                break
            time.sleep(0.02)
        self.assertFalse(self.sesi.exists())

    def test_get_gateway_neonize_tanpa_library(self):
        set_gateway(None)
        with mock.patch.object(config, "WA_GATEWAY", "neonize"), \
                mock.patch.dict(sys.modules, {"neonize": None}):
            with self.assertRaisesRegex(ConfigError, "neonize belum terpasang"):
                get_gateway()
        set_gateway(None)


class RunnerNyataTests(_Lingkungan):
    def test_kirim_nyata_lewat_gateway_neonize(self):
        client = FakeClient(terdaftar=("6281234567890",))
        gw = NeonizeGateway(sesi=Path(self.tmp.name) / "sesi.sqlite3", buat_client=lambda: client)
        gw.hubungkan()
        gw._on_connected(client, None)
        try:
            with mock.patch.object(runner_wa_mod.random, "randint", return_value=0), \
                    mock.patch.object(config, "WA_MAKS_PER_HARI", 5):
                r = RunnerWA(gateway_factory=lambda: gw)
                ok, teks = r.mulai_kirim("real", teks="Halo {nama}")
                self.assertTrue(ok, teks)
                r.tunggu(5)
        finally:
            gw.berhenti()
        riwayat = status_wa.muat()
        self.assertEqual(riwayat["6281234567890"]["status"], "terkirim")
        self.assertEqual(riwayat["6281311112222"]["status"], "gagal")
        self.assertEqual(client.kiriman[0][1], ("JID:6281234567890", "Halo Budi"))
        log = config.WA_LOG_FILE.read_text(encoding="utf-8")
        self.assertIn("Selesai: 1 berhasil, 1 gagal.", log)
        self.assertEqual(status_wa.terkirim_hari_ini(), 1)


class KirimUjiTests(_Lingkungan):
    def _gw(self, terdaftar=("6281299998888",)):
        client = FakeClient(terdaftar=terdaftar)
        gw = NeonizeGateway(sesi=Path(self.tmp.name) / "sesi.sqlite3", buat_client=lambda: client)
        gw.hubungkan()
        gw._on_connected(client, None)
        self.addCleanup(gw.berhenti)
        return gw, client

    def test_kirim_uji_tidak_menyentuh_riwayat_dan_kuota(self):
        gw, client = self._gw()
        ok, teks = RunnerWA(gateway_factory=lambda: gw).kirim_uji("0812-9999-8888", teks="Halo {nama} dari {nama_ssb}")
        self.assertTrue(ok, teks)
        self.assertEqual(client.kiriman, [("teks", ("JID:6281299998888", "Halo Budi dari SSB Contoh"), {})])
        self.assertEqual(status_wa.muat(), {})
        self.assertEqual(status_wa.terkirim_hari_ini(), 0)
        self.assertIn("[UJI] TERKIRIM -> +62 812-9999-888", config.WA_LOG_FILE.read_text(encoding="utf-8"))

    def test_kirim_uji_dengan_gambar(self):
        gw, client = self._gw()
        config.WA_LAMPIRAN_DIR.mkdir(parents=True)
        (config.WA_LAMPIRAN_DIR / "ab12cd34-poster.png").write_bytes(b"png")
        ok, teks = RunnerWA(gateway_factory=lambda: gw).kirim_uji("6281299998888", teks="Lihat",
                                                                  lampiran="ab12cd34-poster.png")
        self.assertTrue(ok, teks)
        jenis, args, kw = client.kiriman[0]
        self.assertEqual((jenis, kw["caption"]), ("gambar", "Lihat"))

    def test_kirim_uji_gagal_dan_validasi(self):
        gw, client = self._gw(terdaftar=())
        r = RunnerWA(gateway_factory=lambda: gw)
        ok, teks = r.kirim_uji("6281299998888", teks="Halo")
        self.assertFalse(ok)
        self.assertIn("tidak terdaftar", teks)
        self.assertIn("[UJI] GAGAL", config.WA_LOG_FILE.read_text(encoding="utf-8"))
        self.assertIn("tidak valid", r.kirim_uji("12345", teks="Halo")[1])
        self.assertIn("kosong", r.kirim_uji("6281299998888", teks="")[1])
        self.assertEqual(client.kiriman, [])

    def test_kirim_uji_ditolak_di_mock(self):
        ok, teks = RunnerWA().kirim_uji("6281299998888", teks="Halo")
        self.assertFalse(ok)
        self.assertIn("simulasi", teks)

    def test_route_kirim_uji(self):
        c = create_app().test_client()
        r = c.post("/wa/kirim-uji", data={"nomor_uji": "6281299998888", "teks": "Halo"}, headers=HTMX)
        self.assertEqual(r.status_code, 200)
        self.assertIn("simulasi", r.get_data(as_text=True))
        self.assertIn('name="nomor_uji"', c.get("/wa").get_data(as_text=True))


# ================= Kotak masuk WA =================

def _event(nomor="6281234567890", teks="Halo kak", id_pesan="IN1", grup=False, dari_saya=False, lid=False, ts=0):
    """MessageEv neonize asli (protobuf), tanpa jaringan."""
    from neonize.proto.Neonize_pb2 import Message as Ev

    ev = Ev()
    ev.Info.ID = id_pesan
    ev.Info.Timestamp = ts
    src = ev.Info.MessageSource
    src.IsGroup, src.IsFromMe = grup, dari_saya
    lawan = src.Chat
    lawan.Server, lawan.User = ("g.us", "1203") if grup else (("lid", "999") if lid else ("s.whatsapp.net", nomor))
    if not dari_saya:
        src.Sender.Server, src.Sender.User = ("lid", "999") if lid else ("s.whatsapp.net", nomor)
        if lid:
            src.SenderAlt.Server, src.SenderAlt.User = "s.whatsapp.net", nomor
    elif lid:
        src.RecipientAlt.Server, src.RecipientAlt.User = "s.whatsapp.net", nomor
    ev.Message.conversation = teks
    return ev


class ChatStoreTests(_Lingkungan):
    def test_simpan_dedup_urutan_dan_dibaca(self):
        t = datetime(2026, 12, 1, 9, 0)
        self.assertTrue(chat_wa.simpan("6281", "keluar", "Promo", id_pesan="K1", waktu=t))
        self.assertTrue(chat_wa.simpan("6281", "masuk", "Info dong", id_pesan="M1", waktu=t.replace(minute=5)))
        self.assertFalse(chat_wa.simpan("6281", "masuk", "Info dong", id_pesan="M1", waktu=t.replace(minute=5)))
        chat_wa.simpan("6282", "keluar", "Promo", id_pesan="K2", waktu=t)  # belum membalas: tidak tampil
        chat_wa.simpan("6283", "masuk", "Halo", id_pesan="M3", waktu=t.replace(hour=10))
        daftar = chat_wa.daftar_percakapan()
        self.assertEqual([c["nomor"] for c in daftar], ["6283", "6281"])
        self.assertEqual(daftar[1]["belum"], 1)
        self.assertEqual(chat_wa.jumlah_belum_dibaca(), 2)
        self.assertEqual([p["teks"] for p in chat_wa.percakapan("6281")], ["Promo", "Info dong"])
        self.assertEqual(chat_wa.tandai_dibaca("6281"), 1)
        self.assertEqual(chat_wa.jumlah_belum_dibaca(), 1)

    def test_penerima_blast(self):
        self.assertFalse(chat_wa.penerima_blast("6281234567890"))
        status_wa.tandai("6281234567890", "simulasi")
        self.assertFalse(chat_wa.penerima_blast("6281234567890"))
        status_wa.tandai("6281234567890", "terkirim")
        self.assertTrue(chat_wa.penerima_blast("6281234567890"))
        chat_wa.simpan("6281299998888", "keluar", "uji")
        self.assertTrue(chat_wa.penerima_blast("6281299998888"))


class PesanMasukTests(_Lingkungan):
    def setUp(self):
        super().setUp()
        self.gw = NeonizeGateway(sesi=Path(self.tmp.name) / "sesi.sqlite3", buat_client=FakeClient)
        status_wa.tandai("6281234567890", "terkirim")

    def test_balasan_penerima_disimpan(self):
        self.gw._on_message(None, _event(ts=1765950000))
        self.gw._on_message(None, _event())  # dikirim ulang whatsmeow: tidak dobel
        p = chat_wa.percakapan("6281234567890")
        self.assertEqual(len(p), 1)
        self.assertEqual((p[0]["arah"], p[0]["teks"], p[0]["dibaca"]), ("masuk", "Halo kak", 0))

    def test_lid_memakai_nomor_alternatif(self):
        self.gw._on_message(None, _event(lid=True))
        self.assertEqual(len(chat_wa.percakapan("6281234567890")), 1)

    def test_dari_hp_sendiri_dicatat_keluar(self):
        self.gw._on_message(None, _event(dari_saya=True, id_pesan="OUT1"))
        self.assertEqual(chat_wa.percakapan("6281234567890")[0]["arah"], "keluar")

    def test_diabaikan(self):
        self.gw._on_message(None, _event(nomor="6281300000000", id_pesan="A"))  # bukan penerima blast
        self.gw._on_message(None, _event(grup=True, id_pesan="B"))
        ev = _event(id_pesan="C")
        ev.Message.Clear()
        ev.Message.reactionMessage.text = "👍"
        self.gw._on_message(None, ev)
        self.assertEqual(chat_wa.daftar_percakapan(), [])

    def test_jenis_media(self):
        ev = _event(id_pesan="D")
        ev.Message.Clear()
        ev.Message.imageMessage.caption = "ini fotonya"
        self.gw._on_message(None, ev)
        ev = _event(id_pesan="E")
        ev.Message.Clear()
        ev.Message.stickerMessage.mimetype = "image/webp"
        self.gw._on_message(None, ev)
        p = chat_wa.percakapan("6281234567890")
        self.assertEqual([(x["jenis"], x["teks"]) for x in p],
                         [("gambar", "ini fotonya"), ("lainnya", neonize_gw.TIDAK_DIDUKUNG)])

    def test_error_tidak_bocor(self):
        with mock.patch.object(chat_wa, "simpan", side_effect=RuntimeError("db rusak")):
            self.gw._on_message(None, _event())  # tidak raise

    def test_blast_dan_kirim_uji_tercatat_keluar(self):
        client = FakeClient(terdaftar=("6281299998888",))
        gw = NeonizeGateway(sesi=Path(self.tmp.name) / "sesi2.sqlite3", buat_client=lambda: client)
        gw.hubungkan()
        gw._on_connected(client, None)
        self.addCleanup(gw.berhenti)
        ok, teks = RunnerWA(gateway_factory=lambda: gw).kirim_uji("6281299998888", teks="Halo {nama}")
        self.assertTrue(ok, teks)
        p = chat_wa.percakapan("6281299998888")
        self.assertEqual((p[0]["id"], p[0]["arah"], p[0]["teks"]), ("MSG1", "keluar", "Halo Budi"))


class KotakMasukRouteTests(_Lingkungan):
    def setUp(self):
        super().setUp()
        self.app = create_app()
        self.c = self.app.test_client()
        status_wa.tandai("6281234567890", "terkirim")
        chat_wa.simpan("6281234567890", "masuk", "Mau <b>info</b>", id_pesan="M1")

    def test_halaman_daftar_dan_chat(self):
        self.assertIn("Kotak Masuk", self.c.get("/wa/masuk").get_data(as_text=True))
        r = self.c.get("/wa/masuk?nomor=081234567890")
        self.assertEqual(r.status_code, 200)
        self.assertIn("SSB Garuda", r.get_data(as_text=True))
        daftar = self.c.get("/partials/wa/masuk/daftar").get_data(as_text=True)
        self.assertIn("SSB Garuda", daftar)
        self.assertIn("1</span>", self.c.get("/partials/wa/masuk/badge").get_data(as_text=True))
        chat = self.c.get("/partials/wa/masuk/chat/6281234567890").get_data(as_text=True)
        self.assertIn("Mau &lt;b&gt;info&lt;/b&gt;", chat)  # teks penerima di-escape
        self.assertEqual(chat_wa.jumlah_belum_dibaca(), 0)
        self.assertNotIn("nav-badge\"", self.c.get("/partials/wa/masuk/badge").get_data(as_text=True))
        self.assertEqual(self.c.get("/partials/wa/masuk/chat/6281300000000").status_code, 404)

    def test_badge_tidak_mewarisi_swap_halaman(self):
        html = self.c.get("/wa").get_data(as_text=True)
        badge = re.search(r'<span class="nav-badge-wrap"[^>]*>', html).group(0)
        for attr in ('hx-target="this"', 'hx-push-url="false"', 'hx-select=".nav-badge-isi"', 'hx-swap="innerHTML"'):
            self.assertIn(attr, badge)
        self.assertIn('class="nav-badge-isi"', self.c.get("/partials/wa/masuk/badge").get_data(as_text=True))

    def test_hanya_lihat(self):
        html = self.c.get("/wa/masuk?nomor=6281234567890").get_data(as_text=True)
        self.assertNotIn("<textarea", html)
        self.assertNotIn("/balas", html)
        r = self.c.post("/wa/masuk/6281234567890/balas", data={"teks": "Halo"}, headers=HTMX)
        self.assertIn(r.status_code, (404, 405))
