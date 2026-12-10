"""Tiny local web server: serves the front end and the analysis as /data.json."""
from __future__ import annotations

import json
import shutil
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WEB_DIR = Path(__file__).parent / "web"


def _handler_for(payload: bytes):
    class Handler(SimpleHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path.split("?", 1)[0] == "/data.json":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(payload)
                return
            super().do_GET()

        def log_message(self, fmt, *args):  # keep the terminal quiet
            pass

    return partial(Handler, directory=str(WEB_DIR))


def make_server(data: dict, host: str = "127.0.0.1", port: int = 8000) -> ThreadingHTTPServer:
    payload = json.dumps(data, separators=(",", ":")).encode("utf-8")
    return ThreadingHTTPServer((host, port), _handler_for(payload))


def build_static(data: dict, out_dir: str | Path) -> Path:
    """Write a self-contained copy of the site (front end + data.json) that any static host can serve."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for f in WEB_DIR.iterdir():
        if f.is_file():
            shutil.copy2(f, out / f.name)
    (out / "data.json").write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    return out
