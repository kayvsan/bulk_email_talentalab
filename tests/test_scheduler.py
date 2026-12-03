"""Unit tests untuk talentalab.scheduler, route /jadwal, serta --batas dan --jeda-* di sender."""

import tempfile
import threading
import unittest
from datetime import date, datetime
from http.server import HTTPServer
from pathlib import Path
from unittest import mock

from talentalab import config, excel, scheduler, sender
from talentalab.config import ConfigError
from talentalab.web import create_app
from tests.test_api_integration import HTMX_HEADERS, VALID_KEY, _FakeApiState, _make_handler


class _FakeRunner:
    def __init__(self, sibuk: bool = False, ok: bool = True, pesan: str = "OK"):
        self.sibuk = sibuk
        self.ok = ok
        self.pesan = pesan
        self.calls: list[dict] = []

    def berjalan(self) -> bool:
        return self.sibuk

    def mulai_kirim(self, mode, **kwargs):
        self.calls.append({"mode": mode, **kwargs})
        if self.ok:
            self.sibuk = True
        return self.ok, self.pesan


def _sample_jadwal(**overrides):
    base = {
        "nama": "Jabar pagi",
        "aktif": True,
        "jam": "09:00",
        "hari": [0, 1, 2, 3, 4],  # Sen-Jum
        "jumlah": 50,
        "jeda_min": 30,
        "jeda_max": 90,
        "provinsi": "Jawa Barat",
        "kota": "",
        "sumber": "",
    }
    base.update(overrides)
    return base


class SchedulerUnitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.jfile = Path(self.tmp.name) / "jadwal.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_jalan_saat_cocok_dan_tidak_jalan_dua_kali(self):
        saved = scheduler.simpan_jadwal(_sample_jadwal(), path=self.jfile)
        runner = _FakeRunner()

        # Senin 2026-11-30 pukul 08:59 -> belum waktunya
        senin_pagi = datetime(2026, 11, 30, 8, 59)
        self.assertEqual(senin_pagi.weekday(), 0)
        scheduler.cek(senin_pagi, runner, path=self.jfile)
        self.assertEqual(len(runner.calls), 0)

        # Minggu 2026-11-29 pukul 09:05 -> hari tidak cocok
        minggu = datetime(2026, 11, 29, 9, 5)
        self.assertEqual(minggu.weekday(), 6)
        scheduler.cek(minggu, runner, path=self.jfile)
        self.assertEqual(len(runner.calls), 0)

        # Senin 09:00:12 -> jalan!
        scheduler.cek(datetime(2026, 11, 30, 9, 0, 12), runner, path=self.jfile)
        self.assertEqual(len(runner.calls), 1)
        self.assertEqual(runner.calls[0]["mode"], "real")
        self.assertEqual(runner.calls[0]["batas"], 50)
        self.assertEqual(runner.calls[0]["jeda_min"], 30)
        self.assertEqual(runner.calls[0]["jeda_max"], 90)
        self.assertEqual(runner.calls[0]["provinsi"], "Jawa Barat")
        self.assertEqual(runner.calls[0]["label"], "Jabar pagi")

        # Cek ulang di hari yang sama (walau runner sudah selesai & jadwal diedit jamnya) -> tidak jalan dua kali
        runner.sibuk = False
        scheduler.simpan_jadwal(_sample_jadwal(id=saved["id"], jam="09:05"), path=self.jfile)
        scheduler.cek(datetime(2026, 11, 30, 9, 10), runner, path=self.jfile)
        self.assertEqual(len(runner.calls), 1)

    def test_terlambat_lebih_60_menit_dilewati(self):
        scheduler.simpan_jadwal(_sample_jadwal(jam="09:00"), path=self.jfile)
        runner = _FakeRunner()
        scheduler.cek(datetime(2026, 11, 30, 10, 1), runner, path=self.jfile)
        self.assertEqual(len(runner.calls), 0)
        items = scheduler.muat(path=self.jfile)
        self.assertEqual(items[0]["terakhir_jalan"], "2026-11-30")
        self.assertEqual(items[0]["hasil_terakhir"], "Dilewati: terlambat")

    def test_runner_sibuk_menunggu_lalu_jalan_dan_dua_jadwal_berurutan(self):
        scheduler.simpan_jadwal(_sample_jadwal(nama="Jadwal A", jam="09:00"), path=self.jfile)
        scheduler.simpan_jadwal(_sample_jadwal(nama="Jadwal B", jam="09:00"), path=self.jfile)
        runner = _FakeRunner(sibuk=True)

        # Putaran 1: runner sibuk -> menunggu
        scheduler.cek(datetime(2026, 11, 30, 9, 5), runner, path=self.jfile)
        self.assertEqual(len(runner.calls), 0)

        # Putaran 2: runner kosong -> hanya 1 jadwal yang mulai (karena runner jadi sibuk)
        runner.sibuk = False
        scheduler.cek(datetime(2026, 11, 30, 9, 10), runner, path=self.jfile)
        self.assertEqual(len(runner.calls), 1)

        # Putaran 3: runner selesai -> jadwal kedua langsung mulai berurutan
        runner.sibuk = False
        scheduler.cek(datetime(2026, 11, 30, 9, 25), runner, path=self.jfile)
        self.assertEqual(len(runner.calls), 2)
        self.assertEqual({c["label"] for c in runner.calls}, {"Jadwal A", "Jadwal B"})

    def test_nonaktif_tidak_jalan(self):
        scheduler.simpan_jadwal(_sample_jadwal(aktif=False, jam="09:00"), path=self.jfile)
        runner = _FakeRunner()
        scheduler.cek(datetime(2026, 11, 30, 9, 5), runner, path=self.jfile)
        self.assertEqual(len(runner.calls), 0)

    def test_validasi_input_dan_file_rusak(self):
        # Jam salah
        with self.assertRaises(ConfigError):
            scheduler.simpan_jadwal(_sample_jadwal(jam="25:99"), path=self.jfile)
        # Tanpa hari
        with self.assertRaises(ConfigError):
            scheduler.simpan_jadwal(_sample_jadwal(hari=[]), path=self.jfile)
        # Jumlah 0
        with self.assertRaises(ConfigError):
            scheduler.simpan_jadwal(_sample_jadwal(jumlah=0), path=self.jfile)
        # Jeda min > maks
        with self.assertRaises(ConfigError):
            scheduler.simpan_jadwal(_sample_jadwal(jeda_min=90, jeda_max=30), path=self.jfile)
        # Jeda < 5
        with self.assertRaises(ConfigError):
            scheduler.simpan_jadwal(_sample_jadwal(jeda_min=2, jeda_max=10), path=self.jfile)

        # File rusak -> ConfigError
        self.jfile.write_text("{rusak", encoding="utf-8")
        with self.assertRaises(ConfigError):
            scheduler.muat(path=self.jfile)

    def test_routes_jadwal_crud_dan_csrf(self):
        with (
            mock.patch.object(config, "JADWAL_FILE", self.jfile),
            mock.patch.object(config, "DATA_SOURCE", "json"),
            mock.patch.object(config, "DASHBOARD_PASSWORD", ""),
        ):
            app = create_app()
            client = app.test_client()

            # Halaman & partial
            self.assertEqual(client.get("/jadwal").status_code, 200)
            self.assertEqual(client.get("/partials/jadwal").status_code, 200)

            # POST tanpa HX-Request ditolak 403
            self.assertEqual(client.post("/jadwal", data={"nama": "Tes"}).status_code, 403)

            # Tambah jadwal
            r_add = client.post(
                "/jadwal",
                data={
                    "nama": "Pagi Jabar",
                    "jam": "09:00",
                    "hari": ["0", "2", "4"],
                    "jumlah": "25",
                    "jeda_min": "15",
                    "jeda_max": "45",
                    "provinsi": "Jawa Barat",
                },
                headers=HTMX_HEADERS,
            )
            self.assertEqual(r_add.status_code, 200)
            self.assertIn("berhasil ditambahkan", r_add.get_data(as_text=True))
            items = scheduler.muat(path=self.jfile)
            self.assertEqual(len(items), 1)
            jid = items[0]["id"]

            # Edit jadwal
            r_edit = client.post(
                "/jadwal",
                data={
                    "id": jid,
                    "nama": "Pagi Jabar Edit",
                    "jam": "10:00",
                    "hari": ["0", "1"],
                    "jumlah": "30",
                    "jeda_min": "20",
                    "jeda_max": "60",
                },
                headers=HTMX_HEADERS,
            )
            self.assertEqual(r_edit.status_code, 200)
            self.assertEqual(scheduler.muat(path=self.jfile)[0]["nama"], "Pagi Jabar Edit")

            # Toggle nonaktif
            r_off = client.post(f"/jadwal/{jid}/aktif", data={"aktif": "false"}, headers=HTMX_HEADERS)
            self.assertEqual(r_off.status_code, 200)
            self.assertFalse(scheduler.muat(path=self.jfile)[0]["aktif"])

            # Hapus
            r_del = client.post(f"/jadwal/{jid}/hapus", headers=HTMX_HEADERS)
            self.assertEqual(r_del.status_code, 200)
            self.assertEqual(scheduler.muat(path=self.jfile), [])

            # File rusak -> partial tetap 200 dengan pesan error
            self.jfile.write_text("{corrupt", encoding="utf-8")
            r_err = client.get("/partials/jadwal")
            self.assertEqual(r_err.status_code, 200)
            self.assertIn("File jadwal rusak", r_err.get_data(as_text=True))


class SenderBatasJedaTests(unittest.TestCase):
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

    def test_sender_batas_dan_jeda_dengan_api_dan_smtp_palsu(self):
        fake_smtp = mock.MagicMock()
        jeda_tercatat: list[int] = []

        with (
            mock.patch.object(config, "API_BASE_URL", self.base_url),
            mock.patch.object(config, "API_KEY", VALID_KEY),
            mock.patch.object(config, "WA_NUMBER", "628123456789"),
            mock.patch.object(config, "SMTP_PASS", "fake-pass"),
            mock.patch.object(config, "MAKS_PER_HARI", 10),
            mock.patch.object(sender, "koneksi_smtp", return_value=fake_smtp),
            mock.patch.object(sender, "jeda", side_effect=jeda_tercatat.append),
        ):
            # --batas 1 hanya mengirim 1 email (uuid-1), uuid-2 tidak disentuh
            sender.main(["--source", "api", "--batas", "1", "--jeda-min", "7", "--jeda-max", "7"])
            self.assertEqual(self.state.patch_log, [("uuid-1", "pending"), ("uuid-1", "contacted")])

            # Reset state, kirim 2 email dengan --jeda-min 12 --jeda-max 12 -> jeda persis 12 detik
            self.state.reset()
            sender.main(["--source", "api", "--batas", "2", "--jeda-min", "12", "--jeda-max", "12"])
            self.assertEqual(jeda_tercatat, [12])

            # Batas harian global MAKS_PER_HARI tetap membatasi walau --batas lebih besar
            self.state.reset()
            self.state.records[4]["waktu_terkirim"] = f"{date.today().isoformat()}T08:00:00Z"
            with mock.patch.object(config, "MAKS_PER_HARI", 2):
                sender.main(["--source", "api", "--batas", "5", "--jeda-min", "5", "--jeda-max", "5"])
            # 1 sudah terkirim hari ini, MAKS_PER_HARI=2 -> hanya kirim 1 email baru
            self.assertEqual(self.state.patch_log, [("uuid-1", "pending"), ("uuid-1", "contacted")])


if __name__ == "__main__":
    unittest.main()
