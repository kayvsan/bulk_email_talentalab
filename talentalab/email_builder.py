"""Menyusun isi email (subject, HTML, teks) dari dokumen bagian konten & kerangka template."""

import html
import re
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr, formatdate, make_msgid
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from . import config, content
from .config import ConfigError
from .themes import palet


@lru_cache(maxsize=None)
def _template(ext: str) -> str:
    path = config.EMAIL_TEMPLATE_DIR / f"{config.EMAIL_TEMPLATE}.{ext}"
    return path.read_text(encoding="utf-8")


def reload_templates():
    """Hapus cache template jika template diubah."""
    _template.cache_clear()


def get_wa_link() -> str:
    """Bangun link wa.me dari WA_NUMBER."""
    clean = "".join(filter(str.isdigit, config.WA_NUMBER))
    if not clean:
        raise ConfigError("WA_NUMBER belum diisi di .env. Tombol 'Contact Us (WhatsApp)' butuh nomor WhatsApp.")
    if clean.startswith("0"):
        clean = "62" + clean[1:]
    elif clean.startswith("8"):
        clean = "62" + clean
    if not clean.startswith("62") or not 10 <= len(clean) <= 15:
        raise ConfigError(f"WA_NUMBER '{config.WA_NUMBER}' tidak valid. Gunakan format 08xxxxxxxxxx atau 628xxxxxxxxxx.")
    return f"https://wa.me/{clean}?text={quote(config.WA_TEXT)}"


def _bersihkan_header(teks: str) -> str:
    """Hapus CR/LF agar tidak terjadi email header injection."""
    return " ".join(str(teks or "").replace("\r", " ").replace("\n", " ").split())


def _interpolate_tokens(teks: str, tokens: dict[str, str]) -> str:
    """Ganti token {nama}, {nama_ssb}, dll dalam satu lintasan regex.
    Token tak dikenal dibiarkan utuh."""
    pattern = re.compile(r"\{([a-zA-Z0-9_]+)\}")

    def _replace(match):
        key = match.group(1)
        return tokens.get(key, match.group(0))

    return pattern.sub(_replace, teks)


def _render_markdown_html(teks: str) -> str:
    """Konversi **teks** menjadi <b>teks</b> dan baris baru menjadi <br>."""
    bold_pattern = re.compile(r"\*\*(.+?)\*\*")
    res = bold_pattern.sub(r"<b>\1</b>", teks)
    res = res.replace("\r\n", "\n").replace("\n", "<br>")
    return res


def _strip_markdown_text(teks: str) -> str:
    """Buang tanda ** untuk versi teks plain."""
    return teks.replace("**", "")


def _proses_html(teks: str, tokens_html: dict[str, str], bold_style: str = "") -> str:
    esc = html.escape(str(teks), quote=True)
    interp = _interpolate_tokens(esc, tokens_html)
    rendered = _render_markdown_html(interp)
    if bold_style:
        rendered = rendered.replace("<b>", f'<b style="{bold_style}">')
    return rendered


def _proses_txt(teks: str, tokens_raw: dict[str, str]) -> str:
    return _strip_markdown_text(_interpolate_tokens(str(teks), tokens_raw))


def format_subject(template: str, nama: str, nama_ssb: str = "", kota: str = "",
                   tokens: dict[str, str] | None = None) -> str:
    """Isi placeholder di subject; jika nama kosong, rapikan tanda baca.
    `tokens` berisi placeholder tambahan ({provinsi}, {pengirim}, dll)."""
    nilai = dict(tokens or {})
    nilai["nama_ssb"] = (nama_ssb or "").strip() or "SSB Anda"
    nilai["kota"] = (kota or "").strip()

    res = template
    nama_bersih = (nama or "").strip()
    if nama_bersih:
        nilai["nama"] = nama_bersih
    elif "{nama}" in res:
        res = (res.replace("{nama},", "").replace("{nama} -", "")
               .replace("{nama}:", "").replace("{nama}", "").strip())
        if res and res[0].islower():
            res = res[0].upper() + res[1:]
        res = res or "Kelola perkembangan pemain & tim SSB Anda dalam satu aplikasi"
    # Satu lintasan: isi data penerima tidak diproses ulang sebagai placeholder
    return _bersihkan_header(_interpolate_tokens(res, nilai))


# ---------------- Renderer per jenis bagian ----------------

def _render_badge(b: dict, tokens_html: dict, tokens_raw: dict, w: dict) -> tuple[str, str]:
    tag_h = _proses_html(b["tag"], tokens_html)
    teks_h = _proses_html(b["teks"], tokens_html)
    html_out = (
        '  <tr><td style="padding:0 8px 0 8px;">\n'
        f'    <span style="display:inline-block; border:1px solid {w["badge_garis"]}; background:{w["badge_latar"]}; '
        f'border-radius:40px; padding:5px 12px 5px 5px; font-size:13px; font-weight:600; color:{w["badge_teks"]};">\n'
        f'      <span style="background:{w["aksen_latar"]}; color:{w["di_aksen"]}; border-radius:40px; padding:2px 9px; '
        f'font-size:11px; font-weight:700; margin-right:6px;">{tag_h}</span>{teks_h}\n'
        '    </span>\n'
        '  </td></tr>'
    )
    txt_out = f"[{_proses_txt(b['tag'], tokens_raw)}] {_proses_txt(b['teks'], tokens_raw)}"
    return html_out, txt_out


def _render_judul(b: dict, tokens_html: dict, tokens_raw: dict, w: dict) -> tuple[str, str]:
    lines = [ln.strip() for ln in b["baris"].split("\n") if ln.strip()]
    spans = []
    for i, ln in enumerate(lines):
        color = w["aksen"] if i == 1 else w["teks"]
        spans.append(f'      <span style="color:{color};">{_proses_html(ln, tokens_html)}</span>')
    joined = "<br>\n".join(spans)
    html_out = (
        '  <tr><td style="padding:22px 8px 0 8px;">\n'
        '    <h1 style="margin:0; font-family:Anton, Impact, \'Haettenschweiler\', \'Arial Black\', \'Helvetica Neue\', Arial, sans-serif; '
        'font-weight:900; font-synthesis:none; font-size:56px; line-height:1.02; letter-spacing:0.5px; text-transform:uppercase;">\n'
        f'{joined}\n'
        '    </h1>\n'
        '  </td></tr>'
    )
    txt_out = " ".join(_proses_txt(ln, tokens_raw) for ln in lines)
    return html_out, txt_out


def _render_teks(b: dict, tokens_html: dict, tokens_raw: dict, w: dict) -> tuple[str, str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", b["isi"]) if p.strip()]
    kecil = b.get("ukuran") == "kecil"
    sapaan = bool(b.get("sapaan"))
    font_css = "font-size:15px; line-height:1.6;" if kecil else "font-size:16px; line-height:1.65;"

    p_tags = []
    for i, p in enumerate(paras):
        mb = "0" if i == len(paras) - 1 else "14px"
        p_html = _proses_html(p, tokens_html, bold_style=f"color:{w['teks']};")
        if sapaan and i == 0:
            p_tags.append(f'    <p style="margin:0 0 {mb} 0; color:{w["teks"]}; font-weight:600;">{p_html}</p>')
        else:
            p_tags.append(f'    <p style="margin:0 0 {mb} 0;">{p_html}</p>')
    html_out = (
        f'  <tr><td style="padding:26px 8px 0 8px; {font_css} color:{w["isi"]};">\n'
        + "\n".join(p_tags)
        + "\n  </td></tr>"
    )
    txt_out = "\n\n".join(_proses_txt(p, tokens_raw) for p in paras)
    return html_out, txt_out


def _render_kartu(b: dict, tokens_html: dict, tokens_raw: dict, w: dict) -> tuple[str, str]:
    items = b["items"]
    rows_html = []
    txt_lines = []
    for i in range(0, len(items), 2):
        pair = items[i:i + 2]
        cells = []
        for j, it in enumerate(pair):
            lbl_h = _proses_html(it["label"], tokens_html)
            jdl_h = _proses_html(it["judul"], tokens_html)
            isi_h = _proses_html(it["isi"], tokens_html)
            if it.get("sorot"):
                td_style = f"background:{w['aksen_latar']}; border-radius:16px; padding:18px;"
                c_lbl, c_jdl, c_isi = w["di_aksen"], w["di_aksen"], w["di_aksen_isi"]
            else:
                latar, garis = w["kartu"][(i + j) % len(w["kartu"])]
                td_style = f"background:{latar}; border:1px solid {garis}; border-radius:16px; padding:18px;"
                c_lbl, c_jdl, c_isi = w["kartu_label"], w["kartu_teks"], w["kartu_isi"]
            cells.append(
                f'        <td width="50%" valign="top" style="{td_style}">\n'
                f'          <div style="color:{c_lbl}; font-size:12px; font-weight:700; letter-spacing:1px;">{lbl_h}</div>\n'
                f'          <div style="color:{c_jdl}; font-size:16px; font-weight:700; margin:6px 0 4px;">{jdl_h}</div>\n'
                f'          <div style="color:{c_isi}; font-size:14px; line-height:1.5;">{isi_h}</div>\n'
                '        </td>'
            )
            txt_lines.append(f"- {_proses_txt(it['judul'], tokens_raw)}: {_proses_txt(it['isi'], tokens_raw)}")
        if len(pair) == 1:
            cells.append('        <td width="50%"></td>')
        rows_html.append("      <tr>\n" + "\n".join(cells) + "\n      </tr>")

    html_out = (
        '  <tr><td style="padding:24px 0 0 0;">\n'
        '    <table role="presentation" width="100%" cellpadding="0" cellspacing="8">\n'
        + "\n".join(rows_html)
        + "\n    </table>\n  </td></tr>"
    )
    return html_out, "\n".join(txt_lines)


def _render_tombol(b: dict, tokens_html: dict, tokens_raw: dict, w: dict) -> tuple[str, str]:
    btn_htmls = []
    txt_lines = []
    for idx, it in enumerate(b["items"], 1):
        url = _interpolate_tokens(it["link"], tokens_raw).strip()
        content.validasi_link_terisi(url, konteks=f"Tombol {idx}")
        href = html.escape(url, quote=True)
        lbl_h = _proses_html(it["label"], tokens_html)
        if it.get("gaya") == "sekunder":
            style = (
                f"display:inline-block; background:{w['tombol2_latar']}; color:{w['tombol2_teks']}; "
                f"border:1px solid {w['tombol2_garis']}; "
                "padding:14px 26px; border-radius:40px; font-size:16px; font-weight:700; "
                "text-decoration:none; margin-top:8px;"
            )
        else:
            style = (
                f"display:inline-block; background:{w['aksen_latar']}; color:{w['di_aksen']}; padding:15px 32px; "
                "border-radius:40px; font-size:16px; font-weight:700; text-decoration:none;"
            )
        btn_htmls.append(f'    <a href="{href}" style="{style}">{lbl_h}</a>')
        txt_lines.append(f"{_proses_txt(it['label'], tokens_raw)}: {url}")

    html_out = (
        '  <tr><td align="center" style="padding:30px 8px 8px 8px;">\n'
        + "\n    &nbsp;\n".join(btn_htmls)
        + "\n  </td></tr>"
    )
    return html_out, "\n".join(txt_lines)


def _render_poin(b: dict, tokens_html: dict, tokens_raw: dict, w: dict) -> tuple[str, str]:
    lines = [ln.strip() for ln in b["isi"].split("\n") if ln.strip()]
    bold = f"color:{w['teks']};"
    lis = [
        f'      <li style="margin:0 0 6px 0;">{_proses_html(ln, tokens_html, bold_style=bold)}</li>'
        for ln in lines
    ]
    html_out = (
        f'  <tr><td style="padding:20px 8px 0 8px; font-size:15px; line-height:1.65; color:{w["isi"]};">\n'
        '    <ul style="margin:0; padding-left:20px;">\n'
        + "\n".join(lis)
        + "\n    </ul>\n  </td></tr>"
    )
    txt_out = "\n".join(f"- {_proses_txt(ln, tokens_raw)}" for ln in lines)
    return html_out, txt_out


def _render_garis(b: dict, tokens_html: dict, tokens_raw: dict, w: dict) -> tuple[str, str]:
    html_out = (
        '  <tr><td style="padding:24px 8px 0 8px;">\n'
        f'    <div style="border-top:1px solid {w["garis"]}; height:1px; line-height:1px; font-size:1px;">&nbsp;</div>\n'
        '  </td></tr>'
    )
    return html_out, "---"


_RENDERERS = {
    "badge": _render_badge,
    "judul": _render_judul,
    "teks": _render_teks,
    "kartu": _render_kartu,
    "tombol": _render_tombol,
    "poin": _render_poin,
    "garis": _render_garis,
}


def buat_email(nama: str, email: str, nama_ssb: str = "", kota: str = "", provinsi: str = "", sumber: str = "",
               tema: str | None = None, path: Path | None = None, warna: dict | None = None) -> MIMEMultipart:
    # 1. Siapkan token pengganti dinamis
    nama_display = nama.strip() if nama and nama.strip() else "Coach / Pengurus SSB"
    wa_link = get_wa_link()
    tokens_raw = dict(
        nama=nama_display,
        nama_ssb=nama_ssb,
        kota=kota,
        provinsi=provinsi,
        sumber=sumber,
        website=config.WEBSITE_URL,
        wa_link=wa_link,
        pengirim=config.SENDER_NAME,
        unsub=config.UNSUBSCRIBE_EMAIL,
    )
    tokens_html = {k: html.escape(str(v), quote=True) for k, v in tokens_raw.items()}

    # 2. Muat dokumen bagian
    doc = content.muat(path)
    # `tema` dan `warna` hanya diisi oleh preview; pengiriman memakai yang tersimpan
    w = palet(tema or doc["tema"], warna or doc["warna"])

    # 3. Format subject
    subject_raw = doc.get("subject", config.EMAIL_SUBJECT)
    subject_formatted = format_subject(subject_raw, nama, nama_ssb=nama_ssb, kota=kota, tokens=tokens_raw)

    # 4. Render seluruh bagian
    bagian_html_list = []
    bagian_txt_list = []
    for b in doc["bagian"]:
        renderer = _RENDERERS[b["jenis"]]
        h_part, t_part = renderer(b, tokens_html, tokens_raw, w)
        bagian_html_list.append(h_part)
        bagian_txt_list.append(t_part)

    # 5. Render footer ({unsub} di HTML menjadi link mailto)
    footer_tokens_html = tokens_html
    if tokens_html["unsub"]:
        alamat = tokens_html["unsub"]
        mailto = f'<a href="mailto:{alamat}?subject=Unsubscribe" style="color:{w["aksen"]};">{alamat}</a>'
        footer_tokens_html = tokens_html | {"unsub": mailto}
    footer_html = _proses_html(doc["footer"], footer_tokens_html, bold_style=f"color:{w['isi']};")
    footer_txt = _proses_txt(doc["footer"], tokens_raw)

    # 6. Susun Email MIME
    pengirim = config.SMTP_FROM or config.SMTP_USER
    domain = (pengirim.split("@")[-1] if "@" in pengirim else "talentalab.biz.id").strip() or "talentalab.biz.id"

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject_formatted
    msg["From"] = formataddr((_bersihkan_header(config.SENDER_NAME), _bersihkan_header(pengirim)))
    msg["To"] = _bersihkan_header(email)
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=domain)
    msg["List-Unsubscribe"] = f"<mailto:{_bersihkan_header(config.UNSUBSCRIBE_EMAIL)}?subject=Unsubscribe>"

    body_txt = _template("txt").format(bagian="\n\n".join(bagian_txt_list), footer=footer_txt)
    warna_kerangka = {k: w[k] for k in ("color_scheme", "latar", "teks", "redup", "garis")}
    body_html = _template("html").format(
        bagian="\n\n".join(bagian_html_list), footer=footer_html, **warna_kerangka
    )
    msg.attach(MIMEText(body_txt, "plain", "utf-8"))
    msg.attach(MIMEText(body_html, "html", "utf-8"))
    return msg


def info_preview(path: Path | None = None) -> dict[str, str]:
    """Header email contoh (subjek, nama & alamat pengirim) untuk bingkai halaman Preview Email."""
    from email.header import decode_header, make_header
    from email.utils import parseaddr

    msg = buat_email("", "preview@example.com", path=path)
    nama, alamat = parseaddr(str(make_header(decode_header(msg["From"] or ""))))
    return {
        "subjek": str(make_header(decode_header(msg["Subject"] or ""))),
        "dari_nama": nama or config.SENDER_NAME,
        "dari_alamat": alamat,
    }


def render_html(nama: str = "", tema: str | None = None, path: Path | None = None,
                warna: dict | None = None) -> str:
    """HTML email untuk preview (dashboard & preview/preview_email.html)."""
    msg = buat_email(nama, "preview@example.com", tema=tema, path=path, warna=warna)
    part = next(p for p in msg.walk() if p.get_content_type() == "text/html")
    return part.get_payload(decode=True).decode("utf-8")
