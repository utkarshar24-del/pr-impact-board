"""PR Impact Board. Run `python3 app.py`, then open the address it prints."""

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from board import review

ROOT = Path(__file__).resolve().parent
PAGES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/style.css": ("style.css", "text/css"), "/sample.json": ("sample.json", "application/json")}


def load_env(path):
    """Read KEY=value lines. Variables that are already set win."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        name, eq, value = line.strip().partition("=")
        if eq and not name.startswith("#"):
            os.environ.setdefault(name.strip(), value.split(" #")[0].strip().strip("\"'"))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _local(self):
        # Stops another website from reaching this server through a name that points here.
        return self.headers.get("Host", "").rsplit(":", 1)[0] in ("localhost", "127.0.0.1")

    def _head(self, status, kind):
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.end_headers()

    def _refuse(self, status, message):
        self._head(status, "application/json")
        self.wfile.write(json.dumps({"type": "error", "message": message}).encode() + b"\n")

    def do_GET(self):
        page = PAGES.get(self.path.split("?")[0])
        if not self._local() or not page:
            return self._refuse(404, "Not found.")
        self._head(200, page[1])
        self.wfile.write((ROOT / "web" / page[0]).read_bytes())

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", 0))
        except ValueError:
            size = 0
        body = self.rfile.read(min(max(size, 0), 100_000))  # read first, or a refusal gets cut off
        # The custom header can't be sent by another site's form, so only this page can spend quota.
        if not self._local() or self.path != "/api/review" or self.headers.get("X-Board") != "1":
            return self._refuse(403, "Not allowed.")
        try:
            if size > 2000:
                raise ValueError
            ask = json.loads(body)
            repo, days, limit = str(ask["repo"]), int(ask["days"]), int(ask["limit"])
            if not (1 <= days <= 90 and 1 <= limit <= 10):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            return self._refuse(400, "Check the repo, days and number of pull requests.")
        self._head(200, "application/x-ndjson")
        try:
            for event in review.run(repo, days, limit):
                self.wfile.write(json.dumps(event).encode() + b"\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass  # the page was closed


def main():
    load_env(Path(os.environ.get("ENV_FILE") or ROOT / ".env"))
    port = int(os.environ.get("PORT", "8010"))
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        sys.exit("Port %d is in use. Try: PORT=%d python3 app.py" % (port, port + 1))
    print("PR Impact Board: http://localhost:%d  (Ctrl-C to stop)" % port, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
