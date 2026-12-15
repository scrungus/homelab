"""Disposable public PKI fixtures; exercise publication and actual HTTP handlers."""
import base64
import hashlib
import http.client
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "files"))
os.environ["PUBLIC_URL"] = "https://example.invalid/site/"
import server
import sync_ca as sync


class Sync(unittest.TestCase):
    def test_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def cmd(*args, data=None):
                return subprocess.run(["openssl", *args], cwd=root, input=data,
                                      capture_output=True, check=True).stdout
            cmd("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256", "-out", "key")
            pin = hashlib.sha256(cmd("pkey", "-in", "key", "-pubout", "-outform", "DER")).hexdigest()
            def issue(rev):
                pem = cmd("req", "-new", "-x509", "-key", "key", "-days", "2", "-set_serial", str(rev),
                          "-subj", "/CN=Fixture", "-addext", "basicConstraints=critical,CA:TRUE",
                          "-addext", "keyUsage=critical,keyCertSign")
                dates = dict(line.split("=") for line in cmd("x509", "-dates", "-dateopt", "iso_8601",
                                                             "-noout", data=pem).decode().splitlines())
                meta = dict(namespace="cert-manager", uid="fixture", generation=1, name=sync.NAME,
                            resourceVersion=str(rev))
                spec = dict(isCA=True, issuerRef=sync.ISSUER)
                ready = dict(type="Ready", status="True", observedGeneration=1)
                cert = dict(metadata=meta, spec=spec, status=dict(revision=rev, conditions=[ready], **dates))
                owner = dict(controller=True, uid="fixture", kind="Certificate", name=sync.NAME,
                             apiVersion="cert-manager.io/v1")
                req = dict(metadata=dict(namespace="cert-manager", name=f"{sync.NAME}-{rev}",
                                         annotations={"cert-manager.io/certificate-revision": str(rev)},
                                         ownerReferences=[owner]), spec=spec,
                           status=dict(conditions=[ready, dict(type="Approved", status="True")],
                                       certificate=base64.b64encode(pem).decode()))
                return cert, req, pem
            cm = dict(metadata=dict(resourceVersion="1"))
            writes = []
            def api(path, patch=None):
                if path == sync.CERT:
                    return cert
                if path == sync.DEST:
                    if patch:
                        self.assertEqual(cm["metadata"], patch["metadata"])
                        cm.update(patch)
                        writes.append(True)
                    return cm
                self.assertEqual(path, sync.SOURCE + "certificaterequests/" + req["metadata"]["name"])
                return req
            cert, req, old = issue(1)
            sync.reconcile(api, pin)
            cert, req, new = issue(2)
            self.assertNotEqual(old, new)
            with patch.dict(req["metadata"]["ownerReferences"][0], uid="foreign"):
                with self.assertRaises(ValueError): sync.reconcile(api, pin)
            with self.assertRaises(ValueError): sync.reconcile(api, "unapproved-key")
            self.assertEqual(cm["data"]["homelab-root-ca.crt"].encode(), old)
            sync.reconcile(api, pin)
            sync.reconcile(api, pin)
            self.assertEqual(len(writes), 2)
            self.assertEqual(cm["data"]["homelab-root-ca.crt"].encode(), new)
            cert, req, _ = issue(1)
            with self.assertRaises(ValueError): sync.reconcile(api, pin)
            ca = root / "homelab-root-ca.crt"
            ca.write_text(cm["data"]["homelab-root-ca.crt"])
            with patch.object(server, "CA_FILE", ca), server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler) as httpd:
                thread = threading.Thread(target=httpd.serve_forever); thread.start()
                try:
                    conn = http.client.HTTPConnection(*httpd.server_address, timeout=3)
                    for name in (ca.name, "install.sh"):
                        conn.request("GET", "/site/" + name)
                        res = conn.getresponse()
                        self.assertEqual(res.status, 200)
                        self.assertEqual(res.getheader("Cache-Control"), "no-store")
                        data = res.read()
                        if name == ca.name:
                            self.assertEqual(data, new)
                        else:
                            digest = hashlib.sha256(ssl.PEM_cert_to_DER_cert(new.decode())).hexdigest()
                            self.assertIn(digest.encode(), data)
                            self.assertNotIn(b"__CERT_SHA256__", data)
                    conn.close()
                finally:
                    httpd.shutdown(); thread.join()
