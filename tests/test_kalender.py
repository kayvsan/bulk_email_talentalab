"""Tes kartu kalender pengiriman."""

import unittest
from datetime import date
from unittest import mock

from talentalab import config, excel
from talentalab.web import create_app


def _row(status, waktu):
    return {"status": status, "waktu": waktu}


ROWS = [
    _row("contacted", "2026-01-05 08:00:00"),
    _row("TERKIRIM", "2026-01-05 09:00:00"),
    _row("fail", "2026-01-05 10:00:00"),
    _row("new", ""),
    _row("contacted", ""),
    _row("contacted", "2025-12-31 23:00:00"),
]


class KalenderTests(unittest.TestCase):
    def ambil(self, query="", error=None):
        with mock.patch.object(config, "DASHBOARD_PASSWORD", ""), \
             mock.patch.object(excel, "baca_penerima", return_value=(ROWS, error)):
            resp = create_app().test_client().get("/partials/kalender" + query)
        self.assertEqual(resp.status_code, 200)
        return resp.get_data(as_text=True)

    def test_hitung_per_tanggal(self):
        self.assertEqual(excel.terkirim_per_tanggal(ROWS), {"2026-01-05": 2, "2025-12-31": 1})

    def test_bulan_dan_navigasi_lintas_tahun(self):
        html = self.ambil("?bulan=2026-01")
        self.assertIn("Januari 2026", html)
        self.assertIn("5 Januari 2026: 2 terkirim", html)
        self.assertIn("<b>2</b> email terkirim", html)
        self.assertIn("?bulan=2025-12", html)
        self.assertIn("?bulan=2026-02", html)

    def test_parameter_ngawur_memakai_bulan_berjalan(self):
        for query in ("?bulan=abc", "?bulan=2026-13", "?bulan=9999-12", ""):
            self.assertIn(f" {date.today().year}</div>", self.ambil(query))

    def test_error_data_ditampilkan(self):
        self.assertIn("API mati", self.ambil(error="API mati"))


if __name__ == "__main__":
    unittest.main()
