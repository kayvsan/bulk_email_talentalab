"""Model konten email berbasis daftar bagian (versi 2).

Struktur dokumen:
    {
        "versi": 2,
        "tema": "dark" | "light" | "custom",
        "warna": {"latar", "teks", "aksen", "kartu"},  # dipakai tema custom
        "subject": "...",
        "bagian": [{"jenis": "...", ...}, ...],
        "footer": "... {unsub} ..."
    }

JENIS menjadi satu sumber kebenaran untuk form dashboard, validasi, dan contoh bagian baru.
"""

import copy
import json
import os
from pathlib import Path
from typing import Any

from . import config
from .config import ConfigError
from .themes import TEMA, TEMA_DEFAULT, WARNA_CUSTOM, rapikan_warna

MAKS_BAGIAN = 30
MAX_SUBJECT = 250
MAX_FOOTER = 500

ALLOWED_LINK_PREFIXES = ("https://", "http://", "mailto:")
ALLOWED_LINK_TOKENS = ("{wa_link}", "{website}")

JENIS: dict[str, dict[str, Any]] = {
    "badge": {
        "label": "Badge",
        "deskripsi": "Tag singkat + teks label di atas judul",
        "max_tag": 50,
        "max_teks": 150,
    },
    "judul": {
        "label": "Judul besar",
        "deskripsi": "1–4 baris teks; baris ke-2 memakai warna aksen",
        "min_baris": 1,
        "max_baris": 4,
        "max_per_baris": 100,
    },
    "teks": {
        "label": "Teks",
        "deskripsi": "Paragraf (baris kosong = paragraf baru), dukung **tebal**",
        "max_isi": 2000,
    },
    "kartu": {
        "label": "Kartu fitur",
        "deskripsi": "1–8 kartu (2 per baris), bisa disorot warna aksen",
        "min_items": 1,
        "max_items": 8,
        "max_label": 80,
        "max_judul": 100,
        "max_isi": 400,
    },
    "tombol": {
        "label": "Tombol",
        "deskripsi": "1–3 tombol aksi (utama / sekunder)",
        "min_items": 1,
        "max_items": 3,
        "max_label": 80,
        "max_link": 500,
    },
    "poin": {
        "label": "Daftar poin",
        "deskripsi": "Satu poin per baris, dukung **tebal**",
        "max_isi": 2000,
    },
    "garis": {
        "label": "Garis pemisah",
        "deskripsi": "Garis horizontal pemisah antar bagian",
    },
}

_LEGACY_KEYS = {
    "subject",
    "badge_label",
    "badge_text",
    "headline_1",
    "headline_2",
    "headline_3",
    "sapaan",
    "paragraf_1",
    "paragraf_2",
    "kartu1_label",
    "kartu1_judul",
    "kartu1_isi",
    "kartu2_label",
    "kartu2_judul",
    "kartu2_isi",
    "kartu3_label",
    "kartu3_judul",
    "kartu3_isi",
    "kartu4_label",
    "kartu4_judul",
    "kartu4_isi",
    "tombol_wa",
    "tombol_fitur",
    "penutup",
    "footer_text",
}


def contoh_bagian(jenis: str) -> dict[str, Any]:
    """Kembalikan struktur contoh untuk bagian baru sesuai jenis."""
    if jenis == "badge":
        return {"jenis": "badge", "tag": "INFO", "teks": "Teks badge baru"}
    if jenis == "judul":
        return {"jenis": "judul", "baris": "Judul Baris 1\nBaris Aksen"}
    if jenis == "teks":
        return {"jenis": "teks", "isi": "Tulis paragraf di sini.", "sapaan": False, "ukuran": "normal"}
    if jenis == "kartu":
        return {
            "jenis": "kartu",
            "items": [
                {"label": "01 · FITUR", "judul": "Judul fitur", "isi": "Deskripsi singkat fitur.", "sorot": False}
            ],
        }
    if jenis == "tombol":
        return {
            "jenis": "tombol",
            "items": [
                {"label": "Hubungi Kami →", "link": "{wa_link}", "gaya": "utama"}
            ],
        }
    if jenis == "poin":
        return {"jenis": "poin", "isi": "Poin pertama\nPoin kedua"}
    if jenis == "garis":
        return {"jenis": "garis"}
    raise ConfigError(f"Jenis bagian tidak dikenal: {jenis!r}")


def default_konten() -> dict[str, Any]:
    """Konten default yang menghasilkan tampilan sama dengan template awal."""
    return {
        "versi": 2,
        "tema": TEMA_DEFAULT,
        "warna": dict(WARNA_CUSTOM),
        "subject": config.EMAIL_SUBJECT,
        "bagian": [
            {
                "jenis": "badge",
                "tag": "NEW",
                "teks": "Football development platform",
            },
            {
                "jenis": "judul",
                "baris": "Develop\nPlayers.\nManage teams.",
            },
            {
                "jenis": "teks",
                "isi": (
                    "Halo {nama},\n\n"
                    "Masih mencatat perkembangan pemain, jadwal latihan, dan line-up di kertas atau grup WhatsApp?\n\n"
                    "**TalentaLab** menyatukan pertumbuhan pemain, latihan, persiapan pertandingan, dan analitik "
                    "performa dalam satu aplikasi, dibuat untuk akademi, SSB, dan staf pelatih."
                ),
                "sapaan": True,
                "ukuran": "normal",
            },
            {
                "jenis": "kartu",
                "items": [
                    {
                        "label": "01 · PLAYER GROWTH",
                        "judul": "Profil pemain",
                        "isi": "Posisi, nomor punggung, atribut fisik, dan catatan pertumbuhan dari musim ke musim.",
                        "sorot": False,
                    },
                    {
                        "label": "02 · TRAINING",
                        "judul": "Jadwal & absensi",
                        "isi": "Buat dan bagikan jadwal latihan, catat kehadiran pemain.",
                        "sorot": False,
                    },
                    {
                        "label": "03 · MATCH PREP",
                        "judul": "Skuad & line-up",
                        "isi": "Susun skuad dan formasi pertandingan dengan cepat.",
                        "sorot": False,
                    },
                    {
                        "label": "04 · PERFORMANCE",
                        "judul": "Evaluasi & analitik",
                        "isi": "Penilaian 5 aspek: teknik, taktik, fisik, mental, sikap. Plus progres 6 bulan.",
                        "sorot": True,
                    },
                ],
            },
            {
                "jenis": "tombol",
                "items": [
                    {
                        "label": "Contact Us →",
                        "link": "{wa_link}",
                        "gaya": "utama",
                    },
                    {
                        "label": "Explore features →",
                        "link": "{website}#features",
                        "gaya": "sekunder",
                    },
                ],
            },
            {
                "jenis": "teks",
                "isi": "Salam olahraga,\n**{pengirim}**",
                "sapaan": False,
                "ukuran": "kecil",
            },
        ],
        "footer": (
            "Anda menerima email ini karena terdaftar sebagai kontak akademi/SSB kami. "
            "Tidak ingin menerima email lagi? Balas dengan kata **BERHENTI** atau kirim ke {unsub}."
        ),
    }


def _norm(val: Any) -> str:
    if not isinstance(val, str):
        return ""
    return val.replace("\r\n", "\n").replace("\r", "\n").strip()


def validasi_link_mentah(link: str, konteks: str = "Link") -> str:
    """Validasi link pada editor/dokumen: hanya https://, http://, mailto:, {wa_link}, atau {website}..."""
    s = _norm(link)
    if not s:
        raise ConfigError(f"{konteks}: link tidak boleh kosong.")
    if len(s) > JENIS["tombol"]["max_link"]:
        raise ConfigError(f"{konteks}: link melebihi {JENIS['tombol']['max_link']} karakter.")
    low = s.lower()
    if any(low.startswith(p) for p in ALLOWED_LINK_PREFIXES):
        return s
    if s == "{wa_link}" or s.startswith("{website}"):
        return s
    raise ConfigError(
        f"{konteks}: link '{s}' tidak diizinkan. Gunakan https://, http://, mailto:, {{wa_link}}, atau {{website}}."
    )


def validasi_link_terisi(url: str, konteks: str = "Link") -> str:
    """Validasi ulang link setelah placeholder diisi: wajib diawali https://, http://, atau mailto:."""
    s = _norm(url)
    low = s.lower()
    if not any(low.startswith(p) for p in ALLOWED_LINK_PREFIXES):
        raise ConfigError(
            f"{konteks}: link setelah interpolasi ('{s}') tidak menggunakan skema https://, http://, atau mailto:."
        )
    return s


def _validasi_bagian(raw: Any, idx: int) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ConfigError(f"Bagian {idx}: format bagian harus berupa objek JSON.")
    jenis = str(raw.get("jenis") or "").strip().lower()
    if jenis not in JENIS:
        raise ConfigError(f"Bagian {idx}: jenis '{jenis}' tidak dikenal.")
    spec = JENIS[jenis]
    prefix = f"Bagian {idx} ({spec['label']})"

    if jenis == "badge":
        tag = _norm(raw.get("tag"))
        teks = _norm(raw.get("teks"))
        if not tag:
            raise ConfigError(f"{prefix}: tag tidak boleh kosong.")
        if len(tag) > spec["max_tag"]:
            raise ConfigError(f"{prefix}: tag maksimal {spec['max_tag']} karakter.")
        if not teks:
            raise ConfigError(f"{prefix}: teks tidak boleh kosong.")
        if len(teks) > spec["max_teks"]:
            raise ConfigError(f"{prefix}: teks maksimal {spec['max_teks']} karakter.")
        return {"jenis": "badge", "tag": tag, "teks": teks}

    if jenis == "judul":
        baris_raw = _norm(raw.get("baris"))
        baris_list = [b.strip() for b in baris_raw.split("\n") if b.strip()]
        if len(baris_list) < spec["min_baris"]:
            raise ConfigError(f"{prefix}: minimal {spec['min_baris']} baris teks.")
        if len(baris_list) > spec["max_baris"]:
            raise ConfigError(f"{prefix}: maksimal {spec['max_baris']} baris teks.")
        for bi, b in enumerate(baris_list, 1):
            if len(b) > spec["max_per_baris"]:
                raise ConfigError(f"{prefix}, baris {bi}: maksimal {spec['max_per_baris']} karakter.")
        return {"jenis": "judul", "baris": "\n".join(baris_list)}

    if jenis == "teks":
        isi = _norm(raw.get("isi"))
        if not isi:
            raise ConfigError(f"{prefix}: isi teks tidak boleh kosong.")
        if len(isi) > spec["max_isi"]:
            raise ConfigError(f"{prefix}: isi maksimal {spec['max_isi']} karakter.")
        sapaan = bool(raw.get("sapaan", False))
        ukuran = str(raw.get("ukuran") or "normal").strip().lower()
        if ukuran not in ("normal", "kecil"):
            raise ConfigError(f"{prefix}: ukuran harus 'normal' atau 'kecil'.")
        return {"jenis": "teks", "isi": isi, "sapaan": sapaan, "ukuran": ukuran}

    if jenis == "kartu":
        items = raw.get("items")
        if not isinstance(items, list):
            raise ConfigError(f"{prefix}: daftar item kartu tidak valid.")
        if not (spec["min_items"] <= len(items) <= spec["max_items"]):
            raise ConfigError(f"{prefix}: jumlah kartu harus {spec['min_items']}–{spec['max_items']}.")
        clean_items = []
        for ii, it in enumerate(items, 1):
            if not isinstance(it, dict):
                raise ConfigError(f"{prefix}, kartu {ii}: format item tidak valid.")
            lbl = _norm(it.get("label"))
            jdl = _norm(it.get("judul"))
            isi = _norm(it.get("isi"))
            if not lbl:
                raise ConfigError(f"{prefix}, kartu {ii}: label tidak boleh kosong.")
            if len(lbl) > spec["max_label"]:
                raise ConfigError(f"{prefix}, kartu {ii}: label maksimal {spec['max_label']} karakter.")
            if not jdl:
                raise ConfigError(f"{prefix}, kartu {ii}: judul tidak boleh kosong.")
            if len(jdl) > spec["max_judul"]:
                raise ConfigError(f"{prefix}, kartu {ii}: judul maksimal {spec['max_judul']} karakter.")
            if not isi:
                raise ConfigError(f"{prefix}, kartu {ii}: isi tidak boleh kosong.")
            if len(isi) > spec["max_isi"]:
                raise ConfigError(f"{prefix}, kartu {ii}: isi maksimal {spec['max_isi']} karakter.")
            clean_items.append({
                "label": lbl,
                "judul": jdl,
                "isi": isi,
                "sorot": bool(it.get("sorot", False)),
            })
        return {"jenis": "kartu", "items": clean_items}

    if jenis == "tombol":
        items = raw.get("items")
        if not isinstance(items, list):
            raise ConfigError(f"{prefix}: daftar item tombol tidak valid.")
        if not (spec["min_items"] <= len(items) <= spec["max_items"]):
            raise ConfigError(f"{prefix}: jumlah tombol harus {spec['min_items']}–{spec['max_items']}.")
        clean_items = []
        for ii, it in enumerate(items, 1):
            if not isinstance(it, dict):
                raise ConfigError(f"{prefix}, item {ii}: format item tidak valid.")
            lbl = _norm(it.get("label"))
            if not lbl:
                raise ConfigError(f"{prefix}, item {ii}: label tombol tidak boleh kosong.")
            if len(lbl) > spec["max_label"]:
                raise ConfigError(f"{prefix}, item {ii}: label maksimal {spec['max_label']} karakter.")
            link = validasi_link_mentah(it.get("link", ""), konteks=f"{prefix}, item {ii}")
            gaya = str(it.get("gaya") or "utama").strip().lower()
            if gaya not in ("utama", "sekunder"):
                raise ConfigError(f"{prefix}, item {ii}: gaya harus 'utama' atau 'sekunder'.")
            clean_items.append({"label": lbl, "link": link, "gaya": gaya})
        return {"jenis": "tombol", "items": clean_items}

    if jenis == "poin":
        isi_raw = _norm(raw.get("isi"))
        poin_list = [p.strip() for p in isi_raw.split("\n") if p.strip()]
        if not poin_list:
            raise ConfigError(f"{prefix}: minimal 1 poin.")
        isi = "\n".join(poin_list)
        if len(isi) > spec["max_isi"]:
            raise ConfigError(f"{prefix}: isi maksimal {spec['max_isi']} karakter.")
        return {"jenis": "poin", "isi": isi}

    # jenis == "garis"
    return {"jenis": "garis"}


def validasi_dokumen(doc: Any) -> dict[str, Any]:
    """Validasi dan normalisasi seluruh dokumen konten email."""
    if not isinstance(doc, dict):
        raise ConfigError("Format konten tidak valid: harus berupa JSON object.")

    tema = _norm(doc.get("tema")).lower() or TEMA_DEFAULT
    if tema not in TEMA:
        raise ConfigError(f"Warna email '{tema}' tidak dikenal. Pilih: {', '.join(TEMA)}.")

    warna = rapikan_warna(doc.get("warna"))

    subject = _norm(doc.get("subject"))
    if not subject:
        raise ConfigError("Subject email tidak boleh kosong.")
    if len(subject) > MAX_SUBJECT:
        raise ConfigError(f"Subject email maksimal {MAX_SUBJECT} karakter.")

    footer = _norm(doc.get("footer"))
    if not footer:
        raise ConfigError("Footer email tidak boleh kosong.")
    if len(footer) > MAX_FOOTER:
        raise ConfigError(f"Footer email maksimal {MAX_FOOTER} karakter.")
    if "{unsub}" not in footer:
        raise ConfigError("Footer wajib memuat placeholder {unsub} untuk tautan berhenti berlangganan.")

    bagian_raw = doc.get("bagian")
    if not isinstance(bagian_raw, list):
        raise ConfigError("Field 'bagian' harus berupa daftar (array).")
    if len(bagian_raw) > MAKS_BAGIAN:
        raise ConfigError(f"Jumlah bagian melebihi batas maksimal ({MAKS_BAGIAN}).")

    bagian_clean = [_validasi_bagian(b, idx) for idx, b in enumerate(bagian_raw, 1)]
    return {
        "versi": 2,
        "tema": tema,
        "warna": warna,
        "subject": subject,
        "bagian": bagian_clean,
        "footer": footer,
    }


def _konversi_format_lama(raw: dict[str, Any]) -> dict[str, Any]:
    """Konversi konten.json format lama (flat key) ke dokumen versi 2."""
    if raw and not any(k in _LEGACY_KEYS for k in raw):
        raise ConfigError("Format file konten tidak dikenal (bukan format v2 maupun format lama).")

    doc = default_konten()
    if isinstance(raw.get("subject"), str) and raw["subject"].strip():
        doc["subject"] = raw["subject"]

    # Bagian 0: badge
    badge = doc["bagian"][0]
    if isinstance(raw.get("badge_label"), str):
        badge["tag"] = raw["badge_label"]
    if isinstance(raw.get("badge_text"), str):
        badge["teks"] = raw["badge_text"]

    # Bagian 1: judul
    judul_lines = doc["bagian"][1]["baris"].split("\n")
    for i, k in enumerate(("headline_1", "headline_2", "headline_3")):
        if isinstance(raw.get(k), str):
            judul_lines[i] = raw[k]
    doc["bagian"][1]["baris"] = "\n".join(judul_lines)

    # Bagian 2: teks pembuka (sapaan + paragraf_1 + paragraf_2)
    teks_parts = doc["bagian"][2]["isi"].split("\n\n")
    for i, k in enumerate(("sapaan", "paragraf_1", "paragraf_2")):
        if isinstance(raw.get(k), str):
            teks_parts[i] = raw[k]
    doc["bagian"][2]["isi"] = "\n\n".join(teks_parts)

    # Bagian 3: 4 kartu
    for i in range(4):
        n = i + 1
        item = doc["bagian"][3]["items"][i]
        if isinstance(raw.get(f"kartu{n}_label"), str):
            item["label"] = raw[f"kartu{n}_label"]
        if isinstance(raw.get(f"kartu{n}_judul"), str):
            item["judul"] = raw[f"kartu{n}_judul"]
        if isinstance(raw.get(f"kartu{n}_isi"), str):
            item["isi"] = raw[f"kartu{n}_isi"]

    # Bagian 4: 2 tombol
    if isinstance(raw.get("tombol_wa"), str):
        doc["bagian"][4]["items"][0]["label"] = raw["tombol_wa"]
    if isinstance(raw.get("tombol_fitur"), str):
        doc["bagian"][4]["items"][1]["label"] = raw["tombol_fitur"]

    # Bagian 5: penutup
    if isinstance(raw.get("penutup"), str):
        doc["bagian"][5]["isi"] = raw["penutup"]

    # Footer
    if isinstance(raw.get("footer_text"), str):
        doc["footer"] = raw["footer_text"]

    return doc


def muat(path: Path | None = None) -> dict[str, Any]:
    """Muat dokumen konten email. Mengonversi format lama otomatis; file rusak -> ConfigError."""
    p = path or config.CONTENT_FILE
    if not p.exists():
        return default_konten()

    try:
        with open(p, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except Exception as e:
        raise ConfigError(f"File konten rusak ({p.name}): {e}") from e

    if not isinstance(raw, dict):
        raise ConfigError(f"Format file konten ({p.name}) tidak valid: harus JSON object.")

    if "bagian" not in raw:
        converted = _konversi_format_lama(raw)
        return validasi_dokumen(converted)

    doc = copy.deepcopy(raw)
    if "subject" not in doc or doc["subject"] is None:
        doc["subject"] = config.EMAIL_SUBJECT
    return validasi_dokumen(doc)


def simpan(doc: dict[str, Any], path: Path | None = None) -> bool:
    """Validasi dan simpan dokumen konten secara atomik. Hapus file jika sama dengan default."""
    p = path or config.CONTENT_FILE
    clean = validasi_dokumen(doc)
    default = default_konten()

    # Jika sama persis dengan default, hapus file agar kembali ke default bersih
    if (
        clean["tema"] == default["tema"]
        and clean["warna"] == default["warna"]
        and clean["subject"] == default["subject"]
        and clean["bagian"] == default["bagian"]
        and clean["footer"] == default["footer"]
    ):
        if p.exists():
            p.unlink()
        return True

    to_write: dict[str, Any] = {
        "versi": 2,
        "tema": clean["tema"],
        "warna": clean["warna"],
        "bagian": clean["bagian"],
        "footer": clean["footer"],
    }
    # Hanya simpan subject jika berbeda dari .env agar EMAIL_SUBJECT di .env tetap berlaku
    if clean["subject"] != config.EMAIL_SUBJECT:
        to_write["subject"] = clean["subject"]

    p.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = p.with_suffix(".tmp")
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(to_write, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, p)
        return True
    except Exception as e:
        tmp_path.unlink(missing_ok=True)
        raise ConfigError(f"Gagal menyimpan file konten: {e}") from e


def reset(path: Path | None = None) -> bool:
    """Hapus file konten kustom agar kembali ke default."""
    p = path or config.CONTENT_FILE
    if p.exists():
        p.unlink()
    return True
