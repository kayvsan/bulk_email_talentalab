"""
Dashboard bulk email TalentaLab (Flask + HTMX).

    python dashboard.py      # lalu buka http://127.0.0.1:5000

Kode dashboard ada di talentalab/web/ (lihat README.md).
"""

import sys

from talentalab import config, scheduler
from talentalab.web import create_app

if __name__ == "__main__":
    if config.DASHBOARD_HOST not in ("127.0.0.1", "localhost", "::1") and not config.DASHBOARD_PASSWORD:
        sys.exit(
            "ERROR: DASHBOARD_HOST dibuka ke jaringan non-lokal tanpa DASHBOARD_PASSWORD.\n"
            "Isi DASHBOARD_PASSWORD di .env terlebih dahulu untuk melindungi dashboard."
        )
    app = create_app()
    scheduler.mulai_thread(app.extensions["runner"], runner_wa=app.extensions["runner_wa"])
    print(f"Dashboard: http://{config.DASHBOARD_HOST}:{config.DASHBOARD_PORT}")
    app.run(host=config.DASHBOARD_HOST, port=config.DASHBOARD_PORT,
            debug=False, threaded=True)
