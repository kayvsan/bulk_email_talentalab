"""Unit tests untuk talentalab.csv_import dan route import CSV dengan server API palsu."""

import io
import json
import threading
import unittest
from http.server import HTTPServer
from unittest import mock

from talentalab import config, csv_import, excel
from talentalab.web import create_app
from tests.test_api_integration import HTMX_HEADERS, VALID_KEY, _FakeApiState, _make_handler


class CsvImportUnitTests(unittest.TestCase):
    def test_buat_format_dan_baris_contoh_dilewati(self):
        raw = csv_import.buat_format()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        rows = csv_import.baca_csv(raw)
        self.assertEqual(len(rows), 1)
        hasil = csv_import.periksa(rows, [])
        self.assertEqual(len(hasil["siap"]), 0)
        self.assertEqual(len(hasil["dilewati"]), 1)
        self.assertIn("example.com", hasil["dilewati"][0]["alasan"])

    def test_pemisah_koma_dan_titik_koma_serta_cp1252(self):
        csv_comma = (
            "NAMA_SSB,Kota_Kab,PROVINSI,email,wa\n"
            "SSB Elang,Kota Malang,Jawa Timur,elang@mail.com,81234567890\n"
        ).encode("utf-8")
        rows_c = csv_import.baca_csv(csv_comma)
        self.assertEqual(len(rows_c), 1)
        hasil_c = csv_import.periksa(rows_c, [])
        self.assertEqual(len(hasil_c["siap"]), 1)
        self.assertEqual(hasil_c["siap"][0]["wa"], "081234567890")

        # cp1252 dengan karakter non-UTF-8 (mis. é / 0xe9)
        csv_cp = (
            "nama_ssb;kota_kab;provinsi;email;nama_pemilik\n"
            "SSB Caf\xe9;Surakarta;Jawa Tengah;cafe@mail.com;Ren\xe9\n"
        ).encode("cp1252")
        rows_cp = csv_import.baca_csv(csv_cp)
        self.assertEqual(rows_cp[0][1]["nama_ssb"], "SSB Café")
        self.assertEqual(rows_cp[0][1]["nama_pemilik"], "René")

    def test_kolom_wajib_hilang_dan_batas_ukuran_baris(self):
        with self.assertRaises(ValueError) as ctx:
            csv_import.baca_csv(b"nama_ssb;email\nSSB A;a@mail.com\n")
        self.assertIn("kota_kab", str(ctx.exception))
        self.assertIn("provinsi", str(ctx.exception))

        # Batas 1 MB
        with self.assertRaises(ValueError):
            csv_import.baca_csv(b"a" * (csv_import.MAX_BYTES + 1))

        # Batas 500 baris
        lines = ["nama_ssb;kota_kab;provinsi"] + [
            f"SSB {i};Kota Bandung;Jawa Barat" for i in range(csv_import.MAX_ROWS + 1)
        ]
        with self.assertRaises(ValueError):
            csv_import.baca_csv("\n".join(lines).encode("utf-8"))

    def test_sel_terlalu_besar_jadi_pesan_error(self):
        raw = b'nama_ssb;kota_kab;provinsi\n"' + b"a" * 200_000
        with self.assertRaisesRegex(ValueError, "File CSV rusak"):
            csv_import.baca_csv(raw)

    def test_validasi_baris_dan_duplikat(self):
        csv_data = (
            "nama_ssb;kota_kab;provinsi;email;wa\n"
            "SSB Baru;Medan;Sumatera Utara;baru@mail.com;8111222333\n"          # baris 2: siap
            "SSB Duplikat API;Kota Bandung;Jawa Barat;existing@mail.com;\n"         # baris 3: duplikat API (email)
            "SSB Duplikat File;Medan;Sumatera Utara;BARU@mail.com;\n"          # baris 4: duplikat di file (email)
            "SSB Tanpa Email;Kota Bogor;Jawa Barat;;\n"                             # baris 5: duplikat API (ssb+kota)
            "SSB Baru Kosong;Depok;Jawa Barat;;\n"                             # baris 6: siap (email kosong)
            "SSB Baru Kosong;depok;Jawa Barat;;\n"                             # baris 7: duplikat di file (ssb+kota)
            ";Jakarta;DKI Jakarta;x@mail.com;\n"                               # baris 8: bermasalah (nama_ssb kosong)
            "SSB Email Salah;Bali;Bali;bukan-email;\n"                         # baris 9: bermasalah (email invalid)
            "SSB Contoh;Kota Bandung;Jawa Barat;test@example.com;\n"                # baris 10: contoh
        ).encode("utf-8")

        existing = [
            {"nama_ssb": "SSB Lama", "kota": "Bandung", "email": "existing@mail.com"},
            {"nama_ssb": "SSB Tanpa Email", "kota": "Bogor", "email": ""},
        ]
        rows = csv_import.baca_csv(csv_data)
        hasil = csv_import.periksa(rows, existing)

        self.assertEqual(len(hasil["siap"]), 2)
        self.assertEqual(hasil["siap"][0]["nama_ssb"], "SSB Baru")
        self.assertEqual(hasil["siap"][0]["wa"], "08111222333")
        self.assertEqual(hasil["siap"][1]["nama_ssb"], "SSB Baru Kosong")

        self.assertEqual(len(hasil["dilewati"]), 5)
        self.assertEqual([b["baris"] for b in hasil["bermasalah"]], [8, 9])


class CsvImportRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.state = _FakeApiState()
        cls.base_url_holder = {}
        cls.server = HTTPServer(("127.0.0.1", 0), _make_handler(cls.state, cls.base_url_holder))
        port = cls.server.server_address[1]
        cls.base_url = f"http://127.0.0.1:{port}"
        cls.base_url_holder["url"] = cls.base_url
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.state.reset()
        excel.hapus_cache_api()

    def test_routes_format_periksa_import_dan_csrf(self):
        csv_bytes = (
            "nama_ssb;kota_kab;provinsi;email;wa\n"
            "SSB Contoh;Kota Bandung;Jawa Barat;contoh@example.com;\n"
            "SSB Sudah Ada;Kota Bandung;Jawa Barat;garuda@example.com;\n"
            "SSB Import Satu;Kota Malang;Jawa Timur;satu@mail.com;8123456789\n"
            "SSB Import Dua;Surakarta;Jawa Tengah;dua@mail.com;\n"
        ).encode("utf-8-sig")

        with (
            mock.patch.object(config, "DATA_SOURCE", "api"),
            mock.patch.object(config, "API_BASE_URL", self.base_url),
            mock.patch.object(config, "API_KEY", VALID_KEY),
            mock.patch.object(config, "DASHBOARD_PASSWORD", ""),
        ):
            app = create_app()
            client = app.test_client()

            # 1. Download format CSV
            fmt = client.get("/api/ssb/format.csv")
            self.assertEqual(fmt.status_code, 200)
            self.assertTrue(fmt.data.startswith(b"\xef\xbb\xbf"))
            self.assertIn("format_penerima.csv", fmt.headers.get("Content-Disposition", ""))

            # 2. Tanpa HX-Request ditolak 403
            self.assertEqual(
                client.post(
                    "/api/ssb/import/periksa",
                    data={"file": (io.BytesIO(csv_bytes), "penerima.csv")},
                    content_type="multipart/form-data",
                ).status_code,
                403,
            )
            self.assertEqual(client.post("/api/ssb/import", data={"data": "[]"}).status_code, 403)

            # 3. Periksa: tidak menulis apa pun ke API
            count_before = len(self.state.records)
            resp_check = client.post(
                "/api/ssb/import/periksa",
                data={"file": (io.BytesIO(csv_bytes), "penerima.csv")},
                content_type="multipart/form-data",
                headers=HTMX_HEADERS,
            )
            self.assertEqual(resp_check.status_code, 200)
            html_check = resp_check.get_data(as_text=True)
            self.assertIn("Import 2 data", html_check)
            self.assertEqual(len(self.state.records), count_before)

            # 4. Eksekusi import: menambah 2 record baru ke API
            payload = [
                {"nama_ssb": "SSB Import Satu", "kota_kab": "Kota Malang", "provinsi": "Jawa Timur", "email": "satu@mail.com", "wa": "08123456789"},
                {"nama_ssb": "SSB Import Dua", "kota_kab": "Kota Surakarta", "provinsi": "Jawa Tengah", "email": "dua@mail.com"},
            ]
            resp_imp = client.post(
                "/api/ssb/import",
                data={"data": json.dumps(payload)},
                headers=HTMX_HEADERS,
            )
            self.assertEqual(resp_imp.status_code, 200)
            self.assertEqual(resp_imp.headers.get("HX-Trigger"), "refresh")
            self.assertEqual(len(self.state.records), count_before + 2)

            # 5. Import ulang payload yang sama -> tidak menggandakan data (semua dilewati)
            resp_reimp = client.post(
                "/api/ssb/import",
                data={"data": json.dumps(payload)},
                headers=HTMX_HEADERS,
            )
            self.assertEqual(resp_reimp.status_code, 200)
            self.assertEqual(len(self.state.records), count_before + 2)

            # 6. Ditolak jika pengiriman sedang berjalan
            with mock.patch("talentalab.web.runner.Runner.berjalan", return_value=True):
                resp_busy = client.post(
                    "/api/ssb/import",
                    data={"data": json.dumps(payload)},
                    headers=HTMX_HEADERS,
                )
                self.assertEqual(resp_busy.status_code, 200)
                self.assertIn("Hentikan pengiriman", resp_busy.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
