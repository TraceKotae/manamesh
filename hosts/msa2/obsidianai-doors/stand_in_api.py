#!/usr/bin/env python3
"""A stand-in for the API behind TLS, for checks.obsidianai-doors (./doors-configs-test.sh): it
answers every request with what reached it — the path, the method, the Authorization header, the
X-Api-Key header and the Host — so the gate can read what the gateway sent on, and never sees a
real token. stand_in_api.py <port> <cert> <key>
"""

import http.server
import json
import ssl
import sys


class Echo(http.server.BaseHTTPRequestHandler):
    def _answer(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n:
            self.rfile.read(n)
        body = json.dumps({"path": self.path, "method": self.command,
                           "authorization": self.headers.get("Authorization"),
                           "x_api_key": self.headers.get("X-Api-Key"),
                           "host": self.headers.get("Host")}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_POST = do_GET = _answer

    def log_message(self, *_args):
        pass


def main(argv):
    port, cert, key = int(argv[0]), argv[1], argv[2]
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), Echo)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    srv.serve_forever()


if __name__ == "__main__":
    main(sys.argv[1:])
