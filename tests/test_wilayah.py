"""Daftar wilayah, pembakuan nama, dan pemakaiannya di Tambah SSB, Import CSV, dan Jadwal."""

import threading
import unittest
from http.server import HTTPServer
from unittest import mock

from talentalab import config, csv_import, excel, wilayah
from talentalab.web import create_app
from tests.test_api_integration import HTMX_HEADERS, VALID_KEY, _FakeApiState, _make_handler


class WilayahTests(unittest.TestCase):
    def test_jumlah_daftar_dan_nama_unik(self):
        d = wilayah.daftar()
        semua = [n for daftar in d.values() for n in daftar]
        self.assertEqual(len(d), 38)
        self.assertEqual(sum(n.startswith("Kabupaten ") for n in semua), 416)
        self.assertEqual(sum(n.startswith("Kota ") for n in semua), 98)
        self.assertEqual(len(semua), 514)

    def test_setiap_nama_baku_kembali_ke_dirinya(self):
        for p, daftar in wilayah.daftar().items():
            self.assertEqual(wilayah.cari_provinsi(p), p)
            for nama in daftar:
                self.assertEqual(wilayah.cari_daerah(nama, p), nama)

    def test_pembetulan_otomatis(self):
        for masukan, hasil in (
            (("jabar", "kab. bandung"), ("Jawa Barat", "Kabupaten Bandung")),
            (("  Jawa   Barat ", "KOTA BANDUNG"), ("Jawa Barat", "Kota Bandung")),
            (("Jawa Barat", "Kab.Garut"), ("Jawa Barat", "Kabupaten Garut")),
            (("Jawa Barat", "garut"), ("Jawa Barat", "Kabupaten Garut")),
            (("Jakarta", "Kota Administrasi Jakarta Selatan"), ("DKI Jakarta", "Kota Jakarta Selatan")),
            (("D.I. Yogyakarta", "Sleman"), ("DI Yogyakarta", "Kabupaten Sleman")),
            (("Kalimantan Tengah", "Kota Waringin Barat"), ("Kalimantan Tengah", "Kabupaten Kotawaringin Barat")),
        ):
            self.assertEqual(wilayah.normalisasi(*masukan), hasil, masukan)

    def test_ditolak_dengan_alasan(self):
        for masukan, pesan in (
            (("Jawa Barat", "Bandung"), "ada dua"),
            (("Jawa Barrat", "Kota Bandung"), "tidak dikenal"),
            (("Jawa Timur", "Kota Bandung"), "tidak ada di provinsi"),
            (("Jawa Barat", "Kota Garut"), "Maksud Anda Kabupaten Garut"),
        ):
            with self.assertRaisesRegex(ValueError, pesan):
                wilayah.normalisasi(*masukan)

    def test_import_csv_membakukan_dan_mengenali_data_lama(self):
        baris = [
            (2, {"nama_ssb": "SSB A", "kota_kab": "garut", "provinsi": "jabar"}),
            (3, {"nama_ssb": "SSB Lama", "kota_kab": "Kota Bandung", "provinsi": "Jawa Barat"}),
            (4, {"nama_ssb": "SSB B", "kota_kab": "Bandung", "provinsi": "Jawa Barat"}),
            (5, {"nama_ssb": "SSB Garut", "kota_kab": "Kabupaten Garut", "provinsi": "Jawa Barat"}),
        ]
        lama = [
            {"nama_ssb": "SSB Lama", "kota": "Bandung", "provinsi": "Jawa Barat"},
            {"nama_ssb": "SSB Garut", "kota": "garut", "provinsi": "Jawa Barat"},
        ]
        hasil = csv_import.periksa(baris, lama)
        self.assertEqual([(r["provinsi"], r["kota_kab"]) for r in hasil["siap"]], [("Jawa Barat", "Kabupaten Garut")])
        self.assertEqual([d["baris"] for d in hasil["dilewati"]], [3, 5])
        self.assertEqual([b["baris"] for b in hasil["bermasalah"]], [4])


class WilayahRouteTests(unittest.TestCase):
    def setUp(self):
        self.state = _FakeApiState()
        holder = {}
        self.server = HTTPServer(("127.0.0.1", 0), _make_handler(self.state, holder))
        holder["url"] = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        for patch in (
            mock.patch.object(config, "DATA_SOURCE", "api"),
            mock.patch.object(config, "API_BASE_URL", holder["url"]),
            mock.patch.object(config, "API_KEY", VALID_KEY),
            mock.patch.object(config, "DASHBOARD_PASSWORD", ""),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        excel.hapus_cache_api()
        self.client = create_app().test_client()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        excel.hapus_cache_api()

    def _tambah(self, provinsi, kota):
        data = {"nama_ssb": "SSB Uji", "provinsi": provinsi, "kota_kab": kota}
        return self.client.post("/api/ssb", data=data, headers=HTMX_HEADERS).get_data(as_text=True)

    def test_tambah_ssb_divalidasi_di_server(self):
        jumlah = len(self.state.records)
        for provinsi, kota in (("Jawa Barat", "Bandung"), ("Ngawur", "Kota Bandung"), ("", "")):
            self.assertIn("toast-err", self._tambah(provinsi, kota))
        self.assertEqual(len(self.state.records), jumlah)
        self.assertNotIn("toast-err", self._tambah("jabar", "kab. bandung"))
        self.assertEqual(self.state.records[-1]["kota_kab"], "Kabupaten Bandung")
        self.assertEqual(self.state.records[-1]["provinsi"], "Jawa Barat")

    def test_halaman_memuat_dropdown(self):
        penerima = self.client.get("/penerima").get_data(as_text=True)
        self.assertIn('<select name="provinsi" id="ssb-provinsi"', penerima)
        self.assertIn("Kabupaten Kepulauan Seribu", penerima)
        jadwal = self.client.get("/jadwal").get_data(as_text=True)
        self.assertIn('<select name="kota" id="jadwal-kota"', jadwal)
        self.assertIn("data-filter-jadwal", jadwal)


if __name__ == "__main__":
    unittest.main()
