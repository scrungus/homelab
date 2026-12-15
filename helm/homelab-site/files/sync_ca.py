"""Copy only the currently issued, checked public root into the site's ConfigMap."""
import base64
import hashlib
import json
import os
import re
import ssl
import subprocess
from datetime import datetime
from pathlib import Path
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

NAME = "homelab-root-cert"
SOURCE = "/apis/cert-manager.io/v1/namespaces/cert-manager/"
CERT = SOURCE + "certificates/" + NAME
DEST = "/api/v1/namespaces/kube-system/configmaps/homelab-site-public-ca"
ISSUER = dict(group="cert-manager.io", kind="ClusterIssuer", name="homelab-root-issuer")
# A signing-key rollover requires a reviewed trust transition.
SPKI = "012b1fdbda4c146ccc8020756803a99358c32801021d8b8f1c184f839a500de4"


def require(ok):
    if not ok:
        raise ValueError("public CA provenance or freshness check failed")


def condition(obj, name, current=False):
    return any(c["type"] == name and c["status"] == "True" and
               (not current or c.get("observedGeneration") == obj["metadata"]["generation"])
               for c in obj["status"]["conditions"])


def verify(cert, req, pin):
    m, status = cert["metadata"], cert["status"]
    rev = status["revision"]
    require(cert["spec"]["isCA"] and cert["spec"]["issuerRef"] == ISSUER and
            m["name"] == NAME and m["namespace"] == "cert-manager" and
            type(rev) is int and rev > 0 and condition(cert, "Ready", True))
    rm = req["metadata"]
    require(rm["name"] == f"{NAME}-{rev}" and rm["namespace"] == m["namespace"] and
            rm["annotations"]["cert-manager.io/certificate-revision"] == str(rev) and
            any(o.get("controller") is True and o["uid"] == m["uid"] and o["name"] == NAME
                and o["kind"] == "Certificate" and o["apiVersion"] == "cert-manager.io/v1"
                for o in rm["ownerReferences"]) and req["spec"]["isCA"] and
            req["spec"]["issuerRef"] == ISSUER and condition(req, "Ready") and
            condition(req, "Approved") and not condition(req, "Denied"))
    pem = base64.b64decode(req["status"]["certificate"], validate=True)
    require(len(pem) < 16384 and re.fullmatch(
        rb"-----BEGIN CERTIFICATE-----\n[A-Za-z0-9+/=\n]+-----END CERTIFICATE-----\s*", pem))
    def openssl(args, data):
        return subprocess.run(["openssl", *args], input=data, capture_output=True,
                              check=True, timeout=5).stdout
    details = openssl(["x509", "-noout", "-subject", "-issuer", "-nameopt", "RFC2253",
                       "-ext", "basicConstraints,keyUsage", "-dates", "-dateopt", "iso_8601"], pem).decode()
    require("CA:TRUE" in details and "Certificate Sign" in details)
    names = dict(line.split("=", 1) for line in details.splitlines() if "=" in line)
    require(names["subject"] == names["issuer"])
    for key, field in (("notBefore", "notBefore"), ("notAfter", "notAfter")):
        require(datetime.fromisoformat(names[key].replace("Z", "+00:00")) ==
                datetime.fromisoformat(status[field].replace("Z", "+00:00")))
    pub = openssl(["x509", "-pubkey", "-noout"], pem)
    require(hashlib.sha256(openssl(["pkey", "-pubin", "-outform", "DER"], pub)).hexdigest() == pin)
    # Verify time and self-signature using only this public certificate.
    fd = os.memfd_create("public-root")
    try:
        os.write(fd, pem)
        subprocess.run(["openssl", "verify", "-no-CAfile", "-no-CApath", "-no-CAstore",
                        "-check_ss_sig", "-trusted", f"/proc/self/fd/{fd}"], input=pem,
                       pass_fds=(fd,), capture_output=True, check=True, timeout=5)
    finally:
        os.close(fd)
    return pem.decode()


def reconcile(api, pin=SPKI):
    cert = api(CERT)
    revision = cert["status"]["revision"]
    require(type(revision) is int and revision > 0)
    pem = verify(cert, api(SOURCE + f"certificaterequests/{NAME}-{revision}"), pin)
    cm = api(DEST)
    data = cm.get("data", {})
    require(int(data.get("revision", "0")) <= revision)
    if data.get("revision") == str(revision):
        require(data.get("homelab-root-ca.crt") == pem)
        return
    require(api(CERT)["metadata"]["resourceVersion"] == cert["metadata"]["resourceVersion"])
    api(DEST, {"metadata": {"resourceVersion": cm["metadata"]["resourceVersion"]},
               "data": {"revision": str(revision), "homelab-root-ca.crt": pem}})


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def api(path, patch=None):
    mount = Path("/var/run/secrets/kubernetes.io/serviceaccount")
    request = Request("https://kubernetes.default.svc" + path,
                      headers={"Authorization": "Bearer " + (mount / "token").read_text(),
                               "Content-Type": "application/merge-patch+json"},
                      data=json.dumps(patch).encode() if patch is not None else None,
                      method="PATCH" if patch is not None else "GET")
    opener = build_opener(ProxyHandler({}), NoRedirect(),
                          HTTPSHandler(context=ssl.create_default_context(cafile=mount / "ca.crt")))
    with opener.open(request, timeout=8) as res:
        body = res.read(262145)
        require(len(body) <= 262144)
        return json.loads(body)


if __name__ == "__main__":
    try:
        reconcile(api)
    except Exception as error:
        raise SystemExit("CA sync failed: " + type(error).__name__) from None
