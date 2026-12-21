"""Tes halaman Pengaturan (akun SMTP). Memakai .env sementara dan SMTP tiruan."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from dotenv import dotenv_values

from talentalab import config, pengaturan
from talentalab.web import create_app

HX = {"HX-Request": "true"}
RAHASIA = "rahasia'lama"


class PengaturanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env = Path(tmp.name) / ".env"
        self.env.write_text("# komentar\nAPI_KEY=abc\nSMTP_PASS=lama\n", encoding="utf-8")
        for nama, nilai in (("ENV_FILE", self.env), ("SMTP_HOST", "smtp.gmail.com"), ("SMTP_PORT", 587),
                            ("SMTP_USER", "lama@example.com"), ("SMTP_PASS", RAHASIA),
                            ("SENDER_NAME", "Lama"), ("SMTP_FROM", ""), ("UNSUBSCRIBE_EMAIL", "lama@example.com"),
                            ("CONTENT_FILE", Path(tmp.name) / "konten.json"), ("WA_NUMBER", "081200000000")):
            p = mock.patch.object(config, nama, nilai)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict(os.environ)
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("UNSUBSCRIBE_EMAIL", None)
        self.client = create_app().test_client()

    def _form(self, **ubah):
        return {"host": "smtp.gmail.com", "port": "587", "user": "baru@example.com",
                "nama": "Tim Baru", "password": "", **ubah}

    def _post(self, url, data):
        return self.client.post(url, data=data, headers=HX)

    def test_halaman_tidak_membocorkan_password(self):
        html = self.client.get("/pengaturan").get_data(as_text=True)
        self.assertIn("sudah tersimpan", html)
        self.assertNotIn("rahasia", html)

    def test_simpan_password_kosong_memakai_yang_lama(self):
        resp = self._post("/pengaturan", self._form())
        self.assertEqual(resp.headers["HX-Redirect"], "/pengaturan?tersimpan=1")
        isi = dotenv_values(self.env)
        self.assertEqual(isi["SMTP_PASS"], RAHASIA)
        self.assertEqual(isi["SMTP_USER"], "baru@example.com")
        self.assertEqual(isi["API_KEY"], "abc")
        self.assertIn("# komentar", self.env.read_text(encoding="utf-8"))
        self.assertEqual(self.env.stat().st_mode & 0o777, 0o600)
        # Proses pengirim mewarisi os.environ, jadi harus ikut berubah
        self.assertEqual(os.environ["SMTP_USER"], "baru@example.com")
        self.assertEqual(config.UNSUBSCRIBE_EMAIL, "baru@example.com")

    def test_simpan_alamat_from(self):
        self._post("/pengaturan", self._form(dari="info@talentalab.biz.id"))
        self.assertEqual(dotenv_values(self.env)["SMTP_FROM"], "info@talentalab.biz.id")
        self.assertEqual(config.SMTP_FROM, "info@talentalab.biz.id")
        self.assertEqual(config.UNSUBSCRIBE_EMAIL, "info@talentalab.biz.id")
        self.assertIn('value="info@talentalab.biz.id"', self.client.get("/pengaturan").get_data(as_text=True))
        resp = self._post("/pengaturan", self._form(dari="a@b.c, x@y.z"))
        self.assertIn("Alamat From tidak valid", resp.get_data(as_text=True))
        self._post("/pengaturan", self._form(dari=""))
        self.assertEqual(config.SMTP_FROM, "")

    def test_password_baru_spasi_dibuang(self):
        self._post("/pengaturan", self._form(password="abcd efgh ijkl mnop"))
        self.assertEqual(dotenv_values(self.env)["SMTP_PASS"], "abcdefghijklmnop")

    def test_ganti_server_wajib_ketik_password(self):
        with mock.patch.object(pengaturan, "buka_smtp") as buka:
            for url in ("/pengaturan", "/pengaturan/tes"):
                for ubah in ({"host": "jahat.example.com"}, {"port": "2525"}):
                    resp = self._post(url, self._form(**ubah))
                    self.assertIn("ketik ulang password", resp.get_data(as_text=True))
            buka.assert_not_called()
        self.assertEqual(dotenv_values(self.env)["SMTP_PASS"], "lama")

    def test_isian_tidak_valid_ditolak(self):
        for ubah in ({"user": "bukan-email"}, {"port": "0"}, {"nama": "A\nB"}, {"host": ""}):
            self._post("/pengaturan", self._form(**ubah))
        self.assertEqual(dotenv_values(self.env)["SMTP_PASS"], "lama")

    def test_tes_koneksi_tidak_menyimpan(self):
        with mock.patch.object(pengaturan, "buka_smtp") as buka:
            resp = self._post("/pengaturan/tes", self._form(password="baru"))
        self.assertIn("berhasil", resp.get_data(as_text=True))
        buka.assert_called_once_with("smtp.gmail.com", 587, "baru@example.com", "baru")
        self.assertEqual(config.SMTP_USER, "lama@example.com")
        with mock.patch.object(pengaturan, "buka_smtp", side_effect=OSError("ditolak")):
            resp = self._post("/pengaturan/tes", self._form())
        self.assertIn("Koneksi gagal", resp.get_data(as_text=True))

    def test_email_tes(self):
        with mock.patch.object(pengaturan, "buka_smtp") as buka:
            self._post("/pengaturan/email-tes", {"tujuan": "a@example.com, b@example.com"})
            buka.assert_not_called()
            resp = self._post("/pengaturan/email-tes", {"tujuan": "a@example.com"})
        self.assertIn("terkirim", resp.get_data(as_text=True))
        self.assertEqual(buka.return_value.sendmail.call_args[0][1], ["a@example.com"])

    def test_email_tes_pilih_template(self):
        from talentalab import pustaka
        tmpl_dir = config.CONTENT_FILE.parent / "templates"
        with mock.patch.object(config, "TEMPLATE_KONTEN_DIR", tmpl_dir):
            doc = pustaka.muat("")
            doc["subject"] = "Subjek Template Promo"
            tid = pustaka.buat("Promo Desember", doc)
            self.assertIn("Promo Desember", self.client.get("/pengaturan").get_data(as_text=True))
            with mock.patch.object(pengaturan, "buka_smtp") as buka:
                resp = self._post("/pengaturan/email-tes", {"tujuan": "a@example.com", "template": tid})
                self.assertIn("Promo Desember", resp.get_data(as_text=True))
                isi = buka.return_value.sendmail.call_args[0][2]
                self.assertIn("Subjek Template Promo", isi)
                buka.reset_mock()
                resp = self._post("/pengaturan/email-tes", {"tujuan": "a@example.com", "template": "sudah-dihapus"})
                self.assertIn("tidak ditemukan", resp.get_data(as_text=True))
                buka.assert_not_called()

    def test_halaman_preview_pilih_template(self):
        from talentalab import pustaka
        tmpl_dir = config.CONTENT_FILE.parent / "templates"
        with mock.patch.object(config, "TEMPLATE_KONTEN_DIR", tmpl_dir):
            tid = pustaka.buat("Promo Desember", pustaka.muat(""))
            html = self.client.get("/pratinjau").get_data(as_text=True)
            self.assertIn("Promo Desember", html)
            self.assertIn('src="/preview"', html)
            html = self.client.get(f"/pratinjau?template={tid}").get_data(as_text=True)
            self.assertIn(f'src="/preview?template={tid}"', html)
            # Bingkai email: subjek dan pengirim ikut tampil, satu baris toolbar dengan mode Desktop/Mobile
            self.assertIn("pratinjau-meta", html)
            self.assertIn("Subjek", html)
            self.assertIn(f"&lt;{config.SMTP_FROM or config.SMTP_USER}&gt;", html)
            self.assertIn('name="pratinjau-mode"', html)
            # Template tidak dikenal kembali ke Utama, tidak masuk ke atribut src
            html = self.client.get('/pratinjau?template="><script>').get_data(as_text=True)
            self.assertIn('src="/preview"', html)
            self.assertNotIn("<script>", html.split("pratinjau-iframe")[1][:200])

    def test_csrf(self):
        for url in ("/pengaturan", "/pengaturan/tes", "/pengaturan/email-tes"):
            self.assertEqual(self.client.post(url, data={}).status_code, 403)


if __name__ == "__main__":
    unittest.main()
