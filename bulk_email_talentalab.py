"""
Kirim email massal TalentaLab (CLI - JSON / Excel).

    python bulk_email_talentalab.py             # kirim sungguhan
    python bulk_email_talentalab.py --dry-run   # tes tanpa mengirim
    python bulk_email_talentalab.py --preview   # perbarui preview/preview_email.html

Logika ada di paket talentalab/ (lihat README.md).
"""

from talentalab.sender import main

if __name__ == "__main__":
    main()
