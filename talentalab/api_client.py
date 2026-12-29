"""Client HTTP untuk Champion Marketing API (/api/v1/ssb/).

Menggunakan urllib bawaan Python tanpa dependency eksternal.
"""

import json
import time
from urllib import error as urlerror
from urllib import parse as urlparse
from urllib import request as urlrequest

from . import config

VALID_STATUSES = ("new", "pending", "contacted", "fail")
_RETRY_HTTP_CODES = {500, 502, 503, 504}
_MAX_PAGES = 200


class ApiError(Exception):
    """Error komunikasi atau response gagal dari Champion Marketing API."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def _extract_error_detail(raw_body: bytes) -> str:
    text = raw_body.decode("utf-8", errors="replace").strip()
    if not text:
        return ""
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return str(parsed.get("detail") or parsed.get("error") or parsed)
        return str(parsed)
    except ValueError:
        return text[:200]


def _request(
    method: str,
    path_or_url: str,
    payload: dict | None = None,
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    timeout: int | None = None,
    retries: int = 2,
):
    base = (base_url if base_url is not None else config.API_BASE_URL).strip().rstrip("/")
    key = (api_key if api_key is not None else config.API_KEY).strip()
    to = timeout if timeout is not None else config.API_TIMEOUT

    if not base:
        raise ApiError("API_BASE_URL belum diisi di .env.")

    if path_or_url.startswith(("http://", "https://")):
        url = path_or_url
    else:
        url = f"{base}/{path_or_url.lstrip('/')}"

    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "Accept": "application/json",
        "User-Agent": "TalentaLab-BulkEmail/1.0",
    }
    if key:
        headers["X-API-Key"] = key
    if body is not None:
        headers["Content-Type"] = "application/json"

    last_err: Exception | None = None
    for attempt in range(retries + 1):
        req = urlrequest.Request(url, data=body, headers=headers, method=method.upper())
        try:
            with urlrequest.urlopen(req, timeout=to) as resp:
                raw = resp.read()
                if not raw:
                    return {}
                return json.loads(raw.decode("utf-8"))
        except urlerror.HTTPError as e:
            raw = e.read() if hasattr(e, "read") else b""
            code, reason = e.code, e.reason
            try:
                e.close()
            except Exception:
                pass
            detail = _extract_error_detail(raw)
            if code in _RETRY_HTTP_CODES and attempt < retries:
                last_err = ApiError(
                    f"Server API error ({code}): {detail or reason}",
                    status_code=code,
                )
                time.sleep(0.5 * (attempt + 1))
                continue
            if code == 401:
                raise ApiError(
                    "Autentikasi API gagal (401). Periksa API_KEY di .env.",
                    status_code=401,
                ) from e
            if code == 400:
                raise ApiError(
                    f"Request API tidak valid (400): {detail or reason}",
                    status_code=400,
                ) from e
            if code == 404:
                raise ApiError(
                    f"Data tidak ditemukan di API (404): {url}",
                    status_code=404,
                ) from e
            raise ApiError(
                f"API error ({code}): {detail or reason}",
                status_code=code,
            ) from e
        except (urlerror.URLError, TimeoutError, OSError) as e:
            reason = getattr(e, "reason", e)
            last_err = ApiError(f"Tidak dapat terhubung ke API ({base}): {reason}")
            if attempt < retries:
                time.sleep(0.5 * (attempt + 1))
                continue
            raise last_err from e

    if last_err:
        raise last_err
    return {}


def list_ssb(
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    timeout: int | None = None,
    page_size: int = 500,
    **filters,
) -> list[dict]:
    """Ambil semua record SSB dari GET /api/v1/ssb/ dengan mengikuti pagination `next`."""
    params = {k: str(v) for k, v in filters.items() if v is not None and str(v).strip() != ""}
    params["page_size"] = str(min(max(int(page_size), 1), 500))
    query = urlparse.urlencode(params)
    next_url: str | None = f"/api/v1/ssb/?{query}" if query else "/api/v1/ssb/"

    items: list[dict] = []
    for _ in range(_MAX_PAGES):
        if not next_url:
            break
        data = _request("GET", next_url, base_url=base_url, api_key=api_key, timeout=timeout)
        if isinstance(data, list):
            items.extend(data)
            break
        results = data.get("results")
        if isinstance(results, list):
            items.extend(results)
        next_url = data.get("next") or None
    return items


def get_ssb(
    ssb_id: str,
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    timeout: int | None = None,
) -> dict:
    """Ambil detail satu SSB berdasarkan UUID."""
    return _request(
        "GET",
        f"/api/v1/ssb/{ssb_id}/",
        base_url=base_url,
        api_key=api_key,
        timeout=timeout,
    )


def update_status(
    ssb_id: str,
    status: str,
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    timeout: int | None = None,
) -> dict:
    """Update status SSB via PATCH /api/v1/ssb/{ssb_id}/."""
    return update_ssb(ssb_id, {"status": status}, base_url=base_url, api_key=api_key, timeout=timeout)


def create_ssb(
    payload: dict,
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    timeout: int | None = None,
) -> dict:
    """Tambah SSB baru via POST /api/v1/ssb/."""
    body = {k: str(v).strip() for k, v in (payload or {}).items() if v is not None and str(v).strip() != ""}
    for wajib in ("nama_ssb", "kota_kab", "provinsi"):
        if not body.get(wajib):
            raise ValueError(f"Field wajib '{wajib}' harus diisi.")
    if "status" in body:
        st = body["status"].lower()
        if st not in VALID_STATUSES:
            raise ValueError(f"Status API tidak valid: {st!r}. Pilih: {', '.join(VALID_STATUSES)}")
        body["status"] = st
    return _request(
        "POST",
        "/api/v1/ssb/",
        body,
        base_url=base_url,
        api_key=api_key,
        timeout=timeout,
    )


def update_ssb(
    ssb_id: str,
    fields: dict,
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    timeout: int | None = None,
) -> dict:
    """Update field SSB via PATCH /api/v1/ssb/{ssb_id}/ (email, status, wa, dll.)."""
    body = {}
    for k, v in (fields or {}).items():
        if k in ("id", "waktu_terkirim", "waktu_input_data"):
            continue
        if v is None:
            continue
        val = str(v).strip()
        if k == "status":
            val = val.lower()
            if val not in VALID_STATUSES:
                raise ValueError(f"Status API tidak valid: {v!r}. Pilih: {', '.join(VALID_STATUSES)}")
        body[k] = val
    if not body:
        raise ValueError("Tidak ada field yang diubah.")
    return _request(
        "PATCH",
        f"/api/v1/ssb/{ssb_id}/",
        body,
        base_url=base_url,
        api_key=api_key,
        timeout=timeout,
    )


def _format_waktu(value) -> str:
    s = str(value or "").strip()
    if not s:
        return ""
    # Rapikan format ISO 8601 (mis. 2026-11-29T18:10:05.123456Z -> 2026-11-29 18:10:05)
    if "T" in s and len(s) >= 19:
        return s[:19].replace("T", " ")
    return s


def ke_internal(item: dict) -> dict:
    """Konversi record SSB dari API ke format dict internal penerima."""
    nama_pemilik = str(item.get("nama_pemilik") or "").strip()
    nama_pelatih = str(item.get("nama_pelatih") or "").strip()
    return {
        "id": str(item.get("id") or "").strip(),
        "nama": nama_pemilik or nama_pelatih,
        "email": str(item.get("email") or "").strip(),
        "wa": str(item.get("wa") or "").strip(),
        "nama_ssb": str(item.get("nama_ssb") or "").strip(),
        "kota": str(item.get("kota_kab") or "").strip(),
        "provinsi": str(item.get("provinsi") or "").strip(),
        "sumber": str(item.get("sumber_data") or "").strip(),
        "status": str(item.get("status") or "").strip(),
        "status_wa": str(item.get("status_wa") or "").strip().lower(),
        "waktu": _format_waktu(item.get("waktu_terkirim")),
    }


# ---------------------------------------------------------------------------
# Trial (/api/v1/trials/) — pendaftar trial dari landing page
# ---------------------------------------------------------------------------

TRIAL_STATUSES = ("new", "pending", "contacted", "converted", "fail")


def list_trials(
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    timeout: int | None = None,
    page_size: int = 500,
    **filters,
) -> list[dict]:
    """Ambil semua pendaftar trial dari GET /api/v1/trials/ (mengikuti pagination `next`).

    Filter yang didukung API: status, dapat_info_dari, search, ordering,
    waktu_input_after, waktu_input_before.
    """
    params = {k: str(v) for k, v in filters.items() if v is not None and str(v).strip() != ""}
    params["page_size"] = str(min(max(int(page_size), 1), 500))
    next_url: str | None = f"/api/v1/trials/?{urlparse.urlencode(params)}"

    items: list[dict] = []
    for _ in range(_MAX_PAGES):
        if not next_url:
            break
        data = _request("GET", next_url, base_url=base_url, api_key=api_key, timeout=timeout)
        if isinstance(data, list):
            items.extend(data)
            break
        results = data.get("results")
        if isinstance(results, list):
            items.extend(results)
        next_url = data.get("next") or None
    return items


def update_trial_status(
    trial_id: str,
    status: str,
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    timeout: int | None = None,
) -> dict:
    """Update status trial via PATCH /api/v1/trials/{trial_id}/."""
    st = str(status or "").strip().lower()
    if st not in TRIAL_STATUSES:
        raise ValueError(f"Status trial tidak valid: {status!r}. Pilih: {', '.join(TRIAL_STATUSES)}")
    return _request(
        "PATCH",
        f"/api/v1/trials/{trial_id}/",
        {"status": st},
        base_url=base_url,
        api_key=api_key,
        timeout=timeout,
    )


def trial_ke_internal(item: dict) -> dict:
    """Konversi record trial dari API ke dict untuk tabel dashboard."""
    depan = str(item.get("firstname") or "").strip()
    belakang = str(item.get("lastname") or "").strip()
    jumlah = item.get("jumlah_player")
    return {
        "id": str(item.get("id") or "").strip(),
        "nama": " ".join(p for p in (depan, belakang) if p),
        "nama_ssb": str(item.get("nama_ssb") or "").strip(),
        "email": str(item.get("email") or "").strip(),
        "telepon": str(item.get("nomor_telpon") or "").strip(),
        "jumlah_player": jumlah if jumlah not in (None, "") else None,
        "info_dari": str(item.get("dapat_info_dari") or "").strip(),
        "status": str(item.get("status") or "").strip().lower(),
        "waktu_input": _format_waktu(item.get("waktu_input_data")),
        "waktu_terkirim": _format_waktu(item.get("waktu_terkirim")),
    }
