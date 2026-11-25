"""Serve the mockup on 127.0.0.1, on a port the OS picks, with the hub's own CSP.

A MOCKUP for board-shows-what-can-start, deleted once the plan view ships. The page, its stylesheet
and its script come from this folder; app.css, the fonts and the icon come from the real site
(app/hub/site), so the mockup wears whatever the wall wears today; /data.js is built from this
checkout's task files at every request (data.py). The port is never a fixed one, so two sessions
cannot read each other's pages ([[preview-port-collision]]). Prints the URL, serves until killed.
"""
import functools
import http.server
import json
import os
import sys
import urllib.parse

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(os.path.dirname(os.path.dirname(HERE)), "site")
sys.path.insert(0, HERE)
import data  # noqa: E402

# app/hub/container.nix's policy, less the wall's own doors: what breaks there breaks here.
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; "
       "connect-src 'self'; base-uri 'none'; form-action 'none'")


class Handler(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        p = urllib.parse.urlsplit(path).path
        self.directory = SITE if p in ("/app.css", "/favicon.svg") or p.startswith("/fonts/") else HERE
        return super().translate_path(path)

    def end_headers(self):
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        if urllib.parse.urlsplit(self.path).path != "/data.js":
            return super().do_GET()
        body = ("window.MOCK = " + json.dumps(data.build(), ensure_ascii=False) + ";\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/javascript; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=HERE))
    print(f"http://127.0.0.1:{srv.server_address[1]}/mock.html", flush=True)
    srv.serve_forever()
