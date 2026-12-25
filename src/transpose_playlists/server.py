"""Serve the page to this computer only."""
import base64
import json
import secrets
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files

from .app import SAMPLE, App

LIMIT = 40 * 1024 * 1024


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "Transpose", ""

    def log_message(self, *args):
        """Log nothing: requests can carry a login."""

    def _reply(self, status, body, kind="application/json", policy="default-src 'none'"):
        self.send_response(status)
        for name, value in {"Content-Type": f"{kind}; charset=utf-8", "Content-Length": str(len(body)),
                            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                            "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
                            "Content-Security-Policy": policy}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, status=200):
        self._reply(status, json.dumps(data).encode())

    def _allowed(self):
        """Refuse other websites and other programs: right address, right origin, right token."""
        host = f"127.0.0.1:{self.server.server_port}"
        return (self.headers.get("Host") == host
                and self.headers.get("Origin", f"http://{host}") == f"http://{host}"
                and secrets.compare_digest(self.headers.get("X-Token", "").encode(), self.server.token.encode()))

    def do_GET(self):
        if self.path == "/" and self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}":
            nonce = secrets.token_urlsafe(16)
            page = files(__package__).joinpath("page.html").read_text(encoding="utf-8").replace("NONCE", nonce)
            return self._reply(200, page.encode(), "text/html",
                               f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                               "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        if self.path == "/api/state" and self._allowed():
            return self._json(self.server.app.view())
        self._json({"error": "Not found."}, 404)

    def do_POST(self):
        if not self._allowed():
            return self._json({"error": "Open Transpose again from the terminal."}, 403)
        size = self.headers.get("Content-Length", "")
        if not size.isdigit() or int(size) > LIMIT:
            self.close_connection = True
            return self._json({"error": "That file is too big."}, 413)
        app = self.server.app
        try:
            data = json.loads(self.rfile.read(int(size)) or b"{}")
            actions = {
                "/api/add": lambda: app.add(str(data["name"]), base64.b64decode(data["file"], validate=True)),
                "/api/sample": lambda: app.add("Sample songs.csv", SAMPLE.encode()),
                "/api/remove": lambda: app.remove(data["name"]),
                "/api/back": app.back,
                "/api/match": app.match,
                "/api/choose": lambda: app.choose(dict(data["choices"])),
                "/api/suggest": lambda: app.suggest(data["service"], str(data["key"])),
                "/api/connect": lambda: app.connect(str(data["login"])),
                "/api/signout": app.use_another_account,
                "/api/create": app.create,
                "/api/restart": app.restart,
                "/api/forget": app.forget,
                "/api/quit": self._quit,
            }
            if self.path not in actions:
                return self._json({"error": "Not found."}, 404)
            actions[self.path]()
        except ValueError as error:  # our own messages, and bad JSON
            text = "That request was not understood." if isinstance(error, json.JSONDecodeError) else str(error)
            return self._json({"error": text}, 400)
        except (KeyError, TypeError):
            return self._json({"error": "That request was not understood."}, 400)
        self._json(app.view())

    def _quit(self):
        self.server.app.sign_out()
        threading.Timer(0.3, self.server.shutdown).start()


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, app, port=0):
        super().__init__(("127.0.0.1", port), Handler)  # never reachable from the network
        self.app, self.token = app, secrets.token_urlsafe(32)

    def handle_error(self, request, client_address):
        """Print nothing: an error report could quote a request."""

    @property
    def address(self):
        # After the #, so the token is never sent in a request line or saved by a server.
        return f"http://127.0.0.1:{self.server_port}/#{self.token}"


def main():
    if sys.argv[1:]:
        sys.exit("Usage: transpose\nOpens a page on this computer that moves Spotify playlists to YouTube Music.")
    server = Server(App())
    print(f"Transpose is open in your browser. If not, go to:\n\n  {server.address}\n\n"
          "Keep this window open. Press Ctrl+C to stop.", flush=True)
    webbrowser.open(server.address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    server.app.sign_out()
    print("\nStopped.")


if __name__ == "__main__":
    main()
