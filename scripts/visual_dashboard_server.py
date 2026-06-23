#!/usr/bin/env python3
"""Serve the visual dashboard and provide local on-demand intraday imports."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


ROOT = Path(__file__).resolve().parents[1]
PERIODS = {"60m", "30m", "15m", "5m"}


class DashboardHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/api/intraday/import":
            self.handle_intraday_import(parsed.query)
            return
        super().do_GET()

    def handle_intraday_import(self, query: str) -> None:
        params = parse_qs(query)
        code = (params.get("code") or [""])[0].strip()
        period = (params.get("period") or [""])[0].strip()
        days = (params.get("days") or ["120"])[0].strip()

        if not re.fullmatch(r"\d{6}", code):
            self.write_json({"ok": False, "error": "invalid stock code"}, status=400)
            return
        if period and period not in PERIODS:
            self.write_json({"ok": False, "error": "invalid period"}, status=400)
            return
        if not days.isdigit() or not (5 <= int(days) <= 360):
            self.write_json({"ok": False, "error": "invalid days"}, status=400)
            return

        periods = [period] if period else ["60m", "30m", "15m", "5m"]
        command = [
            sys.executable,
            str(ROOT / "scripts" / "import_intraday_baostock.py"),
            "--symbols",
            code,
            "--periods",
            *periods,
            "--days",
            days,
        ]
        try:
            result = subprocess.run(
                command,
                cwd=str(ROOT),
                text=True,
                capture_output=True,
                timeout=180,
                check=False,
            )
        except subprocess.TimeoutExpired:
            self.write_json({"ok": False, "error": "import timeout"}, status=504)
            return

        files = {
            item: str((ROOT / "web" / "assets" / "kline" / f"{code}_{item}.json").relative_to(ROOT))
            for item in periods
            if (ROOT / "web" / "assets" / "kline" / f"{code}_{item}.json").exists()
        }
        payload = {
            "ok": result.returncode == 0,
            "stock_code": code,
            "periods": periods,
            "files": files,
            "returncode": result.returncode,
            "stdout": result.stdout[-3000:],
            "stderr": result.stderr[-3000:],
        }
        self.write_json(payload, status=200 if result.returncode == 0 else 500)

    def write_json(self, payload: dict, status: int = 200) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main() -> int:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    server = ThreadingHTTPServer(("127.0.0.1", port), DashboardHandler)
    print(f"Serving A-Share dashboard with intraday API at http://127.0.0.1:{port}/")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
