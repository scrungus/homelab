import hashlib
import html
import ipaddress
import json
import os
import re
import shlex
import ssl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

APP = Path(__file__).parent
DATA = Path(os.environ.get("DATA_DIR", "/data"))
PUBLIC_URL = os.environ["PUBLIC_URL"].rstrip("/") + "/"
BASE_PATH = urlsplit(PUBLIC_URL).path
CA_FILE = DATA / "ca" / "homelab-root-ca.crt"
HOSTNAME = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{1,63}")
INSTALL_COMMAND = f"curl -fsSL {shlex.quote(PUBLIC_URL + 'install.sh')} | sh"
ASSETS = {"style.css": "text/css; charset=utf-8", "site.js": "text/javascript; charset=utf-8"}


def domains():
    names = set()
    for corefile in (DATA / "dns").glob("*.server"):
        for line in corefile.read_text().splitlines():
            fields = line.partition("#")[0].split()
            if len(fields) < 2:
                continue
            try:
                ipaddress.ip_address(fields[0])
            except ValueError:
                continue
            for field in fields[1:]:
                name = field.lower().rstrip(".")
                if HOSTNAME.fullmatch(name) and name.endswith((".lab", ".home.arpa")):
                    names.add(name)
    return sorted(names)


class Handler(BaseHTTPRequestHandler):
    def respond(self, status, content_type, body=b"", **headers):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/healthz":
            return self.respond(200, "text/plain", b"ok\n")
        if path == BASE_PATH.rstrip("/"):
            return self.respond(308, "text/plain", Location=BASE_PATH)
        if not path.startswith(BASE_PATH):
            return self.respond(404, "text/plain", b"Not found\n")
        name = path.removeprefix(BASE_PATH)
        if not name:
            page = (APP / "index.html").read_text().replace("__INSTALL_COMMAND__", html.escape(INSTALL_COMMAND))
            return self.respond(200, "text/html; charset=utf-8", page.encode())
        if name == "domains.json":
            data = json.dumps({"domains": domains()}).encode()
            return self.respond(200, "application/json", data)
        if name in ASSETS:
            return self.respond(200, ASSETS[name], (APP / name).read_bytes())
        if name not in {"install.sh", CA_FILE.name}:
            return self.respond(404, "text/plain", b"Not found\n")
        try:
            certificate = CA_FILE.read_text()
            fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(certificate)).hexdigest()
        except (OSError, ValueError):
            return self.respond(503, "text/plain", b"The public Homelab Root CA is not available yet.\n")
        if name == CA_FILE.name:
            return self.respond(200, "application/x-pem-file", certificate.encode(),
                                Content_Disposition=f'attachment; filename="{name}"')
        script = (APP / "install.sh").read_text()
        script = script.replace("__CERT_URL__", shlex.quote(PUBLIC_URL + CA_FILE.name))
        script = script.replace("__CERT_SHA256__", fingerprint)
        return self.respond(200, "text/plain; charset=utf-8", script.encode())


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), Handler).serve_forever()
