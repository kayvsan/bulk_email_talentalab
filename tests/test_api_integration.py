"""Unit test integrasi Champion Marketing API menggunakan HTTP server lokal palsu."""

import base64
import json
import smtplib
import tempfile
import threading
import unittest
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

from talentalab import api_client, config, email_builder, excel, sender
from talentalab.web import create_app

VALID_KEY = "test-secret-key"
HTMX_HEADERS = {"HX-Request": "true"}


class _FakeApiState:
    def __init__(self):
        self.reset()

    def reset(self):
        self.records = [
            {
                "id": "uuid-1",
                "nama_ssb": "SSB Garuda Jaya",
                "kota_kab": "Bandung",
                "provinsi": "Jawa Barat",
                "email": "garuda@example.com",
                "nama_pemilik": "Budi Santoso",
                "nama_pelatih": "Andi Permana",
                "sumber_data": "instagram",
                "status": "new",
                "waktu_terkirim": None,
            },
            {
                "id": "uuid-2",
                "nama_ssb": "SSB Bintang Timur",
                "kota_kab": "Surabaya",
                "provinsi": "Jawa Timur",
                "email": "bintang@example.com",
                "nama_pemilik": "",
                "nama_pelatih": "Coach Hendra",
                "sumber_data": "facebook",
                "status": "new",
                "waktu_terkirim": None,
            },
            {
                "id": "uuid-3",
                "nama_ssb": "SSB Tanpa Email",
                "kota_kab": "Semarang",
                "provinsi": "Jawa Tengah",
                "email": "",
                "nama_pemilik": "Rian",
                "nama_pelatih": "",
                "sumber_data": "event",
                "status": "new",
                "waktu_terkirim": None,
            },
            {
                "id": "uuid-4",
                "nama_ssb": "SSB Duplikat Email",
                "kota_kab": "Bogor",
                "provinsi": "Jawa Barat",
                "email": "garuda@example.com",
                "nama_pemilik": "Dedi",
                "nama_pelatih": "",
                "sumber_data": "referral",
                "status": "new",
                "waktu_terkirim": None,
            },
            {
                "id": "uuid-5",
                "nama_ssb": "SSB Sudah Kontak",
                "kota_kab": "Jakarta",
                "provinsi": "DKI Jakarta",
                "email": "sudah@example.com",
                "nama_pemilik": "Agus",
                "nama_pelatih": "",
                "sumber_data": "instagram",
                "status": "contacted",
                "waktu_terkirim": "2026-11-29T10:15:30Z",
            },
        ]
        self.trials = [
            {
                "id": "trial-1",
                "firstname": "Test",
                "lastname": "Deploy",
                "dapat_info_dari": "Postman smoke-test",
                "nomor_telpon": "081234567890",
                "nama_ssb": "SSB Smoke Test",
                "jumlah_player": 20,
                "email": "smoketest@example.com",
                "status": "contacted",
                "waktu_terkirim": "2026-12-01T07:42:13.714804+07:00",
                "waktu_input_data": "2026-12-22T07:41:56.583028+07:00",
            },
            {
                "id": "trial-2",
                "firstname": "Budi",
                "lastname": "",
                "dapat_info_dari": "Instagram",
                "nomor_telpon": "08111",
                "nama_ssb": "SSB Garuda Muda",
                "jumlah_player": None,
                "email": "budi@example.com",
                "status": "new",
                "waktu_terkirim": None,
                "waktu_input_data": "2026-12-21T10:00:00+07:00",
            },
        ]
        self.patch_log: list[tuple[str, str]] = []
        self.trial_patch_log: list[tuple[str, str]] = []
        self.fail_next_patch_status: str | None = None
        self.transient_503_remaining: int = 0


def _make_handler(state: _FakeApiState, base_url_holder: dict):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            pass

        def _send_json(self, code: int, data):
            raw = json.dumps(data).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _check_auth(self) -> bool:
            if self.headers.get("X-API-Key") != VALID_KEY:
                self._send_json(401, {"detail": "Invalid or missing API key"})
                return False
            return True

        def do_GET(self):
            if not self._check_auth():
                return
            if state.transient_503_remaining > 0:
                state.transient_503_remaining -= 1
                self._send_json(503, {"detail": "Service temporarily unavailable"})
                return

            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)

            if path == "/api/v1/trials/":
                items = list(state.trials)
                if "status" in qs:
                    items = [t for t in items if t["status"] == qs["status"][0]]
                if "search" in qs:
                    q = qs["search"][0].lower()
                    kolom = ("firstname", "lastname", "nama_ssb", "email", "nomor_telpon")
                    items = [t for t in items if any(q in (t.get(k) or "").lower() for k in kolom)]
                self._send_json(200, {"count": len(items), "next": None, "previous": None, "results": items})
                return

            if path == "/api/v1/ssb/":
                items = list(state.records)
                if "status" in qs:
                    wanted = qs["status"][0]
                    items = [r for r in items if r["status"] == wanted]
                if "provinsi" in qs:
                    wanted = qs["provinsi"][0].lower()
                    items = [r for r in items if (r.get("provinsi") or "").lower() == wanted]
                if "kota_kab" in qs:
                    wanted = qs["kota_kab"][0].lower()
                    items = [r for r in items if (r.get("kota_kab") or "").lower() == wanted]
                if "sumber_data" in qs:
                    wanted = qs["sumber_data"][0].lower()
                    items = [r for r in items if (r.get("sumber_data") or "").lower() == wanted]
                page = int(qs.get("page", ["1"])[0])
                page_size = int(qs.get("page_size", ["50"])[0])
                start = (page - 1) * page_size
                end = start + page_size
                slice_items = items[start:end]
                next_url = None
                if end < len(items):
                    status_q = f"&status={qs['status'][0]}" if "status" in qs else ""
                    next_url = f"{base_url_holder['url']}/api/v1/ssb/?page={page + 1}&page_size={page_size}{status_q}"
                self._send_json(200, {
                    "count": len(items),
                    "next": next_url,
                    "previous": None,
                    "results": slice_items,
                })
                return

            if path.startswith("/api/v1/ssb/") and path.endswith("/"):
                sid = path[len("/api/v1/ssb/"):-1]
                for r in state.records:
                    if r["id"] == sid:
                        self._send_json(200, r)
                        return
                self._send_json(404, {"detail": "Not found"})
                return

            self._send_json(404, {"detail": "Unknown endpoint"})

        def do_POST(self):
            if not self._check_auth():
                return
            parsed = urlparse(self.path)
            if parsed.path != "/api/v1/ssb/":
                self._send_json(404, {"detail": "Not found"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            for wajib in ("nama_ssb", "kota_kab", "provinsi"):
                if not body.get(wajib):
                    self._send_json(400, {wajib: ["This field is required."]})
                    return
            rec = {
                "id": f"uuid-new-{len(state.records) + 1}",
                "nama_ssb": body["nama_ssb"],
                "kota_kab": body["kota_kab"],
                "provinsi": body["provinsi"],
                "email": body.get("email", ""),
                "nama_pemilik": body.get("nama_pemilik", ""),
                "nama_pelatih": body.get("nama_pelatih", ""),
                "wa": body.get("wa", ""),
                "sumber_data": body.get("sumber_data", ""),
                "status": body.get("status", "new"),
                "waktu_terkirim": None,
            }
            state.records.append(rec)
            self._send_json(201, rec)

        def do_PATCH(self):
            if not self._check_auth():
                return
            parsed = urlparse(self.path)
            path = parsed.path
            if path.startswith("/api/v1/trials/") and path.endswith("/"):
                tid = path[len("/api/v1/trials/"):-1]
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                if body.get("status") not in api_client.TRIAL_STATUSES:
                    self._send_json(400, {"status": ["Invalid status"]})
                    return
                for t in state.trials:
                    if t["id"] == tid:
                        t.update(body)
                        state.trial_patch_log.append((tid, body["status"]))
                        self._send_json(200, t)
                        return
                self._send_json(404, {"detail": "Not found"})
                return
            if not (path.startswith("/api/v1/ssb/") and path.endswith("/")):
                self._send_json(404, {"detail": "Not found"})
                return
            sid = path[len("/api/v1/ssb/"):-1]
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if "status" in body:
                st = body["status"]
                if st not in api_client.VALID_STATUSES:
                    self._send_json(400, {"status": ["Invalid status"]})
                    return
                if state.fail_next_patch_status == st:
                    state.fail_next_patch_status = None
                    self._send_json(400, {"detail": "Simulated PATCH failure"})
                    return
            for r in state.records:
                if r["id"] == sid:
                    for k, v in body.items():
                        r[k] = v
                    if "status" in body:
                        r["waktu_terkirim"] = "2026-11-29T18:20:00Z"
                        state.patch_log.append((sid, body["status"]))
                    self._send_json(200, r)
                    return
            self._send_json(404, {"detail": "Not found"})

    return Handler


class ApiIntegrationTests(unittest.TestCase):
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

    def test_list_ssb_pagination_and_mapping(self):
        items = api_client.list_ssb(base_url=self.base_url, api_key=VALID_KEY, page_size=2)
        self.assertEqual(len(items), 5)
        internal_1 = api_client.ke_internal(items[0])
        self.assertEqual(internal_1["nama"], "Budi Santoso")
        self.assertEqual(internal_1["kota"], "Bandung")
        self.assertEqual(internal_1["sumber"], "instagram")
        # Fallback ke nama_pelatih jika nama_pemilik kosong
        internal_2 = api_client.ke_internal(items[1])
        self.assertEqual(internal_2["nama"], "Coach Hendra")
        # Format waktu_terkirim ISO -> YYYY-MM-DD HH:MM:SS
        internal_5 = api_client.ke_internal(items[4])
        self.assertEqual(internal_5["waktu"], "2026-11-29 10:15:30")

    def test_errors_401_404_400_and_503_retry(self):
        with self.assertRaises(api_client.ApiError) as ctx401:
            api_client.list_ssb(base_url=self.base_url, api_key="wrong-key")
        self.assertEqual(ctx401.exception.status_code, 401)

        with self.assertRaises(api_client.ApiError) as ctx404:
            api_client.get_ssb("00000000-0000-0000-0000-000000000000", base_url=self.base_url, api_key=VALID_KEY)
        self.assertEqual(ctx404.exception.status_code, 404)

        with self.assertRaises(ValueError):
            api_client.update_status("uuid-1", "bogus", base_url=self.base_url, api_key=VALID_KEY)

        # Transient 503 di-retry lalu sukses
        self.state.transient_503_remaining = 1
        items = api_client.list_ssb(base_url=self.base_url, api_key=VALID_KEY)
        self.assertEqual(len(items), 5)

    def test_dry_run_does_not_patch(self):
        with (
            mock.patch.object(config, "API_BASE_URL", self.base_url),
            mock.patch.object(config, "API_KEY", VALID_KEY),
            mock.patch.object(config, "WA_NUMBER", "628123456789"),
            mock.patch.object(config, "JEDA_MIN", 0),
            mock.patch.object(config, "JEDA_MAX", 0),
        ):
            sender.kirim_semua_api(dry_run=True, izinkan_duplikat=False)
        self.assertEqual(self.state.patch_log, [])

    def test_real_send_patches_pending_then_contacted_and_fail(self):
        fake_smtp = mock.MagicMock()

        def sendmail_side_effect(from_addr, to_addrs, msg_str):
            if to_addrs == ["bintang@example.com"]:
                raise RuntimeError("SMTP bounce")

        fake_smtp.sendmail.side_effect = sendmail_side_effect

        with tempfile.TemporaryDirectory() as tmpdir:
            pending_file = Path(tmpdir) / "pending_patch.json"
            with (
                mock.patch.object(config, "API_BASE_URL", self.base_url),
                mock.patch.object(config, "API_KEY", VALID_KEY),
                mock.patch.object(config, "WA_NUMBER", "628123456789"),
                mock.patch.object(config, "JEDA_MIN", 0),
                mock.patch.object(config, "JEDA_MAX", 0),
                mock.patch.object(config, "PENDING_PATCH_FILE", pending_file),
                mock.patch.object(sender, "koneksi_smtp", return_value=fake_smtp),
            ):
                sender.kirim_semua_api(dry_run=False, izinkan_duplikat=False)

        # uuid-1 sukses: pending -> contacted; uuid-2 gagal: pending -> fail
        # uuid-3 (tanpa email) dan uuid-4 (duplikat garuda@example.com) dilewati
        self.assertEqual(
            self.state.patch_log,
            [
                ("uuid-1", "pending"),
                ("uuid-1", "contacted"),
                ("uuid-2", "pending"),
                ("uuid-2", "fail"),
            ],
        )

    def test_failed_patch_saved_and_retried_without_resending(self):
        fake_smtp = mock.MagicMock()
        self.state.fail_next_patch_status = "contacted"

        with tempfile.TemporaryDirectory() as tmpdir:
            pending_file = Path(tmpdir) / "pending_patch.json"
            with (
                mock.patch.object(config, "API_BASE_URL", self.base_url),
                mock.patch.object(config, "API_KEY", VALID_KEY),
                mock.patch.object(config, "WA_NUMBER", "628123456789"),
                mock.patch.object(config, "JEDA_MIN", 0),
                mock.patch.object(config, "JEDA_MAX", 0),
                mock.patch.object(config, "PENDING_PATCH_FILE", pending_file),
                mock.patch.object(sender, "koneksi_smtp", return_value=fake_smtp),
            ):
                sender.kirim_semua_api(dry_run=False, izinkan_duplikat=False)
                self.assertTrue(pending_file.exists())
                saved = json.loads(pending_file.read_text(encoding="utf-8"))
                self.assertEqual(len(saved), 1)
                self.assertEqual(saved[0]["id"], "uuid-1")
                self.assertEqual(saved[0]["status"], "contacted")

                # Retry pending patch: tidak mengirim email lagi, hanya PATCH
                retried = sender.ulangi_pending_patch(pending_file)
                self.assertEqual(retried, 1)
                self.assertFalse(pending_file.exists())
                self.assertIn(("uuid-1", "contacted"), self.state.patch_log)

    def test_dashboard_routes_with_api_and_401_error(self):
        with (
            mock.patch.object(config, "DATA_SOURCE", "api"),
            mock.patch.object(config, "API_BASE_URL", self.base_url),
            mock.patch.object(config, "API_KEY", VALID_KEY),
        ):
            app = create_app()
            client = app.test_client()
            self.assertEqual(client.get("/").status_code, 200)
            self.assertEqual(client.get("/operasional").status_code, 200)
            self.assertEqual(client.get("/penerima").status_code, 200)
            ops_resp = client.get("/partials/operasional")
            self.assertEqual(ops_resp.status_code, 200)
            self.assertIn("Refresh API", ops_resp.get_data(as_text=True))
            stats_resp = client.get("/partials/stats")
            self.assertEqual(stats_resp.status_code, 200)
            tabel_resp = client.get("/partials/tabel?status=terkirim")
            self.assertEqual(tabel_resp.status_code, 200)
            self.assertIn("SSB Sudah Kontak", tabel_resp.get_data(as_text=True))
            refresh_resp = client.post("/refresh-api", headers=HTMX_HEADERS)
            self.assertEqual(refresh_resp.status_code, 200)
            self.assertIn("5 SSB", refresh_resp.get_data(as_text=True))

        # Tes tampilan error saat API key salah (401)
        excel.hapus_cache_api()
        with (
            mock.patch.object(config, "DATA_SOURCE", "api"),
            mock.patch.object(config, "API_BASE_URL", self.base_url),
            mock.patch.object(config, "API_KEY", "salah"),
        ):
            app = create_app()
            client = app.test_client()
            stats_err = client.get("/partials/stats").get_data(as_text=True)
            self.assertIn("401", stats_err)

    def test_sumber_trial_dan_keluarkan(self):
        with (
            mock.patch.object(config, "DATA_SOURCE", "api"),
            mock.patch.object(config, "API_BASE_URL", self.base_url),
            mock.patch.object(config, "API_KEY", VALID_KEY),
        ):
            excel.hapus_cache_api()
            client = create_app().test_client()
            status_awal = self.state.records[0]["status"]

            resp = client.post("/api/ssb/uuid-1/trial", headers=HTMX_HEADERS)
            self.assertIn("trial", resp.get_data(as_text=True))
            self.assertEqual(self.state.records[0]["sumber_data"], "trial")
            self.assertEqual(self.state.records[0]["status"], status_awal)

            # Sumber pengganti 'trial' atau kosong ditolak
            client.post("/api/ssb/uuid-1/batal-trial", headers={**HTMX_HEADERS, "HX-Prompt": "Trial"})
            client.post("/api/ssb/uuid-1/batal-trial", headers={**HTMX_HEADERS, "HX-Prompt": " "})
            self.assertEqual(self.state.records[0]["sumber_data"], "trial")

            client.post("/api/ssb/uuid-1/batal-trial", headers={**HTMX_HEADERS, "HX-Prompt": "instagram"})
            self.assertEqual(self.state.records[0]["sumber_data"], "instagram")

    def test_kolom_dan_filter_status_wa(self):
        self.state.records[0]["status_wa"] = "contacted"
        self.assertEqual(api_client.ke_internal(self.state.records[0])["status_wa"], "contacted")
        self.assertEqual(api_client.ke_internal(self.state.records[1])["status_wa"], "")  # field tidak ada
        with (
            mock.patch.object(config, "DATA_SOURCE", "api"),
            mock.patch.object(config, "API_BASE_URL", self.base_url),
            mock.patch.object(config, "API_KEY", VALID_KEY),
        ):
            excel.hapus_cache_api()
            client = create_app().test_client()
            self.assertIn('name="status_wa"', client.get("/penerima").get_data(as_text=True))
            html = client.get("/partials/tabel").get_data(as_text=True)
            self.assertIn("Status WA", html)
            html = client.get("/partials/tabel?status_wa=contacted").get_data(as_text=True)
            self.assertIn("SSB Garuda Jaya", html)
            self.assertNotIn("SSB Bintang Timur", html)
            # Tanpa status_wa dianggap new
            html = client.get("/partials/tabel?status_wa=new").get_data(as_text=True)
            self.assertNotIn("SSB Garuda Jaya", html)
            self.assertIn("SSB Bintang Timur", html)

    def test_trial_mapping(self):
        items = api_client.list_trials(base_url=self.base_url, api_key=VALID_KEY)
        self.assertEqual(len(items), 2)
        t = api_client.trial_ke_internal(items[0])
        self.assertEqual(t["nama"], "Test Deploy")
        self.assertEqual(t["telepon"], "081234567890")
        self.assertEqual(t["jumlah_player"], 20)
        self.assertEqual(t["waktu_input"], "2026-12-22 07:41:56")
        self.assertEqual(api_client.trial_ke_internal(items[1])["nama"], "Budi")
        with self.assertRaises(ValueError):
            api_client.update_trial_status("trial-1", "bogus", base_url=self.base_url, api_key=VALID_KEY)

    def test_halaman_trial_dari_api_trials(self):
        with (
            mock.patch.object(config, "DATA_SOURCE", "api"),
            mock.patch.object(config, "API_BASE_URL", self.base_url),
            mock.patch.object(config, "API_KEY", VALID_KEY),
        ):
            client = create_app().test_client()
            self.assertEqual(client.get("/trial").status_code, 200)

            html = client.get("/partials/trial").get_data(as_text=True)
            self.assertIn("SSB Smoke Test", html)
            self.assertIn("SSB Garuda Muda", html)
            self.assertNotIn("Postman smoke-test", html)

            html = client.get("/partials/trial?status=new").get_data(as_text=True)
            self.assertNotIn("SSB Smoke Test", html)
            self.assertIn("SSB Garuda Muda", html)

            html = client.get("/partials/trial?q=smoke").get_data(as_text=True)
            self.assertIn("SSB Smoke Test", html)
            self.assertNotIn("SSB Garuda Muda", html)

            self.assertIn("Belum ada pengguna trial",
                          client.get("/partials/trial?q=tidakada").get_data(as_text=True))

            resp = client.post("/api/trial/trial-2/status", data={"status": "converted"}, headers=HTMX_HEADERS)
            self.assertIn("converted", resp.get_data(as_text=True))
            self.assertEqual(self.state.trials[1]["status"], "converted")

            client.post("/api/trial/trial-2/status", data={"status": "ngawur"}, headers=HTMX_HEADERS)
            self.assertEqual(self.state.trials[1]["status"], "converted")

        with (
            mock.patch.object(config, "DATA_SOURCE", "api"),
            mock.patch.object(config, "API_BASE_URL", self.base_url),
            mock.patch.object(config, "API_KEY", "salah"),
        ):
            html = create_app().test_client().get("/partials/trial").get_data(as_text=True)
            self.assertIn("401", html)

    def test_operational_reset_filter_and_ssb_crud(self):
        # Set uuid-1 -> fail, uuid-2 -> pending
        self.state.records[0]["status"] = "fail"
        self.state.records[1]["status"] = "pending"

        with (
            mock.patch.object(config, "DATA_SOURCE", "api"),
            mock.patch.object(config, "API_BASE_URL", self.base_url),
            mock.patch.object(config, "API_KEY", VALID_KEY),
            mock.patch.object(config, "WA_NUMBER", "628123456789"),
            mock.patch.object(config, "JEDA_MIN", 0),
            mock.patch.object(config, "JEDA_MAX", 0),
        ):
            app = create_app()
            client = app.test_client()

            # Operasional menampilkan opsi filter target
            ops_page_html = client.get("/operasional").get_data(as_text=True)
            self.assertIn("Filter Target Kirim", ops_page_html)
            self.assertIn("Jawa Barat", ops_page_html)

            # Panel operasional menampilkan tombol pemulihan fail & pending
            ops_html = client.get("/partials/operasional").get_data(as_text=True)
            self.assertIn("Reset 1 Gagal", ops_html)
            self.assertIn("Reset 1 Pending", ops_html)

            # Tabel ringkas operasional mengikuti tab dan filter target
            tindakan = client.get("/partials/antrean?tab=tindakan").get_data(as_text=True)
            self.assertIn("/api/ssb/uuid-1/reset", tindakan)
            self.assertIn("/api/ssb/uuid-2/reset", tindakan)
            kosong = client.get("/partials/antrean?provinsi=Tidak+Ada").get_data(as_text=True)
            self.assertIn("Antrean kosong.", kosong)

            # Bulk reset fail -> new
            resp_fail = client.post("/api/reset-status?status=fail", headers=HTMX_HEADERS)
            self.assertEqual(resp_fail.status_code, 200)
            self.assertIn("dikembalikan ke &#39;new&#39;", resp_fail.get_data(as_text=True))
            self.assertEqual(self.state.records[0]["status"], "new")

            # Single reset uuid-2 (pending -> new)
            resp_one = client.post("/api/ssb/uuid-2/reset", headers=HTMX_HEADERS)
            self.assertEqual(resp_one.status_code, 200)
            self.assertEqual(self.state.records[1]["status"], "new")

            # Edit email uuid-3 (yang sebelumnya kosong)
            resp_email = client.post("/api/ssb/uuid-3/email", data={"email": "baru@example.com"}, headers=HTMX_HEADERS)
            self.assertEqual(resp_email.status_code, 200)
            self.assertEqual(self.state.records[2]["email"], "baru@example.com")

            # Tambah SSB baru via POST /api/ssb
            resp_create = client.post(
                "/api/ssb",
                data={
                    "nama_ssb": "SSB Nusantara",
                    "kota_kab": "Yogyakarta",
                    "provinsi": "DI Yogyakarta",
                    "email": "nusantara@example.com",
                    "sumber_data": "event",
                },
                headers=HTMX_HEADERS,
            )
            self.assertEqual(resp_create.status_code, 200)
            self.assertIn("SSB Nusantara", resp_create.get_data(as_text=True))
            self.assertEqual(len(self.state.records), 6)

            # Dry-run dengan filter provinsi=DI Yogyakarta hanya memproses SSB Nusantara
            with mock.patch.object(sender, "log") as mock_log:
                sender.kirim_semua_api(dry_run=True, provinsi="DI Yogyakarta")
                logged = "\n".join(call.args[0] for call in mock_log.call_args_list)
                self.assertIn("1 email dalam antrean API", logged)
                self.assertIn("nusantara@example.com", logged)

    def test_email_headers_and_html_escaping_xss(self):
        with (
            mock.patch.object(config, "WA_NUMBER", "628123456789"),
            mock.patch.object(config, "SMTP_USER", "sender@talentalab.biz.id"),
        ):
            msg = email_builder.buat_email("<script>alert(1)</script> & Tim", "user@example.com")
            self.assertTrue(msg["Date"])
            self.assertTrue(msg["Message-ID"])
            self.assertIn("@talentalab.biz.id>", msg["Message-ID"])

            parts = {p.get_content_type(): p.get_payload(decode=True).decode("utf-8") for p in msg.walk() if not p.is_multipart()}
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt; &amp; Tim", parts["text/html"])
            self.assertNotIn("<script>alert(1)</script>", parts["text/html"])
            self.assertIn("<script>alert(1)</script> & Tim", parts["text/plain"])

            app = create_app()
            client = app.test_client()
            preview_html = client.get("/preview?nama=<script>alert(1)</script>").get_data(as_text=True)
            self.assertNotIn("<script>alert(1)</script>", preview_html)
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", preview_html)

    def test_quota_exceeded_stops_loop_and_reverts_to_new(self):
        fake_smtp = mock.MagicMock()
        fake_smtp.sendmail.side_effect = smtplib.SMTPDataError(
            550, b"5.4.5 Daily user sending quota exceeded."
        )

        with (
            mock.patch.object(config, "API_BASE_URL", self.base_url),
            mock.patch.object(config, "API_KEY", VALID_KEY),
            mock.patch.object(config, "WA_NUMBER", "628123456789"),
            mock.patch.object(config, "JEDA_MIN", 0),
            mock.patch.object(config, "JEDA_MAX", 0),
            mock.patch.object(sender, "koneksi_smtp", return_value=fake_smtp),
        ):
            sender.kirim_semua_api(dry_run=False, izinkan_duplikat=False)

        # Hanya uuid-1 yang sempat dicoba: pending -> new (bukan fail), uuid-2 tidak disentuh
        self.assertEqual(self.state.patch_log, [("uuid-1", "pending"), ("uuid-1", "new")])
        self.assertEqual(self.state.records[0]["status"], "new")
        self.assertEqual(self.state.records[1]["status"], "new")

    def test_daily_quota_respects_already_sent_today(self):
        # Set uuid-5 sebagai contacted hari ini
        self.state.records[4]["waktu_terkirim"] = f"{date.today().isoformat()}T08:00:00Z"
        fake_smtp = mock.MagicMock()

        with (
            mock.patch.object(config, "API_BASE_URL", self.base_url),
            mock.patch.object(config, "API_KEY", VALID_KEY),
            mock.patch.object(config, "WA_NUMBER", "628123456789"),
            mock.patch.object(config, "MAKS_PER_HARI", 1),
            mock.patch.object(config, "JEDA_MIN", 0),
            mock.patch.object(config, "JEDA_MAX", 0),
            mock.patch.object(sender, "koneksi_smtp", return_value=fake_smtp) as mock_conn,
        ):
            sender.kirim_semua_api(dry_run=False, izinkan_duplikat=False)
            # Kuota 1/1 sudah habis hari ini -> tidak buka SMTP dan tidak PATCH apa pun
            mock_conn.assert_not_called()
            self.assertEqual(self.state.patch_log, [])

        # Kalau MAKS_PER_HARI=2 dan sudah terkirim 1 hari ini -> hanya kirim 1 email (uuid-1)
        with (
            mock.patch.object(config, "API_BASE_URL", self.base_url),
            mock.patch.object(config, "API_KEY", VALID_KEY),
            mock.patch.object(config, "WA_NUMBER", "628123456789"),
            mock.patch.object(config, "MAKS_PER_HARI", 2),
            mock.patch.object(config, "JEDA_MIN", 0),
            mock.patch.object(config, "JEDA_MAX", 0),
            mock.patch.object(sender, "koneksi_smtp", return_value=fake_smtp),
        ):
            sender.kirim_semua_api(dry_run=False, izinkan_duplikat=False)
            self.assertEqual(self.state.patch_log, [("uuid-1", "pending"), ("uuid-1", "contacted")])

    def test_dashboard_csrf_and_basic_auth(self):
        with (
            mock.patch.object(config, "DATA_SOURCE", "api"),
            mock.patch.object(config, "API_BASE_URL", self.base_url),
            mock.patch.object(config, "API_KEY", VALID_KEY),
            mock.patch.object(config, "DASHBOARD_PASSWORD", ""),
        ):
            app = create_app()
            client = app.test_client()
            # POST tanpa HX-Request ditolak 403
            self.assertEqual(client.post("/kirim?mode=real").status_code, 403)
            # POST dengan Origin asing ditolak 403
            self.assertEqual(
                client.post(
                    "/kirim?mode=real",
                    headers={"HX-Request": "true", "Origin": "https://evil.example"},
                ).status_code,
                403,
            )

        # Basic Auth aktif saat DASHBOARD_PASSWORD diisi
        with (
            mock.patch.object(config, "DATA_SOURCE", "api"),
            mock.patch.object(config, "API_BASE_URL", self.base_url),
            mock.patch.object(config, "API_KEY", VALID_KEY),
            mock.patch.object(config, "DASHBOARD_USER", "admin"),
            mock.patch.object(config, "DASHBOARD_PASSWORD", "rahasia123"),
        ):
            app = create_app()
            client = app.test_client()
            self.assertEqual(client.get("/").status_code, 401)
            bad_token = base64.b64encode(b"admin:salah").decode()
            self.assertEqual(client.get("/", headers={"Authorization": f"Basic {bad_token}"}).status_code, 401)
            good_token = base64.b64encode(b"admin:rahasia123").decode()
            self.assertEqual(client.get("/", headers={"Authorization": f"Basic {good_token}"}).status_code, 200)


if __name__ == "__main__":
    unittest.main()
