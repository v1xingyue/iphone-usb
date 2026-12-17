"""Local, read-only backup progress dashboard."""

import json
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from threading import Timer

from .status import Estimator, read_status


def serve(status: Path, port=8765, open_browser=False):
    estimator = Estimator()
    page = files("iphone_usb").joinpath("static/index.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            route = self.path.split("?", 1)[0]
            code = 200
            if route == "/":
                payload, mime = page, "text/html; charset=utf-8"
            elif route == "/api/status":
                mime = "application/json; charset=utf-8"
                try:
                    result = read_status(status, estimator)
                except (OSError, ValueError) as exc:
                    code = 503
                    result = {
                        "error": "无法读取备份进度，请确认硬盘连接及状态文件路径。",
                        "detail": str(exc),
                    }
                payload = json.dumps(result, ensure_ascii=False).encode()
            else:
                code, payload, mime = 404, b"Not found", "text/plain"
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            try:
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"进度页面：{url}", flush=True)
    if open_browser:
        Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
