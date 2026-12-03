"""Tes pustaka template tersimpan dan pemilihannya saat kirim/jadwal."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from talentalab import config, content, email_builder, pustaka, scheduler, sender
from talentalab.config import ConfigError
from talentalab.web import create_app
from talentalab.web.runner import Runner

HX = {"HX-Request": "true"}


class TemplateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        for nama, nilai in (("CONTENT_FILE", d / "konten.json"), ("JADWAL_FILE", d / "jadwal.json"),
                            ("TEMPLATE_KONTEN_DIR", d / "templates"), ("DATA_SOURCE", "api")):
            p = mock.patch.object(config, nama, nilai)
            p.start()
            self.addCleanup(p.stop)

    def _doc(self, subject):
        doc = content.default_konten()
        doc["subject"] = subject
        return doc

    def test_buat_simpan_daftar_hapus(self):
        tid = pustaka.buat("Promo Ramadan", content.default_konten())
        self.assertEqual(tid, "promo-ramadan")
        # Template yang isinya sama dengan default tetap disimpan
        self.assertEqual(pustaka.daftar(), [{"id": tid, "nama": "Promo Ramadan"}])
        pustaka.simpan(tid, self._doc("Baru"))
        self.assertEqual(pustaka.muat(tid)["subject"], "Baru")
        self.assertEqual(pustaka.nama_template(tid), "Promo Ramadan")
        self.assertFalse(config.CONTENT_FILE.exists())
        for nama in ("", "promo ramadan", "Utama", "!!!"):
            with self.assertRaises(ConfigError):
                pustaka.buat(nama, content.default_konten())
        pustaka.hapus(tid)
        self.assertEqual(pustaka.daftar(), [])

    def test_id_berbahaya_atau_hilang_ditolak(self):
        for tid in ("../konten", "a/b", "A", "tidak-ada"):
            with self.assertRaises(ConfigError):
                pustaka.muat(tid)
        ok, teks = Runner().mulai_kirim("dry", template="tidak-ada")
        self.assertFalse(ok)
        self.assertIn("tidak ditemukan", teks)

    def test_cli_memakai_template_terpilih(self):
        tid = pustaka.buat("Pengingat", self._doc("Subject Pengingat"))
        utama = config.CONTENT_FILE
        terpakai = []

        def palsu(**kwargs):
            terpakai.append(email_builder.buat_email("Budi", "b@example.com")["Subject"])

        with mock.patch.object(sender, "kirim_semua_api", side_effect=palsu), \
                mock.patch.object(sender, "get_wa_link"):
            sender.main(["--dry-run", "--source", "api", "--template", tid])
        self.assertEqual(terpakai, ["Subject Pengingat"])
        self.assertEqual(config.CONTENT_FILE, utama)
        with self.assertRaises(SystemExit):
            sender.main(["--dry-run", "--template", "tidak-ada"])

    def test_route_dashboard(self):
        client = create_app().test_client()
        resp = client.post("/konten/template", headers=HX,
                           data={"nama": "Promo", "data": json.dumps(self._doc("Subject Promo"))})
        self.assertEqual(resp.headers["HX-Redirect"], "/konten?template=promo")
        self.assertIn("Subject Promo", client.get("/konten?template=promo").get_data(as_text=True))
        self.assertEqual(client.get("/konten?template=hilang").status_code, 302)
        for url in ("/operasional", "/jadwal"):
            self.assertIn('value="promo"', client.get(url).get_data(as_text=True))

        client.post("/konten?template=promo", headers=HX, data={"data": json.dumps(self._doc("Revisi"))})
        self.assertEqual(pustaka.muat("promo")["subject"], "Revisi")
        self.assertFalse(config.CONTENT_FILE.exists())

        # Template yang dipakai jadwal tidak boleh dihapus
        jadwal = {"nama": "Pagi", "jam": "09:00", "hari": ["0"], "jumlah": "1",
                  "jeda_min": "5", "jeda_max": "10", "template": "promo"}
        client.post("/jadwal", headers=HX, data=jadwal)
        self.assertEqual(scheduler.muat()[0]["template"], "promo")
        self.assertIn("Promo", client.get("/partials/jadwal").get_data(as_text=True))
        resp = client.post("/konten/template/promo/hapus", headers=HX)
        self.assertIn("masih dipakai", resp.get_data(as_text=True))
        scheduler.hapus(scheduler.muat()[0]["id"])
        client.post("/konten/template/promo/hapus", headers=HX)
        self.assertEqual(pustaka.daftar(), [])

        # Jadwal tidak bisa menunjuk template yang tidak ada
        resp = client.post("/jadwal", headers=HX, data=jadwal)
        self.assertIn("tidak ditemukan", resp.get_data(as_text=True))
        self.assertEqual(scheduler.muat(), [])


if __name__ == "__main__":
    unittest.main()
