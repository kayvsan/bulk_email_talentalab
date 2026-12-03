"""Unit tests untuk model bagian email (talentalab.content), email_builder, dan editor /konten."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from talentalab import config, content, email_builder
from talentalab.config import ConfigError
from talentalab.web import create_app

HTMX_HEADERS = {"HX-Request": "true"}


class KontenBagianTests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.content_file = Path(self.tmp_dir.name) / "konten.json"

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_default_konten_structure(self):
        doc = content.muat(self.content_file)
        self.assertEqual(doc["versi"], 2)
        jenis_list = [b["jenis"] for b in doc["bagian"]]
        self.assertEqual(jenis_list, ["badge", "judul", "teks", "kartu", "tombol", "teks"])
        self.assertIn("{unsub}", doc["footer"])

    def test_tambah_hapus_urutan_tersimpan_dan_tampil_di_email(self):
        doc = content.default_konten()
        # Hapus badge, tambah poin & garis, pindah poin ke urutan pertama
        doc["bagian"] = [
            {"jenis": "poin", "isi": "Poin **Alpha**\nPoin Beta"},
            {"jenis": "garis"},
            {"jenis": "judul", "baris": "Baris Satu\nBaris Dua"},
            {
                "jenis": "kartu",
                "items": [
                    {"label": "01", "judul": "Kartu Tunggal", "isi": "Isi kartu ganjil", "sorot": True},
                ],
            },
            {
                "jenis": "tombol",
                "items": [
                    {"label": "Buka Situs", "link": "{website}/demo", "gaya": "utama"},
                ],
            },
        ]
        self.assertTrue(content.simpan(doc, self.content_file))
        self.assertTrue(self.content_file.exists())

        loaded = content.muat(self.content_file)
        self.assertEqual([b["jenis"] for b in loaded["bagian"]], ["poin", "garis", "judul", "kartu", "tombol"])

        with mock.patch.object(config, "CONTENT_FILE", self.content_file):
            msg = email_builder.buat_email("Budi", "budi@example.com", "SSB Garuda", "Bandung")
            parts = {
                p.get_content_type(): p.get_payload(decode=True).decode("utf-8")
                for p in msg.walk()
                if not p.is_multipart()
            }
            html_body = parts["text/html"]
            txt_body = parts["text/plain"]

            # Urutan poin harus muncul sebelum judul, badge sudah terhapus
            self.assertNotIn("Football development platform", html_body)
            self.assertIn('<b style="color:#FFFFFF;">Alpha</b>', html_body)
            self.assertLess(html_body.index("Poin Beta"), html_body.index("Baris Satu"))
            self.assertIn("Kartu Tunggal", html_body)
            self.assertIn("Buka Situs", html_body)
            self.assertIn("- Poin Alpha", txt_body)
            self.assertIn("---", txt_body)

    def test_escape_script_dan_markdown(self):
        doc = content.default_konten()
        doc["bagian"][2]["isi"] = "Tes <script>alert(1)</script> & **tulisan tebal**\nBaris baru"
        content.simpan(doc, self.content_file)

        with mock.patch.object(config, "CONTENT_FILE", self.content_file):
            msg = email_builder.buat_email("<b>Budi</b>", "budi@example.com", "SSB Garuda", "Bandung")
            parts = {
                p.get_content_type(): p.get_payload(decode=True).decode("utf-8")
                for p in msg.walk()
                if not p.is_multipart()
            }
            self.assertNotIn("<script>", parts["text/html"])
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", parts["text/html"])
            self.assertIn('<b style="color:#FFFFFF;">tulisan tebal</b>', parts["text/html"])
            self.assertIn("<br>", parts["text/html"])
            self.assertNotIn("**tulisan tebal**", parts["text/plain"])
            self.assertIn("tulisan tebal", parts["text/plain"])

    def test_validasi_link_javascript_ditolak(self):
        doc = content.default_konten()
        doc["bagian"][4]["items"][0]["link"] = "javascript:alert(1)"
        with self.assertRaises(ConfigError):
            content.simpan(doc, self.content_file)

        # Link valid saat disimpan ({website}), tapi berubah jadi javascript: saat interpolasi
        doc_ws = content.default_konten()
        doc_ws["bagian"][4]["items"][1]["link"] = "{website}"
        content.simpan(doc_ws, self.content_file)
        with (
            mock.patch.object(config, "CONTENT_FILE", self.content_file),
            mock.patch.object(config, "WEBSITE_URL", "javascript:alert(1)"),
        ):
            with self.assertRaises(ConfigError):
                email_builder.buat_email("Budi", "budi@example.com")

    def test_validasi_footer_batas_bagian_dan_jenis(self):
        # Footer tanpa {unsub} ditolak
        doc = content.default_konten()
        doc["footer"] = "Terima kasih telah membaca email ini."
        with self.assertRaises(ConfigError):
            content.simpan(doc, self.content_file)

        # Lebih dari 30 bagian ditolak
        doc = content.default_konten()
        doc["bagian"] = [{"jenis": "garis"}] * (content.MAKS_BAGIAN + 1)
        with self.assertRaises(ConfigError):
            content.simpan(doc, self.content_file)

        # Jenis tidak dikenal ditolak
        doc = content.default_konten()
        doc["bagian"] = [{"jenis": "video", "src": "https://example.com"}]
        with self.assertRaises(ConfigError):
            content.simpan(doc, self.content_file)

        # Batas item kartu (0 atau 9) dan tombol (0 atau 4)
        doc = content.default_konten()
        doc["bagian"][3]["items"] = []
        with self.assertRaises(ConfigError):
            content.simpan(doc, self.content_file)

        doc = content.default_konten()
        doc["bagian"][4]["items"] = [{"label": "A", "link": "https://example.com", "gaya": "utama"}] * 4
        with self.assertRaises(ConfigError):
            content.simpan(doc, self.content_file)

    def test_konversi_format_lama(self):
        legacy = {
            "badge_label": "PROMO",
            "headline_1": "Bangun",
            "kartu1_judul": "Profil Lengkap",
            "tombol_wa": "Chat WA",
            "footer_text": "Hubungi {unsub} untuk berhenti.",
        }
        self.content_file.write_text(json.dumps(legacy), encoding="utf-8")
        loaded = content.muat(self.content_file)
        self.assertEqual(loaded["versi"], 2)
        self.assertEqual(loaded["bagian"][0]["tag"], "PROMO")
        self.assertTrue(loaded["bagian"][1]["baris"].startswith("Bangun\n"))
        self.assertEqual(loaded["bagian"][3]["items"][0]["judul"], "Profil Lengkap")
        self.assertEqual(loaded["bagian"][4]["items"][0]["label"], "Chat WA")
        self.assertEqual(loaded["footer"], "Hubungi {unsub} untuk berhenti.")

    def test_tema_tersimpan_dan_validasi(self):
        # Hanya ganti warna (konten lain default) tetap harus tersimpan
        doc = content.default_konten()
        doc["tema"] = "light"
        content.simpan(doc, self.content_file)
        self.assertEqual(content.muat(self.content_file)["tema"], "light")

        # File lama tanpa field tema = dark
        del doc["tema"]
        self.content_file.write_text(json.dumps(doc), encoding="utf-8")
        self.assertEqual(content.muat(self.content_file)["tema"], "dark")

        doc["tema"] = "neon"
        with self.assertRaises(ConfigError):
            content.simpan(doc, self.content_file)

    def test_tema_terang_tanpa_warna_gelap_tertinggal(self):
        doc = content.default_konten()
        doc["bagian"] += [{"jenis": "poin", "isi": "Poin **A**"}, {"jenis": "garis"}]
        content.simpan(doc, self.content_file)
        with mock.patch.object(config, "CONTENT_FILE", self.content_file):
            for tema in ("light", "custom"):
                out = email_builder.render_html("Budi", tema=tema)
                self.assertIn('content="light"', out)
                for warna_gelap in ("color:#C3CBC5", "background:#141815", "#252B26", "color:#C8FF2E"):
                    self.assertNotIn(warna_gelap, out, tema)

    def test_warna_custom_tersimpan_dan_dipakai(self):
        doc = content.default_konten()
        doc["tema"] = "custom"
        doc["warna"] = {"latar": "#102030", "teks": "#fafafa", "aksen": "#ff8800", "kartu": "#ffffff"}
        content.simpan(doc, self.content_file)
        self.assertEqual(content.muat(self.content_file)["warna"]["teks"], "#FAFAFA")
        with mock.patch.object(config, "CONTENT_FILE", self.content_file):
            out = email_builder.render_html("Budi")
            self.assertIn('bgcolor="#102030"', out)
            self.assertIn("background:#FF8800", out)
            # Teks putih tidak terbaca di kartu putih, jadi teks kartu menjadi hitam
            self.assertIn("color:#000000; font-size:16px; font-weight:700; margin:6px 0 4px", out)
            client = create_app().test_client()
            self.assertIn('bgcolor="#334455"', client.get("/preview?latar=%23334455").get_data(as_text=True))
            jahat = client.get('/preview?latar=%22%3E%3Cscript%3E').get_data(as_text=True)
            self.assertNotIn("<script>", jahat)
        self.assertEqual(content.muat(self.content_file)["warna"]["latar"], "#102030")

    def test_preview_tema_tidak_menyimpan(self):
        with mock.patch.object(config, "CONTENT_FILE", self.content_file):
            client = create_app().test_client()
            self.assertIn('bgcolor="#FFF8EC"', client.get("/preview?tema=custom").get_data(as_text=True))
            self.assertIn('bgcolor="#0A0D0B"', client.get("/preview?tema=neon").get_data(as_text=True))
            self.assertFalse(self.content_file.exists())

    def test_muat_corrupt_json_throws_config_error(self):
        self.content_file.write_text("{corrupt: json-format", encoding="utf-8")
        with self.assertRaises(ConfigError):
            content.muat(self.content_file)

    def test_footer_link_unsubscribe(self):
        with (
            mock.patch.object(config, "CONTENT_FILE", self.content_file),
            mock.patch.object(config, "UNSUBSCRIBE_EMAIL", "unsub@talentalab.biz.id"),
        ):
            html_out = email_builder.render_html("Budi")
            self.assertIn(
                '<a href="mailto:unsub@talentalab.biz.id?subject=Unsubscribe" style="color:#C8FF2E;">unsub@talentalab.biz.id</a>',
                html_out,
            )

    def test_subject_semua_placeholder(self):
        doc = content.default_konten()
        doc["subject"] = "{nama} - {nama_ssb} ({kota}, {provinsi}) dari {pengirim}"
        content.simpan(doc, self.content_file)
        with (
            mock.patch.object(config, "CONTENT_FILE", self.content_file),
            mock.patch.object(config, "SENDER_NAME", "Tim TL"),
        ):
            msg = email_builder.buat_email("Budi", "b@example.com", "SSB Garuda", "Bandung", "Jawa Barat")
            self.assertEqual(msg["Subject"], "Budi - SSB Garuda (Bandung, Jawa Barat) dari Tim TL")

    def test_dashboard_routes_konten_dan_file_rusak(self):
        with (
            mock.patch.object(config, "CONTENT_FILE", self.content_file),
            mock.patch.object(config, "DATA_SOURCE", "api"),
        ):
            app = create_app()
            client = app.test_client()

            # GET /konten
            resp = client.get("/konten")
            self.assertEqual(resp.status_code, 200)
            self.assertIn("Editor Bagian Email", resp.get_data(as_text=True))

            # POST /konten tanpa HX-Request ditolak 403 (CSRF)
            self.assertEqual(client.post("/konten", data={"data": "{}"}).status_code, 403)

            # POST /konten JSON tidak valid dibalas toast error
            bad = client.post("/konten", data={"data": "{bukan-json"}, headers=HTMX_HEADERS)
            self.assertEqual(bad.status_code, 200)
            self.assertIn("tidak valid", bad.get_data(as_text=True))

            # POST /konten valid tersimpan + HX-Trigger kontenUpdated
            doc = content.default_konten()
            doc["bagian"].append({"jenis": "garis"})
            post_ok = client.post("/konten", data={"data": json.dumps(doc)}, headers=HTMX_HEADERS)
            self.assertEqual(post_ok.status_code, 200)
            self.assertIn("kontenUpdated", post_ok.headers.get("HX-Trigger", ""))
            self.assertEqual(len(content.muat(self.content_file)["bagian"]), 7)

            # POST /konten/reset
            reset_ok = client.post("/konten/reset", headers=HTMX_HEADERS)
            self.assertEqual(reset_ok.status_code, 200)
            self.assertEqual(reset_ok.headers.get("HX-Refresh"), "true")
            self.assertFalse(self.content_file.exists())

            # File rusak -> GET /konten tetap 200 dengan pesan error
            self.content_file.write_text("{rusak", encoding="utf-8")
            resp_err = client.get("/konten")
            self.assertEqual(resp_err.status_code, 200)
            self.assertIn("File konten rusak", resp_err.get_data(as_text=True))

    def test_dashboard_routes_konten_ditolak_saat_running(self):
        with (
            mock.patch.object(config, "CONTENT_FILE", self.content_file),
            mock.patch("talentalab.web.runner.Runner.berjalan", return_value=True),
        ):
            app = create_app()
            client = app.test_client()
            doc = content.default_konten()
            resp = client.post("/konten", data={"data": json.dumps(doc)}, headers=HTMX_HEADERS)
            self.assertEqual(resp.status_code, 200)
            self.assertIn("Tidak dapat mengubah konten", resp.get_data(as_text=True))

            resp_reset = client.post("/konten/reset", headers=HTMX_HEADERS)
            self.assertEqual(resp_reset.status_code, 200)
            self.assertIn("Tidak dapat mereset konten", resp_reset.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
